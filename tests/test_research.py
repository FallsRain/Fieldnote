"""Exercise the real research loop against a tiny offline scholarly index."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from fieldnote.agent import candidates, run
from fieldnote.library import Library, save
from fieldnote.reader import read
from fieldnote.research import expand, notes_for, update
from fieldnote.writing import evidence


class Research(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.lib = Library(self.path)
        self.lib.add([dict(title=t, year=2024, arxiv=f"2402.{i:05d}", abstract=t)
                      for i,t in enumerate(["A Survey of Sampling", "Primary", "New route", "Method"],1)])
        (self.path / "papers").mkdir()
        save(self.path / "papers/1.json", [["Abstract","Survey"], ["1 Taxonomy","We identify three families of sampling."],
                                           ["2 Routes","A new family: conditional sampling."]])
        for k in ["2","3","4"]:
            save(self.path / f"papers/{k}.json", [["1 Context","Introduction"],
                  ["2 Training","A useful discovery on sampling " * 8],
                  ["3 Algorithm","Targeted detail with unusual keyword."]])

    @patch("fieldnote.agent.enrich")
    @patch("fieldnote.library.Library.trace")
    @patch("fieldnote.library.Library.search")
    @patch("fieldnote.models.requests.post")
    def test_from_survey_to_original(self, post, search, trace, enrich):
        def index(q, **kwargs):
            return self.lib.view({"sampling":["2"],"sampling survey":["1"],
                                  "conditional sampling":["3"]}[q])
        search.side_effect = index
        trace.return_value = self.lib.view(["4"])
        def call(tool, **args):
            return dict(tool_calls=[dict(id=tool, type="function", function=dict(name=tool,arguments=json.dumps(args)))])
        replies = iter([
            call("search", queries=["sampling"]),
            {"2":"精读 early study"},
            dict(memory="Follow conditional sampling",queries=["sampling", "conditional sampling"],references=["1"]),
            {"1":"略读 survey", "3":"精读 conditional", "4":"精读 related"},
            call("read",papers=["2"],section="Training"),
            call("notebook",name="focus",text="Keep the anchor"),
            call("compose"),
            dict(memory="Revised interpretation",queries=[],references=[]),
            dict(title="Research",frame="Sampling",chapters=[dict(title="Methods",papers=["2","3","4"],
                 reading=[dict(paper="3",find="unusual keyword"),dict(paper="4",find="missing")])]),
            "Results [[2@1]] [[3@1]] [[4@1]]",
            "Checked [[2@1]] [[3@1]] [[4@1]]",
            dict(intro="Opening"),
        ])
        def answer(url, **kwargs):
            value = next(replies)
            message = dict(role="assistant")
            if isinstance(value, dict) and "tool_calls" in value:
                message.update(value)
            else:
                message["content"] = value if isinstance(value,str) else json.dumps(value)
            response = MagicMock()
            response.json.return_value = dict(usage=dict(prompt_tokens=100,completion_tokens=10),
                                              choices=[dict(message=message,finish_reason="stop")])
            return response
        post.side_effect = answer
        with patch("fieldnote.reader.get",side_effect=AssertionError("unexpected download")):
            run("Sampling", self.path, "mock", budget=2)
        messages = [c.kwargs["json"]["messages"] for c in post.call_args_list]
        self.assertIn("three families", messages[2][1]["content"])
        self.assertIn("useful discovery", messages[7][1]["content"])
        for i in (8,9):
            self.assertIn("Revised interpretation",messages[i][1]["content"])
            self.assertIn("Keep the anchor",messages[i][1]["content"])
        self.assertEqual([c.args[0] for c in search.call_args_list if c.kwargs["source"]=="scholar"], ["sampling","sampling survey","conditional sampling"])
        self.assertEqual(trace.call_count,1)
        state = json.loads((self.path / "session.json").read_bytes())
        self.assertEqual(set(state["screen"]),{"1","2","3","4"})
        self.assertEqual((self.path / "research.md").read_text("utf8").strip(), notes_for(state))
        reads = state["writing"]["reads"]
        self.assertFalse(any("2" in r["result"] for r in reads))
        self.assertTrue(any("4" in r["result"] and r["stage"]=="提纲精读" for r in reads))
        refs = evidence(state["messages"], self.lib.papers, reads)
        self.assertEqual(refs["3"]["1"][0],"3 Algorithm · 3")
        self.assertEqual(set(refs["1"]),{"0"})
        self.assertIn("Opening",(self.path / "report.md").read_text("utf8"))

    @patch("fieldnote.agent.enrich")
    @patch("fieldnote.models.requests.post")
    def test_short_budget_keeps_final_turn(self, post, enrich):
        state = dict(question="brief", screen={"2":"精读"}, pending={}, calls=[], cost=0,
                     messages=[dict(role="system",content="test"),dict(role="user",content="brief")])
        save(self.path/"session.json",state)
        post.return_value.json.return_value = dict(
            usage=dict(prompt_tokens=30,completion_tokens=8),
            choices=[dict(message=dict(role="assistant",content="Brief [[2]]"),finish_reason="stop")])
        with patch("fieldnote.agent.survey_leads",side_effect=AssertionError):
            run("brief",self.path,"mock",turns=1,budget=.08)
        self.assertEqual(post.call_count,1)
        self.assertNotIn("tools",post.call_args.kwargs["json"])

    def test_unavailable_source_and_unknown_id(self):
        self.lib.papers["5"] = dict(title="No text",abstract="Available summary",doi="10.0/example")
        rows = read(self.lib,["5","bad","2"],section="survey")
        self.assertIn("error",rows["5"])
        self.assertEqual(rows["5"]["abstract"],"Available summary")
        self.assertIn("error",rows["bad"])
        self.assertIn("2 Training",rows["2"]["sections"])

    def test_resume_and_failed_update(self):
        state = dict(research=dict(surveys={},queries=["existing"]),screen={},pending={})
        update(state,json.dumps(dict(memory="saved",queries=["Existing","A","A","B"])))
        path = self.path/"session.json"
        def stub(lib,name,args):
            if args["queries"] == ["B"]:
                raise KeyboardInterrupt
            return lib.view(["2"])
        with self.assertRaises(KeyboardInterrupt):
            expand(self.lib,state,path,stub,candidates)
        state = json.loads(path.read_bytes())
        self.assertEqual(state["research"]["queue"],[["search","B"]])
        expand(self.lib,state,path,lambda *args:self.lib.view(["3"]),candidates)
        self.assertEqual(set(state["pending"]),{"2","3"})
        update(state,"{")
        self.assertEqual(notes_for(state),"saved")

    @patch("fieldnote.reader.requests.get")
    @patch("fieldnote.reader.figure")
    def test_table_and_repository(self, figure, get):
        figure.return_value=dict(tables=[[["Header"],["Value"]]],text="Text")
        row = read(self.lib,["2"],section="table",start=7)["2"]
        self.assertEqual(row["passages"][0][:2],[7,"PDF tables"])
        self.assertIn("Header",row["passages"][0][2])
        self.assertIn("error",read(self.lib,["2"],section="repository")["2"])
        get.assert_not_called()
        self.lib.papers["2"]["abstract"]="Code at https://github.com/author/project."
        response = get.return_value.__enter__.return_value
        response.status_code = 200
        response.iter_content.return_value = iter([b"Project notes"])
        row = read(self.lib,["2"],section="repository")["2"]
        self.assertEqual(get.call_args.args[0],"https://raw.githubusercontent.com/author/project/HEAD/README.md")
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
        self.assertEqual(row["passages"][0][2],"Project notes")


