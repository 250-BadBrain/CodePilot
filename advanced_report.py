"""Recompute grades locally. No model or secret needed."""

import argparse
import csv
import json
import platform
from collections import Counter
from pathlib import Path
from statistics import median

from advanced import fingerprint
from advanced_tasks import suite
from analyze_live import chart
from benchmark import summarize
from engine import MODES, check


def audit(bank, log):
    rows = {}
    models = set()
    for line in log.read_text("utf8").splitlines():
        r = json.loads(line)
        key, mode = r["task"], r["mode"]
        t = bank[key]
        models.add(r["model"])
        if (
            (key, mode) in rows
            or mode not in MODES
            or not r["live"]
            or r["fingerprint"] != fingerprint(t)
            or len(models) > 1
        ):
            raise ValueError((key, mode))
        if not r.get("error"):
            calls = [e for e in r["events"] if "total_tokens" in e]
            if len(calls) != r["calls"] or sum(e["total_tokens"] for e in calls) != r["tokens"]:
                raise ValueError("usage mismatch")
            for part in ["public", "held"]:
                tests = check(r["code"], t[part])
                if tests != r[part]:
                    raise ValueError((key, mode, "unstable result", part))
            r["visible"] = all(x["ok"] for x in r["public"])
            r["hidden"] = all(x["ok"] for x in r["held"])
            if r["ok"] != (r["visible"] and r["hidden"]):
                raise ValueError("grade mismatch")
            before = check(r["initial"], t["public"] + t["held"])
            if r["before"] != all(x["ok"] for x in before):
                raise ValueError("initial grade mismatch")
        rows[key, mode] = r
    return rows


def diagnostic(group):
    ok = [r for r in group if "error" not in r]
    return {
        "completed": len(ok),
        "initial": sum(r["before"] for r in ok),
        "fixed": sum(not r["before"] and r["ok"] for r in ok),
        "lost": sum(r["before"] and not r["ok"] for r in ok),
        "missed": sum(r["visible"] and not r["hidden"] for r in ok),
        "repair_rounds": sum(r["repairs"] for r in ok),
        "tokens_total": sum(r["tokens"] for r in ok),
        "calls_total": sum(r["calls"] for r in ok),
        "seconds_total": sum(r["seconds"] for r in ok),
        "cases": sum(len(r["public"]) + len(r["held"]) for r in ok),
        "cases_passed": sum(x["ok"] for r in ok for x in r["public"] + r["held"]),
    }


