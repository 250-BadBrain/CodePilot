import json
import os
import unittest
from io import BytesIO
from unittest.mock import patch

from engine import MODES, check, solve
from tasks import tasks


class Regression(unittest.TestCase):
    def test_fixtures(self):
        for key, task in tasks().items():
            for mode in MODES:
                with self.subTest(task=key, mode=mode):
                    result = solve(key, task, mode)
                    self.assertEqual(result["ok"], mode != "direct")
                    self.assertEqual(result["calls"], 0)

    def test_limits(self):
        for code in [
            "x=>{while(true){}}",
            "x=>require('fs')",
            "x=>NaN",
            "x=>process.env",
            "x=>{x.pop();return null}",
        ]:
            self.assertFalse(check(code, [([[1]], None)])[0]["ok"])

    @patch.dict(
        os.environ,
        CODEPILOT_BASE_URL="https://example.invalid/v1",
        CODEPILOT_MODEL="mock",
        CODEPILOT_API_KEY="test",
    )
    @patch("provider.transport.open")
    def test_model_protocol(self, send):
        task = tasks()["runs"]

        def reply(text):
            return BytesIO(
                json.dumps(
                    {"choices": [{"message": {"content": text}}], "usage": {"total_tokens": 17}}
                ).encode()
            )

        send.side_effect = [reply("plan"), reply(task.draft), reply(task.fixed)]
        result = solve("runs", task, "team", True)
        self.assertTrue(result["ok"])
        self.assertEqual(result["tokens"], 51)
        for call in send.call_args_list:
            self.assertNotIn("abcba", str(json.loads(call.args[0].data)))

    def test_repair_cap(self):
        task = tasks()["runs"]
        task.fixed = task.draft
        result = solve("runs", task)
        self.assertEqual(sum(e["role"] == "Debugger" for e in result["events"]), 2)
        self.assertFalse(result["ok"])
