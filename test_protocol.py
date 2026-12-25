import json
import os
import unittest
from io import BytesIO
from unittest.mock import patch

from benchmark import summarize
from engine import solve
from provider import decode
from tasks import tasks


def sse(deltas):
    records = [{"choices": [{"delta": d}]} for d in deltas]
    records.append({"choices": [], "usage": {"total_tokens": 12}})
    text = "".join("data: " + json.dumps(r, ensure_ascii=False) + "\r\n\r\n" for r in records)
    return BytesIO((text + "data: [DONE]\r\n\r\n").encode())


def function(code):
    args = json.dumps({"code": code})
    return sse(
        [
            {
                "tool_calls": [
                    {
                        "index": 0,
                        "id": "id",
                        "function": {"name": "run_validation", "arguments": args[:8]},
                    }
                ]
            },
            {"tool_calls": [{"index": 0, "function": {"arguments": args[8:]}}]},
        ]
    )


class Protocol(unittest.TestCase):
    @patch.dict(
        os.environ,
        CODEPILOT_STREAM="1",
        CODEPILOT_TOOLS="1",
        CODEPILOT_MODEL="mock",
        CODEPILOT_API_KEY="mock",
        CODEPILOT_BASE_URL="https://example.invalid",
    )
    @patch("provider.transport.open")
    def test_streaming_tool_repair(self, request):
        task = tasks()["runs"]
        request.side_effect = [
            sse([{"content": "先分析🙂"}]),
            function(task.draft),
            function(task.fixed),
        ]
        events = []
        result = solve("runs", task, "team", True, events.append)
        self.assertEqual(result["tokens"], 36)
        self.assertEqual(result["repairs"], 1)
        self.assertTrue(result["ok"])
        self.assertEqual(events[0]["delta"], "先分析🙂")
        self.assertNotIn("tools", json.loads(request.call_args_list[0].args[0].data))
        self.assertEqual(
            json.loads(request.call_args_list[1].args[0].data)["tool_choice"], "required"
        )

    def test_reject_wrong_tool_and_incomplete_stream(self):
        for response in (
            sse([{"tool_calls": [{"function": {"name": "other"}}]}]),
            BytesIO(b'data: {"choices":[]}\n\n'),
        ):
            with self.assertRaises(ValueError):
                decode(response, True, True, lambda _: None)

    def test_missing_usage(self):
        row = {"seconds": 1, "calls": 1, "tokens": None, "repairs": 0, "ok": True}
        self.assertIsNone(summarize([row])["tokens"])
        self.assertEqual(summarize([row, {"error": "HTTPError"}])["errors"], 1)

    def test_task_bank(self):
        bank = tasks()
        self.assertEqual(len(bank), 50)
        for key, task in bank.items():
            self.assertTrue(task.held, key)
            self.assertFalse(any(a in task.visible for a in task.held), key)