def report(log, dest, partial=False):
    bank = suite()
    rows = audit(bank, log)
    keys = [k for k in bank if all((k, m) in rows for m in MODES)]
    if not keys or (not partial and len(keys) != len(bank)):
        raise ValueError(f"Only {len(keys)} fully paired tasks")
    dest.mkdir(parents=True, exist_ok=True)
    grouped = {m: [rows[k, m] for k in keys] for m in MODES}
    ordered = [rows[k, m] for k in keys for m in MODES]
    complete_keys = [k for k in keys if all("error" not in rows[k, m] for m in MODES)]
    paired = (
        {m: summarize([rows[k, m] for k in complete_keys]) for m in MODES} if complete_keys else {}
    )
    timeouts = log.with_suffix(".timeouts.jsonl")
    interruptions = (
        [json.loads(line) for line in timeouts.read_text("utf8").splitlines()]
        if timeouts.exists()
        else []
    )
    interruptions = [r for r in interruptions if r["task"] in keys]
    counts = Counter((r["task"], r["mode"]) for r in interruptions)
    metrics = {m: {**summarize(rs), **diagnostic(rs)} for m, rs in grouped.items()}
    categories = {
        g: {m: sum(rows[k, m]["ok"] for k in keys if bank[k]["group"] == g) for m in MODES}
        for g in dict.fromkeys(bank[k]["group"] for k in keys)
    }
    data = {
        "live": True,
        "model": ordered[0]["model"],
        "stream": False,
        "tools": False,
        "repeat": 1,
        "python": platform.python_version(),
        "tasks": keys,
        "fingerprint": fingerprint({k: bank[k] for k in keys}),
        "metrics": metrics,
        "categories": categories,
        "targetTasks": len(bank),
        "paired": paired,
        "categoryTotals": dict(Counter(bank[k]["group"] for k in keys)),
        "recordCount": len(rows),
        "completeOutputs": sum("error" not in r for r in rows.values()),
        "timeoutCount": len(interruptions),
    }
    # Replay a minimal counterexample offline. It is not included in the benchmark score.
    sort_row = rows.get(("natural", "reflect"))
    if "natural" in keys and sort_row and sort_row.get("before") and not sort_row["ok"]:
        case = [([["a", "1"]], ["1", "a"])]
        original = check(sort_row["initial"], case)[0]
        revised = check(sort_row["code"], case)[0]
        if original["ok"] and not revised["ok"]:
            data["regression"] = {
                "input": original["args"][0],
                "before": original["actual"],
                "after": revised["actual"],
                "initial": sort_row["initial"],
                "code": sort_row["code"],
                "failedPublic": sum(not t["ok"] for t in sort_row["public"]),
                "failedHeld": sum(not t["ok"] for t in sort_row["held"]),
            }
    (dest / "advanced.summary.json").write_text(
        json.dumps(data, indent=2, ensure_ascii=False), encoding="utf8"
    )
    with (dest / "tasks.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "task",
                "title",
                "group",
                "mode",
                "initial_ok",
                "public_ok",
                "held_ok",
                "final_ok",
                "public_passed",
                "held_passed",
                "held_total",
                "repairs",
                "seconds",
                "calls",
                "tokens",
                "timeouts",
                "error",
            ]
        )
        for r in ordered:
            k = r["task"]
            w.writerow(
                [
                    k,
                    bank[k]["title"],
                    r["group"],
                    r["mode"],
                    r.get("before"),
                    r.get("visible"),
                    r.get("hidden"),
                    r["ok"],
                    sum(x["ok"] for x in r.get("public", [])),
                    sum(x["ok"] for x in r.get("held", [])),
                    len(bank[k]["held"]),
                    r.get("repairs"),
                    r["seconds"],
                    r.get("calls"),
                    r["tokens"],
                    counts[k, r["mode"]],
                    r.get("error", ""),
                ]
            )
    totals = diagnostic(ordered)
    md = [
        "# CodePilot 进阶实验" + ("（阶段报告）" if len(keys) < len(bank) else ""),
        "",
        f"华为云 {data['model']}，温度 0，非流式文本。每道题按固定顺序运行四种策略各一遍。每个策略均拿到相同的题目和 3 个公开用例，修复题还提供相同的错误代码。只有通过全部公开及保留用例才计为成功。",
        "",
        f"共 {len(keys)} 题、{len(ordered)} 条任务记录。完整返回 {totals['completed']} 条，累计 {totals['calls_total']} 次可核对的模型调用、{totals['tokens_total']:,} Token、{totals['seconds_total'] / 60:.2f} 分钟。接口超时 {len(interruptions)} 次，未完成请求可能另有用量。完整记录重跑了 {totals['cases']} 个终稿用例，其中 {totals['cases_passed']} 个通过。",
        "",
        "| 策略 | 通过 | 通过率 | 平均秒数 | 平均 Token | 调用次数 | 接口失败任务 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    if len(keys) < len(bank):
        md[2:2] = [
            f"已保存 {len(rows)}/{len(bank) * len(MODES)} 条记录。以下比较只纳入四组都已有记录的 {len(keys)} 道题，尚缺组别的题目暂不参加比较。",
            "",
        ]
    for m, label in MODES.items():
        a = metrics[m]
        n = a["completed"] or 1
        md.append(
            f"| {label} | {a['passed']}/{len(keys)} | {a['passed'] / len(keys):.1%} | {a['seconds_total'] / n:.2f} | {a['tokens_total'] / n:,.1f} | {a['calls_total']} | {a['errors']} |"
        )
    md += [
        "",
        "均值仅统计有完整记录的任务。接口失败任务计入总题数，单列呈现。超时重试的额外用量不计入完整记录。",
        "",
        "## 分类通过题数",
        "",
        "| 类别 | 题数 | " + " | ".join(MODES.values()) + " |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for g, values in categories.items():
        md.append(
            f"| {g} | {sum(bank[k]['group'] == g for k in keys)} | "
            + " | ".join(map(str, values.values()))
            + " |"
        )
    if complete_keys:
        (dest / "cost.svg").write_text(chart(rows, complete_keys), encoding="utf8")
        md += [
            "",
            "## 同题开销与正确率",
            "",
            f"只比较四组均返回代码的 {len(complete_keys)} 道题。每组使用完全相同的题目，接口失败的题目在四组中一并移除。时间不含超时重试。",
            "",
            "![进阶题平均耗时与 Token 用量](cost.svg)",
            "",
            "| 策略 | 通过 | 平均秒数 | 中位秒数 | 平均 Token | Token 中位数 |",
            "|---|---:|---:|---:|---:|---:|",
        ]
        for mode, label in MODES.items():
            value = paired[mode]
            seconds = median(rows[k, mode]["seconds"] for k in complete_keys)
            tokens = median(rows[k, mode]["tokens"] for k in complete_keys)
            md.append(
                f"| {label} | {value['passed']}/{value['count']} | {value['seconds']:.2f} | {seconds:.2f} | {value['tokens']:,.1f} | {tokens:,.1f} |"
            )
        largest = max((rows[k, m] for k in complete_keys for m in MODES), key=lambda r: r["tokens"])
        md += [
            "",
            f"同题样本中用量最高的是「{bank[largest['task']]['title']}」的{MODES[largest['mode']]}组，记录为 {largest['tokens']:,} Token、{largest['seconds']:.2f} 秒。",
        ]
    md += [
        "",
        "## 初稿与终稿",
        "",
        "| 策略 | 初稿通过 | 失败转通过 | 通过转失败 | 公开通过但保留失败 | 执行后修复轮数 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for m, label in MODES.items():
        d = metrics[m]
        md.append(
            f"| {label} | {d['initial']} | {d['fixed']} | {d['lost']} | {d['missed']} | {d['repair_rounds']} |"
        )
    md += [
        "",
        "初稿是 Coder 第一次输出的候选，修复题原始错误代码不计作初稿。保留用例只在本地用于评估，未反馈给模型。自我反思组的一次改写不计入执行后修复轮数。",
        "",
        "## 未通过或曾修复的任务",
        "",
    ]
    for r in ordered:
        if r["ok"] and r["before"]:
            continue
        title = bank[r["task"]]["title"]
        if "error" in r:
            why = "接口失败，未取得有效输出"
        elif r["ok"]:
            why = "初稿失败，终稿通过"
        else:
            why = "保留测试失败" if r["visible"] else "公开测试失败"
            first = next(t for t in r["public"] + r["held"] if not t["ok"])
            detail = json.dumps(first, ensure_ascii=False).replace(chr(96), "'")
            why += "。首个反例 " + chr(96) + detail[:320] + chr(96)
        md.append(f"- {title} · {MODES[r['mode']]} · {why}")
    if md[-1] == "":
        md.append("完整记录中的初稿和终稿均通过。")
    if "regression" in data:
        case = data["regression"]
        md += [
            "",
            "## 稳定自然排序为何在审查后失败",
            "",
            f"题目要求数字段排在字母段前。初稿通过全部用例，Reviewer 改写后有 {case['failedPublic']} 个公开用例和 {case['failedHeld']} 个保留用例失败。自我反思组没有接收执行反馈。",
            "",
            f"本地追加最小反例 `{json.dumps(case['input'])}`，初稿返回 `{json.dumps(case['before'])}`，终稿返回 `{json.dumps(case['after'])}`。这个追加用例不计入得分。",
        ]
        if "return p.t-q.t" in case["initial"] and "return p.d?1:-1" in case["code"]:
            md += [
                "",
                "初稿将数字标为 0、字母标为 1，使用 `return p.t-q.t` 排序。终稿改用布尔值标记，遇到数字段时 `return p.d?1:-1` 返回正数，把数字排到了字母后面。",
            ]
        md += [
            "",
            "<details><summary>查看两版原始函数</summary>",
            "",
            "初稿",
            "",
            "~~~js",
            case["initial"],
            "~~~",
            "",
            "终稿",
            "",
            "~~~js",
            case["code"],
            "~~~",
            "",
            "</details>",
        ]
    if counts:
        md += ["", "## 超时记录", ""]
        for (k, m), n in counts.items():
            md.append(f"- {bank[k]['title']} · {MODES[m]} · {n} 次超时")
    md += [
        "",
        "## 实验边界",
        "",
        "评测只验证函数输出和输入不变性，未自动评分复杂度、内部辅助函数组织或算法选型。每题各组独立生成，调用预算不同，单次观测不能证明策略间的因果关系。时间包含网络和推理等待。",
        "",
        f"题库指纹 {data['fingerprint']}。可下载 [逐题记录](tasks.csv) 和 [网页汇总](advanced.summary.json)。",
    ]
    (dest / "results.md").write_text(
        "\n".join(md) + "\n", encoding="utf8", errors="backslashreplace"
    )
    print("\n".join(md[4:11]))
    return data


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("log", type=Path)
    p.add_argument("directory", type=Path)
    p.add_argument("--partial", action="store_true")
    p.add_argument("--dashboard", action="store_true", help="更新网页中的进阶实验汇总")
    args = p.parse_args()
    result = report(args.log, args.directory, args.partial)
    if args.dashboard:
        sample = Path(__file__).with_name("sample.json")
        contents = json.loads(sample.read_text(encoding="utf8"))
        contents["advanced"] = result
        temp = sample.with_suffix(".json.tmp")
        temp.write_text(json.dumps(contents, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
        temp.replace(sample)
