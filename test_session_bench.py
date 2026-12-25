import json
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from engine import solve
from session_bench import run
from tasks import tasks


class SessionBatch(unittest.TestCase):
    def test_resume_skips_completed_and_rejects_changed_model(self):
        bank = tasks()
        config = {
            "live": True,
            "model": "mock",
            "tasks": {key: [t.title, t.spec] for key, t in bank.items()},
        }
        requests = []

        def reply(port, payload=None):
            if payload is None:
                return config
            requests.append(payload)
            key = payload["key"]
            return {**solve(key, bank[key], payload["mode"]), "live": True, "model": "mock"}

        with (
            TemporaryDirectory() as root,
            patch("session_bench.request", reply),
            redirect_stdout(StringIO()),
        ):
            log = Path(root) / "run.jsonl"
            run(8765, log, 1)
            run(8765, log, 2)
            run(8765, log, 2)
            self.assertEqual(len(requests), 8)
            summary = json.loads(log.with_suffix(".summary.json").read_text(encoding="utf8"))
            self.assertEqual(summary["metrics"]["team"]["count"], 2)
            config["model"] = "different"
            with self.assertRaises(ValueError):
                run(8765, log, 3)
            self.assertEqual(len(requests), 8)
