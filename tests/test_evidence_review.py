"""Offline integration checks for source identity, planning and fact review."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from fieldnote.agent import export_report, run
from fieldnote.library import Library, link, save
from fieldnote.reader import core_passages, read
from fieldnote.review import recover, verify
from fieldnote.writing import compose, is_trends


class ReviewTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.lib = Library(self.path)

    def test_version_is_consistent_through_download_followup_and_render(self):
        self.lib.add(
            [dict(title="Earlier Title", year=2021, arxiv="2112.00001", abstract="Old abstract")]
        )
        feed = b"""<feed><entry><title>New Title</title>
            <id>https://arxiv.org/abs/2112.00001v3</id><published>2021-12-02</published>
            <summary>New abstract</summary></entry></feed>"""
        html = (
            "<article><h2>Approach</h2>"
            + "<p>A sentence explaining the new method from the paper.</p>" * 6
            + "</article>"
        )
        with (
            patch("fieldnote.library.get", return_value=Mock(content=feed)),
            patch("fieldnote.reader.get", return_value=Mock(content=html)) as fetch,
        ):
            row = read(self.lib, ["1"], section="core")["1"]
        self.assertEqual(fetch.call_args.args[0], "https://arxiv.org/html/2112.00001v3")
        self.assertEqual(row["abstract"], "New abstract")
        self.assertEqual(row["title"], "New Title")
        self.assertTrue((self.path / "papers/1-2112.00001v3.json").exists())
        self.lib.add([dict(title="Another edition", arxiv="2112.00001v4", abstract="Incompatible")])
        self.assertEqual(link(self.lib.papers["1"]), "https://arxiv.org/abs/2112.00001v3")
        with patch("fieldnote.agent.enrich"), patch("requests.post") as post:
            post.return_value.json.return_value = dict(
                usage=dict(prompt_tokens=100, completion_tokens=10),
                choices=[
                    dict(
                        message=dict(role="assistant", content="# Report\n\nMethod [[1@0]]"),
                        finish_reason="stop",
                    )
                ],
            )
            run("Study @1", self.path, "offline", turns=1)
        self.lib.papers["1"].update(
            title="Later metadata", abstract="Incompatible", edition="2112.00001v4"
        )
        save(self.lib.path, self.lib.papers)
        with patch("requests.get", side_effect=AssertionError("Unexpected network call")):
            path, _ = export_report(self.path)
        text = path.read_text("utf8")
        self.assertIn("https://arxiv.org/pdf/2112.00001v3", text)
        self.assertIn("New abstract", text)
        self.assertNotIn("Incompatible", text)
        self.assertNotIn("Later metadata", text)

    def test_author_motivation_does_not_displace_primary_method_or_result(self):
        doc = [
            (
                "1 Introduction",
                "Unlike earlier methods [6], we replace independent frames with shared memory.",
            ),
            ("2 Preliminaries", "We define the original reconstruction loss as $a=b$." * 6),
            (
                "3 Recurrent memory",
                "We derive the update rule $s_t = f(s_{t-1},x_t)$ for the shared state." * 5,
            ),
            ("4 Experiments", "We measure drift on long videos with occlusions." * 4),
            ("4.1 Comparison with earlier methods", "Table 2. We improve average accuracy by 3%." * 9),
            (
                "Appendix B Algorithm",
                "We propose a secondary algorithm that outperforms the baseline." * 12,
            ),
        ]
        samples = core_passages(doc, 900)
        self.assertEqual([r[0] for r in samples[:3]], [1, 3, 5])
        self.assertLessEqual(sum(len(row[2]) for row in samples), 900)

    @patch("requests.post")
    def test_outline_gap_reaches_sources_and_report_then_scoped_review(self, post):
        self.lib.add(
            [
                dict(title=t, year=2024, doi=f"10.1234/{i}", abstract=a)
                for i, (t, a) in enumerate(
                    [
                        ("Sequence alignment", "Align windows independently."),
                        ("Online decoding", "Decode under latency constraints."),
                        ("Monotonic alignment", "Table. Word error rate 12%, baseline 15%."),
                    ]
                )
            ]
        )
        plan = dict(
            title="Recognition",
            frame="Speech",
            chapters=[dict(title="Alignment", papers=["1"]), dict(title="Streaming", papers=["2"])],
        )
        state = dict(
            question="Speech",
            screen={"1": "精读", "2": "精读", "3": "略读"},
            calls=[],
            messages=[],
            cost=0,
            writing=dict(plan=plan, parts=[]),
        )
        replies = iter(
            [
                dict(additions=[dict(chapter=1, papers=["3", "3", "99"], why="Online alignment")]),
                "Window [[1@0]]。\n\nMonotonic [[3@0]] 的准确率为 12%。",
                "Streaming [[2@0]]。",
                dict(
                    edits=[
                        dict(id="1.2", before="准确率", after="词错率"),
                        dict(id="1.2", before="[[3@0]]", after="[[99@1]]"),
                        dict(id="1.2", before="12%", after="97%"),
                    ]
                ),
                dict(intro="Overview"),
            ]
        )

        def answer(*args, **kwargs):
            item = next(replies)
            text = item if isinstance(item, str) else json.dumps(item)
            response = Mock()
            response.json.return_value = dict(
                usage=dict(prompt_tokens=100, completion_tokens=10),
                choices=[dict(message=dict(content=text), finish_reason="stop")],
            )
            return response

        post.side_effect = answer

        def write():
            return compose(
                self.lib, state, self.path / "session.json", "deepseek-flash", "offline", 1, 8, 2, 8
            )

        report = write()
        sent = [json.loads(c.kwargs["json"]["messages"][1]["content"]) for c in post.call_args_list]
        self.assertEqual(set(sent[0]["omitted"]), {"3"})
        self.assertIn("3", sent[1]["sources"])
        self.assertEqual(set(sent[3]["sources"]), {"[[3@0]]"})
        self.assertIn("词错率为 12%", report)
        self.assertNotIn("[[99", report)
        self.assertEqual(state["writing"]["unmentioned"], [])
        self.assertEqual(report, write())
        self.assertEqual(post.call_count, 5)

    def test_new_topic_precedes_recent_work_and_ignores_unknown_ids(self):
        plan = dict(
            chapters=[dict(title="Main", papers=["1"]), dict(title="近一年研究热点", papers=["2"])]
        )
        choices = {k: [k, 2023, "精读", 1] for k in ("1", "2", "3")}
        ask = Mock(
            return_value=json.dumps(
                dict(
                    additions=[
                        dict(
                            chapter=0,
                            title="Independent direction",
                            papers=[2, 3, 4],
                            why="Different objective",
                        ),
                        dict(chapter=1, papers=["2"], why="Duplicate"),
                    ]
                )
            )
        )
        recover(plan, choices, dict(question="test"), ask, 3, 0, is_trends)
        self.assertEqual(plan["chapters"][1]["papers"], ["2", "3"])
        self.assertEqual(plan["chapters"][-1]["title"], "近一年研究热点")
        self.assertEqual(plan["chapters"][0]["papers"], ["1"])

    def test_tight_budget_keeps_draft_without_claiming_a_review(self):
        draft = ["A [[1@0]] 下降 32%。"]
        ask = Mock(side_effect=AssertionError("Unexpected call"))
        result, audit = verify(
            draft, lambda _: {"1": {"title": "A", "[[1@0]]": ["摘要", "32%"]}}, ask, 1, 0
        )
        self.assertEqual(result, draft)
        self.assertEqual(audit["reviewed"], [])
