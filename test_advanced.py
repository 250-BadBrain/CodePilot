import json
import unittest
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from advanced import benchmark, fingerprint, retry_timeouts, score, validate
from advanced_tasks import suite
from engine import MODES, check


class AdvancedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bank = suite()

    def test_manifest(self):
        with redirect_stdout(StringIO()):
            validate(self.bank)
        self.assertEqual(
            Counter(t["group"] for t in self.bank.values()),
            {"修复": 10, "算法": 10, "边界": 5, "组合": 5},
        )
        self.assertEqual(sum(len(t["held"]) for t in self.bank.values()), 706)
        self.assertEqual(
            fingerprint(self.bank),
            "8d6280f2b62b2eaf9949587bb3712eee12b189a5b92c48e3162afdc1175c842f",
        )

    def test_reference_checks(self):
        for key, expected in {
            "lower": 0,
            "money": "2.17",
            "query": [["a", ["b c", "+"]]],
            "bytes": 5,
            "page": [3],
            "stock-ledger": [["b", 0], ["a", 1]],
            "cycle": True,
            "lru": [0],
            "window": [4, 2],
            "normal": "/b",
            "ranges": 3,
            "schedule": [6, 1],
            "flights": 6,
            "circle": 10,
            "lcs": "ac",
            "match": True,
            "partition": 18,
            "cover": "BANC",
            "perm": [2, 1, 3],
            "topo": [0, 1, 2],
            "version": 0,
            "calendar": "2024-02-29",
            "cutoff": "A",
            "round": "1.22",
            "natural": ["A02", "a2", "a10"],
            "csv": [["a,b", 1], ["z", 1]],
            "expand": "ababa",
            "sessions": [["a", 1, 3]],
            "ledger": [1, [0]],
            "ranking": [["a", 2]],
        }.items():
            self.assertEqual(self.bank[key]["public"][0][1], expected, key)

    def response(self, code, mode="direct"):
        t = self.bank["lower"]
        return {
            "code": code,
            "initial": code,
            "mode": mode,
            "task": "custom",
            "seconds": 0,
            "model": "deepseek-v4.1-flash-1017",
            "tokens": 1,
            "live": True,
            "events": [{"role": "Judge"}],
            "public": check(code, t["public"]),
            "held": check(code, t["held"][:1]),
        }

    def test_additional_local_cases_affect_grade(self):
        candidate = "([a,x])=>a.length>3?99:a.indexOf(x)"
        r = self.response(candidate)
        self.assertTrue(all(t["ok"] for t in r["public"] + r["held"]))
        self.assertFalse(score(self.bank["lower"], r)["ok"])

    def test_resume_and_public_input(self):
        t = self.bank["lower"]
        seen = []

        def request(port, payload=None):
            if not payload:
                return {"live": True, "model": "deepseek-v4.1-flash-1017"}
            seen.append(payload)
            return self.response("([a,x])=>a.indexOf(x)", payload["mode"])

        with (
            TemporaryDirectory() as root,
            patch("advanced.request", request),
            redirect_stdout(StringIO()),
        ):
            path = Path(root) / "test.jsonl"
            for _ in range(2):
                benchmark(8765, path, {"lower": t})
            rows = list(map(json.loads, path.read_text("utf8").splitlines()))
        self.assertEqual([p["mode"] for p in seen], list(MODES))
        for p in seen:
            self.assertEqual(p["cases"], t["public"] + t["held"][:1])
            self.assertIn(t["bug"], p["spec"])
        self.assertTrue(all(r["ok"] for r in rows))

    def test_only_retry_timeout_in_copy(self):
        t = self.bank["lower"]
        seen = []

        def request(port, payload=None):
            if not payload:
                return {"live": True, "model": "deepseek-v4.1-flash-1017"}
            mode = payload["mode"]
            seen.append(mode)
            if mode == "team" and seen.count(mode) <= 2:
                raise RuntimeError("TimeoutError")
            return self.response("()=>99" if mode == "reflect" else "([a,x])=>a.indexOf(x)", mode)

        with (
            TemporaryDirectory() as root,
            patch("advanced.request", request),
            redirect_stdout(StringIO()),
        ):
            path = Path(root) / "test.jsonl"
            bank = {"lower": t}
            benchmark(8765, path, bank)
            original = path.read_bytes()
            seen_before = len(seen)
            retry_timeouts(8765, path, bank)
            retry_timeouts(8765, path, bank)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(seen[seen_before:], ["team"])
            rows = [
                json.loads(line)
                for line in path.with_suffix(".recovered.jsonl").read_text("utf8").splitlines()
            ]
            self.assertEqual(len(rows), 4)
            self.assertEqual([r["mode"] for r in rows if not r["ok"]], ["reflect"])
