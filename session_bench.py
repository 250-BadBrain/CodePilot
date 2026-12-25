"""Run a paired benchmark through an already connected CodePilot instance."""

import argparse
import hashlib
import json
import platform
from http.client import HTTPConnection
from pathlib import Path

from benchmark import summarize
from engine import MODES
from tasks import answers, tasks


def request(port, payload=None):
    host = f"127.0.0.1:{port}"
    conn = HTTPConnection(host, timeout=720)
    try:
        if payload is None:
            conn.request("GET", "/config")
        else:
            conn.request(
                "POST",
                "/run",
                json.dumps(payload),
                {"Origin": "http://" + host, "Content-Type": "application/json"},
            )
        res = conn.getresponse()
        if res.status != 200:
            raise RuntimeError(f"CodePilot HTTP {res.status}")
        if payload is None:
            return json.load(res)
        for line in res:
            event = json.loads(line)
            if "result" in event:
                return event["result"]
            if "error" in event:
                raise RuntimeError(event["error"])
        raise RuntimeError("Incomplete response")
    finally:
        conn.close()


def run(port, output, limit, seed=None):
    config = request(port)
    bank = tasks()
    if not config["live"] or config["tasks"] != {k: [t.title, t.spec] for k, t in bank.items()}:
        raise ValueError("Connect a live model and use the matching task bank.")
    model = config["model"]
    manifest = [(k, vars(t), answers[k]) for k, t in bank.items()]
    fingerprint = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    output.parent.mkdir(exist_ok=True, parents=True)
    rows = {}

    def validate(row):
        if not row["live"] or row["model"] != model or row["fingerprint"] != fingerprint:
            raise ValueError("Incompatible model or bank")
        pair = (row["task"], row["mode"])
        if pair in rows or pair[0] not in bank or pair[1] not in MODES:
            raise ValueError("Invalid or duplicate task")
        rows[pair] = row

    if output.exists():
        for line in output.read_text(encoding="utf8").splitlines():
            validate(json.loads(line))
    keys = list(bank)[:limit]
    with output.open("a", encoding="utf8") as log:
        for key in keys:
            for mode in MODES:
                if (key, mode) in rows:
                    continue
                if seed and (key, mode) == ("runs", "direct"):
                    row = json.loads(seed.read_text(encoding="utf-8-sig"))["result"]
                else:
                    row = request(port, {"key": key, "mode": mode, "live": True})
                if (row["task"], row["mode"]) != (key, mode):
                    raise ValueError("Response mismatch")
                row.update(fingerprint=fingerprint, repeat=1)
                validate(row)
                print(json.dumps(row), file=log, flush=True)
                if len(rows) % 20 == 0 or len(rows) <= 4 or not row["ok"]:
                    print(
                        len(rows),
                        key,
                        mode,
                        row["ok"],
                        row["calls"],
                        row["tokens"],
                        row["seconds"],
                        flush=True,
                    )
    metrics = {mode: summarize([rows[k, mode] for k in keys]) for mode in MODES}
    report = {
        "live": True,
        "model": model,
        "tasks": keys,
        "repeat": 1,
        "stream": False,
        "tools": False,
        "python": platform.python_version(),
        "metrics": metrics,
        "fingerprint": fingerprint,
    }
    output.with_suffix(".summary.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    print(metrics)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--port", type=int, default=8765)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--limit", type=int, default=50, choices=range(1, 51))
    cli.add_argument("--seed", type=Path)
    args = cli.parse_args()
    run(args.port, args.output, args.limit, args.seed)
