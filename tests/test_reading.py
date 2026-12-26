"""Offline checks of chapter reading and passage identity. No network or paid calls."""
import json
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from fieldnote.agent import TOOLS
from fieldnote.library import Library, save
from fieldnote.models import Model
from fieldnote.reader import read
from fieldnote.writing import compose, evidence, prior_context, reading_order


class Reading(unittest.TestCase):
    def test_trends_last(self):
        intro = "# Topic\n\nIntro\n\n"
        trends = "## 近一年研究热点\n\n### New work\n\nStudy [[3@1]]"
        methods = "## Basics\n\nA\n\n## Methods\n\nB"
        result = reading_order(intro + trends + "\n\n" + methods)
        self.assertEqual(result, intro + methods + "\n\n" + trends + "\n")
        self.assertEqual(reading_order(result), result)

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.lib = Library(temp.name)
        self.lib.add([dict(title="Example", arxiv="2001.00001", abstract="abstract")])
        (self.lib.root / "papers").mkdir()
        save(self.lib.root / "papers/1.json", [
            ["Abstract", "a" * 3000], ["1 Introduction", "b" * 3000],
            ["2 Algorithm", "We propose a transfer algorithm. " * 35],
            ["3 Results", "Compared with the baseline, performance improved. " * 30],
            ["4 Conclusion", "The effect depends on the setting. " * 10],
            ["Appendix", "An uncommon diagnostic. " * 10],
        ])

    def test_trends_have_context_and_primary_sources(self):
        rows = {"1": {"title":"A","[[1@1]]":["Method","original"],
                      "[[1@2]]":["Result","extra"]},
                "2": {"title":"B","[[2@0]]":["Abstract","recent"]}}
        prior = prior_context(["Earlier [[1@1]] and unrelated [[3@1]]"], rows)
        self.assertIn("Earlier", prior["1"])
        self.assertNotIn("3", prior)
        self.assertEqual(rows["1"]["[[1@1]]"][1],"original")
        self.assertNotIn("[[1@2]]",rows["1"])
        self.assertIn("[[2@0]]",rows["2"])

    def test_short_read(self):
        rows = read(self.lib, ["1"], section="all", chars=1600)["1"]["passages"]
        self.assertEqual([r[0] for r in rows], [3,4,5])
        self.assertLessEqual(sum(len(r[2]) for r in rows), 1600)
        self.assertEqual(read(self.lib, ["1"], section="sequential", chars=50)["1"]["passages"][0][0], 1)

    @patch("fieldnote.models.requests.post")
    def test_extra_lookup(self, post):
        def respond(message):
            response = Mock()
            response.json.return_value = dict(usage=dict(prompt_tokens=10,completion_tokens=10),
                choices=[dict(message=message,finish_reason="stop")])
            return response

        def request(**args):
            return respond(dict(tool_calls=[dict(function=dict(name="read",arguments=json.dumps(args)))]))

        post.side_effect = [request(papers=["1"], section="contents"),
                            request(papers=["1"], find="uncommon diagnostic"),
                            respond(dict(content="Details [[1@4]]")),
                            respond(dict(content='{"intro":"Overview"}'))]
        state = dict(question="test", messages=[], calls=[], cost=0, screen={"1":"精读"},
                     writing=dict(parts=[], plan=dict(title="Title",frame="test",
                         chapters=[dict(title="Test",papers=["1"])]),
                         overview={}))
        tool = next(t for t in TOOLS if t["function"]["name"]=="read")
        report = compose(self.lib, state, self.lib.root/"session.json", Model(api_key="fake"), 1, 4, tool)
        self.assertEqual(post.call_count, 4)
        self.assertIn("Overview", report)
        self.assertTrue(report.strip().endswith("Details [[1@4]]"))
        self.assertIn("Appendix",post.call_args_list[1].kwargs["json"]["messages"][1]["content"])
        self.assertIn("uncommon diagnostic",post.call_args_list[2].kwargs["json"]["messages"][1]["content"])
        saved = json.loads((self.lib.root/"session.json").read_bytes())
        rows = evidence([],self.lib.papers,saved["writing"]["reads"])["1"]
        self.assertEqual(rows["4"][0],"Appendix · 6")
        self.assertEqual(rows["1"][0],"2 Algorithm · 3")


if __name__ == "__main__":
    unittest.main()
