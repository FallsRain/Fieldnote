"""Check actual CLI routing without contacting model providers or academic services."""

import io
import json
import os
import unittest
from argparse import Namespace
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from requests import Response

from fieldnote.__main__ import main
from fieldnote.gateway import metrics
from fieldnote.library import Library
from fieldnote.models import configured_models


def reply(content=None, tool=None, **args):
    message = dict(role="assistant", content=content)
    if tool:
        fn = dict(name=tool, arguments=json.dumps(args))
        message["tool_calls"] = [dict(id=tool, type="function", function=fn)]
    response = Response()
    response.status_code = 200
    response._content = json.dumps(
        dict(
            choices=[dict(message=message, finish_reason="tool_calls" if tool else "stop")],
            usage=dict(prompt_tokens=100, completion_tokens=10),
        )
    ).encode()
    return response


@patch.dict(os.environ, {"DEEPSEEK_API_KEY": "official-secret"}, clear=True)
class ModelTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def cli(self, *args):
        output = io.StringIO()
        argv = ["fieldnote", "Sampling", "--out", str(self.root), *args]
        with patch("sys.argv", argv), redirect_stdout(output), patch("fieldnote.agent.enrich"):
            main()
        return output.getvalue()

    @patch("requests.post")
    def test_default_and_same_service_override(self, post):
        clients = configured_models(Namespace(write_model="deepseek-v4-pro"))
        self.assertEqual(clients["research"].model, "deepseek-flash")
        self.assertEqual(clients["screen"].rates, (2, 8))
        self.assertEqual(clients["write"].rates, (9, 27))
        post.return_value = reply("Done")
        self.cli("--turns", "1", "--write-model", "deepseek-v4-pro")
        request = post.call_args
        self.assertEqual(request.args[0], "https://api.deepseek.com/chat/completions")
        self.assertEqual(request.kwargs["headers"]["Authorization"], "Bearer official-secret")
        self.assertEqual(request.kwargs["json"]["thinking"], {"type": "disabled"})
        self.assertEqual(request.kwargs["json"]["model"], "deepseek-v4-pro")
        self.assertAlmostEqual(metrics(self.root)["estimated_cny"], 0.00117)

    @patch("requests.post")
    def test_cli_splits_a_report_across_services(self, post):
        Library(self.root).add(
            [dict(title="Sampling", doi="10.1234/sample", year=2024, abstract="Text.")]
        )
        os.environ.update(FIELDNOTE_MODEL="ignored", FIELDNOTE_WRITE_API_KEY="writer-secret")
        post.side_effect = [
            reply(tool="search", queries=["10.1234/sample"], source="local"),
            reply('{"1":"精读"}'),
            reply(tool="compose"),
            reply(
                '{"title":"Sampling","frame":"Methods","chapters":[{"title":"Methods","papers":["1"]}]}'
            ),
            reply("First [[1@0]]"),
            reply("Checked [[1@0]]"),
            reply('{"intro":"Opening"}'),
        ]
        output = self.cli(
            "--turns",
            "7",
            "--model",
            "org/planner",
            "--base-url",
            "https://one.example/v1/",
            "--api-key",
            "planner-secret",
            "--price",
            "2,5",
            "--screen-model",
            "fast",
            "--screen-price",
            "0,0",
            "--write-base-url",
            "https://two.example/chat/completions",
            "--write-model",
            "author",
            "--write-price",
            "9,27",
        )
        calls = post.call_args_list
        names = ["org/planner", "fast", "org/planner"] + ["author"] * 4
        self.assertEqual([c.kwargs["json"]["model"] for c in calls], names)
        for i, c in enumerate(calls):
            base = "https://one.example/v1" if i < 3 else "https://two.example"
            secret = "planner-secret" if i < 3 else "writer-secret"
            self.assertEqual(c.args[0], base + "/chat/completions")
            self.assertEqual(c.kwargs["headers"]["Authorization"], "Bearer " + secret)
            self.assertNotIn("thinking", c.kwargs["json"])
            self.assertFalse(c.kwargs["allow_redirects"])
        self.assertIn("tools", calls[0].kwargs["json"])
        self.assertEqual(calls[1].kwargs["json"]["response_format"], {"type": "json_object"})
        session = (self.root / "session.json").read_text("utf8")
        self.assertNotIn("-secret", session + output)
        self.assertEqual(
            [c["phase"] for c in json.loads(session)["calls"]],
            ["research", "screen", "research"] + ["write"] * 4,
        )
        self.assertAlmostEqual(metrics(self.root)["estimated_cny"], 0.00518)
        self.assertIn("Checked", (self.root / "report.html").read_text("utf8"))

    @patch("requests.post")
    def test_local_override_does_not_inherit_remote_credentials_or_prices(self, post):
        post.return_value = reply("Local")
        output = self.cli(
            "--turns", "1", "--api-key", "other-secret", "--write-base-url", "http://localhost:8000/v1"
        )
        self.assertNotIn("Authorization", post.call_args.kwargs["headers"])
        self.assertNotIn("thinking", post.call_args.kwargs["json"])
        self.assertIn("未计价", output)
        stats = metrics(self.root)
        self.assertEqual((stats["unpriced_calls"], stats["estimated_cny"]), (1, 0))
        self.assertEqual(stats["prompt_tokens"], 100)

    @patch("requests.post")
    def test_endpoint_override_does_not_forward_an_environment_key(self, post):
        os.environ.update(FIELDNOTE_BASE_URL="https://one.example/v1", FIELDNOTE_API_KEY="old-secret")
        post.return_value = reply("Local")
        self.cli("--base-url", "http://localhost:8000/v1", "--model", "local", "--turns", "1")
        self.assertEqual(post.call_args.kwargs["headers"], {})

    @patch("requests.post")
    def test_writer_only_does_not_require_an_unused_research_key(self, post):
        del os.environ["DEEPSEEK_API_KEY"]
        post.return_value = reply("Local")
        self.cli("--write-base-url", "http://localhost:8000/v1", "--write-model", "local", "--turns", "1")
        self.assertEqual(post.call_args.kwargs["json"]["model"], "local")

    @patch("requests.post")
    def test_bad_configuration_and_errors_never_echo_keys(self, post):
        for args in [
            ("--price", "nan,1"),
            ("--screen-price", "2,-1"),
            ("--base-url", "https://site.example/v1?key=secret"),
        ]:
            with self.assertRaises(SystemExit) as error:
                self.cli(*args)
            self.assertNotIn("secret", str(error.exception))
        post.assert_not_called()
        post.side_effect = ValueError("official-secret and writer-secret")
        with self.assertRaises(SystemExit) as error:
            self.cli("--write-api-key", "writer-secret")
        self.assertNotIn("secret", str(error.exception))
