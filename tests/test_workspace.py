"""User journeys across the CLI, session files, and offline reading copy."""

import io
import os
import tempfile
import unittest
from argparse import Namespace
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from bs4 import BeautifulSoup

from fieldnote.agent import export_report
from fieldnote.console import interact, research
from fieldnote.gateway import search
from fieldnote.html_report import passage_html, ris
from fieldnote.library import Library, parse_arxiv, save
from fieldnote.workspace import completed, session


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.args = Namespace(out=tmp.name, turns=2, budget=1.0, model="deepseek-flash")
        self.lib = Library(self.root)
        self.lib.add(
            [
                dict(
                    title="Online sampling", arxiv="2402.00123", year=2024, abstract="A short abstract."
                ),
                dict(title="Targeted sampling", year=2022, doi="10.1234/Test"),
            ]
        )
        output = io.StringIO()
        self.out = output
        capture = redirect_stdout(output)
        capture.__enter__()
        self.addCleanup(capture.__exit__, None, None, None)

    @patch("requests.get", side_effect=AssertionError("Unexpected network call"))
    def test_identifiers_do_not_need_a_keyword_match(self, _get):
        for term, key in [
            ("arXiv:2402.00123", "1"),
            ("https://arxiv.org/pdf/2402.00123v2.pdf", "1"),
            ("https://arxiv.org/abs/2402.00123#section", "1"),
            ("https://doi.org/10.1234/test", "2"),
        ]:
            rows = search(self.lib, term, source="local")["results"]
            self.assertEqual([r["id"] for r in rows], [key])
        for opts in (dict(year="2023"), dict(offset=1)):
            self.assertFalse(search(self.lib, "2402.00123", source="local", **opts)["results"])

    @patch("requests.post", side_effect=AssertionError("Unexpected model call"))
    @patch("getpass.getpass", side_effect=AssertionError("Unexpected key prompt"))
    def test_browsing_does_not_need_credentials(self, _prompt, _post):
        (self.root / "papers").mkdir()
        save(self.root / "papers/1.json", [["Method", "A recoverable keyword."]])
        commands = [
            "/local 2402.00123",
            "/read 1",
            "/read @1 recoverable",
            "/history",
            "研究 @999",
            "/budget nan",
            "/quit",
        ]
        with patch("builtins.input", side_effect=commands):
            interact(self.args)
        self.assertEqual(self.args.budget, 1.0)
        for text in ("@1  Online sampling", "A short abstract.", "A recoverable keyword.", "@999"):
            self.assertIn(text, self.out.getvalue())
        self.assertFalse((self.root / "session.json").exists())

    @patch("fieldnote.console.run")
    def test_interactive_first_question_still_runs_the_full_research_loop(self, run):
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": "sample-key"}):
            with patch("builtins.input", side_effect=["Study this area", "/quit"]):
                interact(self.args)
        self.assertIs(run.call_args.kwargs["follow"], False)

    @patch("fieldnote.agent.enrich")
    @patch("requests.post")
    def test_resume_follow_up_without_changing_the_first_report(self, post, _enrich):
        post.return_value.json.return_value = dict(
            usage=dict(prompt_tokens=100, completion_tokens=10),
            choices=[
                dict(
                    message=dict(role="assistant", content="# Demo\n\nResult [[1@0]]"),
                    finish_reason="stop",
                )
            ],
        )
        research(self.args, "Explain @1", key="sample-key")
        self.assertIn("Online sampling", post.call_args.kwargs["json"]["messages"][1]["content"])
        first = (self.root / "report.html").read_bytes()
        post.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            research(self.args, "Compare @2", key="sample-key", follow=True)
        self.assertEqual(completed(self.root), 1)
        self.assertEqual(session(self.root, 2)["request"], "Compare @2")
        post.side_effect = None
        research(self.args, key="sample-key")
        self.assertIn("Targeted sampling", post.call_args.kwargs["json"]["messages"][-2]["content"])
        self.assertEqual(completed(self.root), 2)
        self.assertEqual((self.root / "report.html").read_bytes(), first)
        self.assertGreater(session(self.root, 2)["cost"], session(self.root, 1)["cost"])
        self.assertNotIn("sample-key", (self.root / "session-2.json").read_text("utf8"))
        with self.assertRaisesRegex(ValueError, "没有未完成"):
            research(self.args, key="sample-key")

    @patch("fieldnote.agent.enrich")
    @patch("requests.post", side_effect=AssertionError("Unexpected model call"))
    def test_recover_from_export_failure_offline(self, _post, _enrich):
        save(
            self.root / "session.json",
            dict(
                question="Older format",
                calls=[],
                cost=1.0,
                messages=[dict(role="assistant", content="Title [[1@0]]")],
            ),
        )
        with patch.dict(os.environ, {}, clear=True):
            research(self.args)
        self.assertTrue((self.root / "report.html").exists())
        with self.assertRaisesRegex(ValueError, "累计预算"):
            research(self.args, "Next question", follow=True)
        self.assertFalse((self.root / "session-2.json").exists())

    def test_metadata_and_literal_evidence(self):
        entry = next(
            parse_arxiv("""<feed><entry><title>T</title>
            <id>https://arxiv.org/abs/2402.00123v1</id><published>2024-02-02</published>
            <author><name>First Author</name></author><author><name>Second Author</name></author>
            </entry></feed>""")
        )
        entry["publication"] = dict(year=2025, venue="Conference")
        entry["title"] = "Title\nER  -\nTY  - EXTRA"
        record = ris(entry)
        self.assertIn("AU  - First Author\nAU  - Second Author\nPY  - 2025", record)
        self.assertEqual(record.count("\nER  -"), 1)
        html = passage_html(r"<img> $\gamma=0.5$")
        self.assertNotIn("<img>", html)
        self.assertIn("<math", html)

    def test_exported_citations_resolve_within_the_page(self):
        (self.root / "original.md").write_text(
            "# Sampling\n\n## Methods\n\nTargeted [[2@1]] and online [[1@0]].\n\nDetails [[2@2]].",
            "utf8",
        )
        passages = [[7, "Method", "A selection rule."], [10, "Results", "A comparison."]]
        save(self.root / "session.json", {
            "calls": [{"abstracts": ["1"]}],
            "messages": [],
            "writing": {"reads": [{"result": {"2": {"passages": passages}}}]},
        })
        path, ids = export_report(self.root)
        self.assertEqual(ids, ["2", "1"])
        doc = BeautifulSoup(path.read_text("utf8"), "html.parser")
        self.assertIn("文献年份 2022–2024", doc.select_one(".summary").get_text())
        self.assertEqual(doc.select_one(".summary a")["href"], "#library")
        self.assertEqual(doc.select_one(".summary a").get_text(), "2 篇参考文献")
        self.assertEqual([a["data-source"] for a in doc.select("a.cite")], ["1", "0", "2"])
        for cite in doc.select("a.cite"):
            paper = doc.select_one(cite["href"])
            self.assertEqual(cite["title"], paper.h3.get_text())
            self.assertIn("TI  - " + cite["title"], paper["data-ris"])
            if cite["data-source"] == "0":
                self.assertTrue(paper.select_one("details p").get_text())
            else:
                passage = paper.find(attrs={"data-passage": cite["data-source"]})
                self.assertIn(cite["data-place"], passage.get_text())
