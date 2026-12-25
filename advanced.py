"""One paired run through the current loopback session, with local held-out checks."""

import argparse
import hashlib
import json
from pathlib import Path
from time import perf_counter

from advanced_tasks import suite
from engine import MODES, check
from session_bench import request


def fingerprint(item):
    return hashlib.sha256(json.dumps(item, sort_keys=True).encode()).hexdigest()


def validate(bank):
    for key, t in bank.items():
        if t["bug"]:
            tests = check(t["bug"], t["public"])
            assert any(not x["ok"] for x in tests), key
        assert len(t["held"]) >= 5 and len(t["public"]) == 3
        assert len({json.dumps(a) for a, v in t["public"] + t["held"]}) == len(
            t["public"] + t["held"]
        )
        json.dumps(t, allow_nan=False)
    print("Validated", len(bank), flush=True)


def score(t, r):
    if not r["live"] or r["task"] != "custom":
        raise ValueError("Not a live custom task")
    for cases, tests in [(t["public"], r["public"]), (t["held"][:1], r["held"])]:
        if [[x["args"], x["expected"]] for x in tests] != cases:
            raise ValueError("Server case mismatch")
    stamp = perf_counter()
    r["held"].extend(check(r["code"], t["held"][1:]))
    r["seconds"] = round(r["seconds"] + perf_counter() - stamp, 4)
    r["ok"] = all(x["ok"] for x in r["public"] + r["held"])
    r["before"] = (
        r["ok"]
        if r["initial"] == r["code"]
        else all(x["ok"] for x in check(r["initial"], t["public"] + t["held"]))
    )
    r["events"][-1]["text"] = f"保留测试通过 {sum(x['ok'] for x in r['held'])} / {len(r['held'])}"
    return r


def benchmark(port, path, bank, attempts=2):
    config = request(port)
    if not config["live"] or config["model"] != "deepseek-v4.1-flash-1017":
        raise ValueError("请先连接本轮实验的同一模型")
    path.parent.mkdir(exist_ok=True, parents=True)
    done = set()
    if path.exists():
        for line in path.read_text(encoding="utf8").splitlines():
            r = json.loads(line)
            pair = r["task"], r["mode"]
            if (
                r["model"] != config["model"]
                or r["fingerprint"] != fingerprint(bank[pair[0]])
                or pair in done
            ):
                raise ValueError(pair)
            done.add(pair)
    with path.open("a", encoding="utf8") as f:
        for key, t in bank.items():
            for mode in MODES:
                if (key, mode) in done:
                    continue
                # The existing server reserves the last case for judging. The other
                # held cases never leave this process, including during repairs.
                payload = {
                    "key": "custom",
                    "live": True,
                    "mode": mode,
                    "spec": t["spec"],
                    "cases": t["public"] + t["held"][:1],
                }
                if len(json.dumps(payload)) > 8192:
                    raise ValueError("Request too large")
                print(key, mode, flush=True)
                for attempt in range(attempts):
                    start = perf_counter()
                    try:
                        response = request(port, payload)
                        r = score(t, response)
                        break
                    except RuntimeError as exc:
                        if not str(exc).startswith("TimeoutError"):
                            raise
                        seconds = round(perf_counter() - start, 3)
                        with path.with_suffix(".timeouts.jsonl").open(
                            "a", encoding="utf8"
                        ) as partial:
                            print(
                                json.dumps({"task": key, "mode": mode, "seconds": seconds}),
                                file=partial,
                            )
                        print("timeout", key, mode, seconds, flush=True)
                        if attempt + 1 == attempts:
                            r = {
                                "model": config["model"],
                                "mode": mode,
                                "live": True,
                                "error": "TimeoutError",
                                "ok": False,
                                "seconds": seconds,
                                "tokens": None,
                            }
                if r["mode"] != mode or r["model"] != config["model"]:
                    raise ValueError("Model changed")
                r.update(task=key, group=t["group"], fingerprint=fingerprint(t), repeat=1)
                print(json.dumps(r), file=f, flush=True)
                done.add((key, mode))
                print(len(done), r["ok"], r["tokens"], r["seconds"], flush=True)


def retry_timeouts(port, path, bank):
    """Keep the original log and retry only transport failures in a copy."""
    output = path.with_suffix(".recovered.jsonl")
    if not output.exists():
        rows = [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]
        expected = {(k, m) for k in bank for m in MODES}
        if len(rows) != len(expected) or {(r["task"], r["mode"]) for r in rows} != expected:
            raise ValueError("请先完成首轮任务")
        timeouts = path.with_suffix(".timeouts.jsonl")
        if timeouts.exists():
            output.with_suffix(".timeouts.jsonl").write_bytes(timeouts.read_bytes())
        with output.open("x", encoding="utf8") as f:
            for r in rows:
                if r.get("error") != "TimeoutError":
                    print(json.dumps(r), file=f)
    benchmark(port, output, bank, attempts=1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--retry-timeouts", action="store_true")
    args = parser.parse_args()
    bank = suite()
    validate(bank)
    if args.output:
        (retry_timeouts if args.retry_timeouts else benchmark)(args.port, args.output, bank)
