import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import requests

from fieldnote.agent import invoke
from fieldnote.gateway import metrics, route, search
from fieldnote.library import Library, save, throttle

Q = "adaptive sampling"


def exercise(root, mode):
    lib = Library(root)
    calls = []
    if mode == "offline":
        lib.add([dict(title="Adaptive sampling", doi="10.1234/old", year=2020)])

    def adapter(q, source, **kwargs):
        calls.append(source)
        if source == "local":
            return Library.search(lib, q, source="local", **kwargs)
        if mode == "offline" or (source == "scholar" and mode == "timeout"):
            raise requests.Timeout()
        if source == "scholar" and mode == "empty":
            return []
        if source == "scholar" and mode in ("429", "503"):
            response = requests.Response()
            response.status_code = int(mode)
            response.headers["Retry-After"] = "60"
            raise requests.HTTPError(response=response)
        if source == "scholar" and mode == "broken":
            raise json.JSONDecodeError("bad", "", 0)
        rows = [dict(title="Adaptive sampling", arxiv="2501.12345v1", year=2025)]
        if source == "hf":
            rows = [dict(title="Sampling revised", doi="10.48550/arXiv.2501.12345", year=2026)]
        if source == "arxiv":
            rows.insert(0, dict(title="Sampling", doi="10.1000/other", year=2024))
        return lib.view(lib.add(rows))

    with patch.object(lib, "search", side_effect=adapter):
        result = search(lib, Q, limit=1, combine=mode == "merge")
        if mode == "429":
            second = search(lib, Q + " policy", limit=1)
            assert second["steps"][0]["status"] == "cooldown" and calls.count("scholar") == 1
            result["next_query"] = second["steps"]
        if mode == "merge":
            assert result["unique"] == 2 and result["retrieved"] == 6
            assert result["results"][0]["score"] == 1 and len(result["results"][0]["sources"]) == 5
        if mode == "offline":
            assert result["results"][0]["sources"] == ["local"]
        if mode == "cache":
            for i in range(9):
                again = search(lib, Q, limit=1)
                assert again["hits"] == 1 and again["results"] == result["results"]
            result["requests_for_ten"] = len(calls)
            assert len(calls) == 1
        if mode in ["timeout", "empty", "429", "503", "broken"]:
            assert result["results"][0]["sources"] == ["arxiv"]
            assert calls[0:2] == ["scholar", "arxiv"]
    return result


def exercise_failover():
    out = {}
    for mode in ["timeout", "429", "503", "empty", "broken", "offline", "merge", "cache"]:
        with tempfile.TemporaryDirectory() as tmp:
            out[mode] = exercise(tmp, mode)
    return out


