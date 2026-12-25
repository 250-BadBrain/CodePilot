"""Paired experiments using the same tasks for every strategy."""

import hashlib
import json
import os
import platform
from datetime import datetime
from pathlib import Path
from statistics import mean
from time import perf_counter

from engine import MODES, solve
from tasks import answers


def summarize(rows):
    complete = [r for r in rows if "error" not in r]

    def avg(field):
        if len(complete) != len(rows) or any(r[field] is None for r in rows):
            return None
        return round(mean(r[field] for r in rows), 4)

    return {
        "count": len(rows),
        "errors": len(rows) - len(complete),
        "passed": sum(r["ok"] for r in complete),
        "repairs": avg("repairs"),
        "tokens": avg("tokens"),
        "seconds": avg("seconds"),
        "calls": avg("calls"),
    }


def benchmark(bank, live, repeat, directory=Path("reports")):
    directory.mkdir(exist_ok=True)
    path = directory / datetime.now().strftime("%Y%m%d-%H%M%S-%f.jsonl")
    manifest = [(k, vars(t), answers[k]) for k, t in bank.items()]
    report = {
        "live": live,
        "model": os.getenv("CODEPILOT_MODEL") if live else "fixture",
        "stream": live and os.getenv("CODEPILOT_STREAM") == "1",
        "tools": live and os.getenv("CODEPILOT_TOOLS") == "1",
        "python": platform.python_version(),
        "repeat": repeat,
        "tasks": list(bank),
        "fingerprint": hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest(),
        "metrics": {},
    }
    print(path, "真实模型" if live else "离线脚本回归", flush=True)
    rows = {mode: [] for mode in MODES}
    failures = 0
    with path.open("x", encoding="utf-8") as f:
        for run in range(repeat):
            for key, task in bank.items():
                for mode in MODES:
                    start = perf_counter()
                    try:
                        result = solve(key, task, mode, live)
                        failures = 0
                    except Exception as exc:
                        if not live:
                            raise
                        failures += 1
                        result = {
                            "task": key,
                            "mode": mode,
                            "live": live,
                            "model": report["model"],
                            "error": type(exc).__name__,
                            "seconds": perf_counter() - start,
                        }
                    result.update(repeat=run + 1, fingerprint=report["fingerprint"])
                    print(json.dumps(result), file=f, flush=True)
                    rows[mode].append(
                        {
                            k: v
                            for k, v in result.items()
                            if k in ("seconds", "calls", "tokens", "repairs", "ok", "error")
                        }
                    )
                    if failures >= 3:
                        raise RuntimeError("连续三次失败，已停止调用。详情见 JSONL。")
    for mode, results in rows.items():
        metrics = summarize(results)
        report["metrics"][mode] = metrics
        print(mode, metrics)
    output = path.with_suffix(".summary.json")
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(output)
    return report