class Gateway(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.lib = Library(t.name)

    def test_intent_and_constraints(self):
        for query, opts, first in [
            ("new method", {}, "scholar"),
            ("new method", {"order": "recent"}, "arxiv"),
            ("a survey of x", {}, "openalex"),
            ("10.1234/paper", {}, "crossref"),
            ("10.48550/arXiv.2301.00001", {}, "arxiv"),
            ("x", {"venue": "ICCV2023"}, "cvf"),
            ("x", {"venue": "2025.acl"}, "acl"),
            ("x", {"venue": "v235"}, "pmlr"),
            ("x", {"source": "local"}, "local"),
        ]:
            self.assertEqual(route(query, **opts)[1][0], first)

    def test_invalid_requests_never_go_online(self):
        with patch.object(self.lib, "search") as adapter:
            for params in (
                dict(source="local", venue="CVPR2024"),
                dict(source="locl"),
                dict(source="acl"),
                dict(year="2025-2021"),
                dict(year="2020+"),
            ):
                with self.subTest(params=params), self.assertRaises(ValueError):
                    search(self.lib, "private topic", **params)
            adapter.assert_not_called()

    def test_local_search_and_metrics(self):
        self.lib.add([dict(title="Adaptive sampling", doi="10.1234/alpha", year=2021)])
        with patch("requests.get", side_effect=AssertionError("Unexpected network call")):
            result = search(self.lib, Q, source="local", combine=True)
        self.assertEqual(result["results"][0]["title"], "Adaptive sampling")
        self.assertEqual(result["plan"], ["local"])
        usage = metrics(self.root)
        self.assertIsNone(usage["hit_rate"])
        self.assertEqual(usage["prompt_tokens"], 0)

    def test_fault_injection(self):
        self.assertEqual(len(exercise_failover()), 8)

    def test_unrelated_local_fallback(self):
        rows = self.lib.view(self.lib.add([dict(title="Image generation", year=2024, doi="10.1/a")]))
        with patch.object(
            self.lib, "search", side_effect=lambda q, source, **kw: rows if source == "local" else []
        ):
            batch = search(self.lib, "retrieval augmented generation survey")
            self.assertEqual(batch["results"], [])

    def test_scope_on_failover(self):
        def adapter(q, source, **opts):
            if source != "crossref":
                return []
            return self.lib.view(
                self.lib.add(
                    [
                        dict(title="Learning", year=y, venue=v, doi=f"10.1/{i}")
                        for i, (y, v) in enumerate([(2021, "ICCV"), (2023, "CVPR"), (2023, "ICCV")])
                    ]
                )
            )

        with patch.object(self.lib, "search", side_effect=adapter):
            result = search(self.lib, "Learning", venue="ICCV2023")
            self.assertEqual([x["id"] for x in result["results"]], ["3"])
            self.assertNotIn("local", result["plan"])

    def test_cache_expiration_and_repair(self):
        rows = self.lib.view(self.lib.add([dict(title="Learning", year=2021, doi="10.1234/example")]))
        with patch.object(self.lib, "search", return_value=rows) as adapter:
            search(self.lib, "Learning", limit=1)
            path = next((self.root / "query-cache").glob("*.json"))
            self.assertEqual(search(Library(self.root), "Learning", limit=1)["hits"], 1)
            data = json.loads(path.read_bytes())
            data["stamp"] = time.time() - 86401
            save(path, data)
            search(self.lib, "Learning", limit=1)
            path.write_text("bad", "utf8")
            search(self.lib, "Learning", limit=1)
            search(self.lib, "Learning", limit=1, year="2021")
            self.assertEqual(adapter.call_count, 4)
            self.assertEqual(metrics(self.root)["hit_rate"], 0.2)

    def test_agent_receives_sorted_unique_ids(self):
        rows = self.lib.view(
            self.lib.add(
                [
                    dict(title="Other", year=2024, doi="10.1/a"),
                    dict(title="Best match", year=2023, doi="10.1/b"),
                ]
            )
        )
        with patch.object(self.lib, "search", return_value=rows):
            result = invoke(self.lib, "search", dict(queries=["Best match"], limit=2))
            self.assertEqual([x[0] for x in result["Best match"]["ranked"]], ["2", "1"])

    def test_rate_separation(self):
        with (
            patch("fieldnote.library._last", {}),
            patch("fieldnote.library.time.monotonic", return_value=100),
            patch("fieldnote.library.time.sleep") as wait,
        ):
            throttle("https://arxiv.org/pdf/1")
            throttle("https://api.crossref.org/works")
            self.assertFalse(wait.called)
            throttle("https://export.arxiv.org/api/query")
            throttle("https://api.crossref.org/works")
            self.assertEqual([round(c.args[0], 1) for c in wait.call_args_list], [3.1, 1.1])

    def test_token_meter(self):
        save(
            self.root / "session.json",
            dict(
                calls=[
                    dict(usage=dict(prompt_tokens=15, completion_tokens=8)),
                    dict(usage=dict(prompt_tokens=25, completion_tokens=3, prompt_cache_hit_tokens=7)),
                ],
                cost=0.000168,
            ),
        )
        m = metrics(self.root)
        self.assertEqual(
            [m["prompt_tokens"], m["completion_tokens"], m["prompt_cache_hit_tokens"]], [40, 11, 7]
        )
        self.assertEqual(m["estimated_cny"], 0.000168)
