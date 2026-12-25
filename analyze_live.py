"""Audit the paired model runs without making additional provider calls."""

import argparse
import csv
import hashlib
import json
from html import escape
from pathlib import Path
from statistics import mean, median

from engine import MODES, check
from tasks import answers, tasks


def audit(log):
    bank = tasks()
    manifest = [(k, vars(t), answers[k]) for k, t in bank.items()]
    fp = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    rows = {}
    models = set()
    for line in log.read_text(encoding="utf8").splitlines():
        row = json.loads(line)
        key, mode = row["task"], row["mode"]
        task = bank[key]
        models.add(row["model"])
        if (
            not row["live"]
            or (key, mode) in rows
            or mode not in MODES
            or row["fingerprint"] != fp
            or len(models) != 1
        ):
            raise ValueError("不同实验或重复记录")
        cases = list(zip(task.visible + task.held, answers[key], strict=True))
        saved = row["public"] + row["held"]
        if [(t["args"], t["expected"]) for t in saved] != cases:
            raise ValueError(f"{key} 测试集变化")
        if row["ok"] != all(t["ok"] for t in saved):
            raise ValueError(f"{key} 评分不一致")
        calls = [e for e in row["events"] if "total_tokens" in e]
        if len(calls) != row["calls"] or row["tokens"] != sum(e["total_tokens"] for e in calls):
            raise ValueError(f"{key} 模型用量不完整")
        # Re-test only the original draft. This never sends held cases to a model.
        row["before"] = all(t["ok"] for t in check(row["initial"], cases))
        row["title"] = task.title
        row["visible_count"] = sum(t["ok"] for t in row["public"])
        row["held_count"] = sum(t["ok"] for t in row["held"])
        row["changed"] = row["initial"] != row["code"]
        rows[key, mode] = row
    keys = [k for k in bank if all((k, m) in rows for m in MODES)]
    return rows, keys


def chart(rows, keys):
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 350" width="960" height="350" role="img" aria-label="各策略平均耗时和 Token 开销">',
        '<rect width="960" height="350" rx="16" fill="#f4f6fb"/>',
        '<g font-family="Microsoft YaHei, sans-serif" fill="#192238" font-size="16">',
    ]

    def label(x, y, value, style=""):
        svg.append(f'<text x="{x}" y="{y}" {style}>{escape(str(value))}</text>')

    label(30, 42, "单题平均开销", 'font-size="22" font-weight="bold"')
    label(925, 42, f"{len(keys)} 道题 · 每题每组一次", 'text-anchor="end" fill="#54617b"')
    for i, m in enumerate(MODES):
        label(30, 127 + i * 59, MODES[m])
    for field, title, x, color in [
        ("seconds", "耗时（秒）", 180, "#544bc8"),
        ("tokens", "Token 用量", 565, "#087f78"),
    ]:
        label(x, 83, title)
        values = [mean(rows[k, m][field] for k in keys) for m in MODES]
        for i, value in enumerate(values):
            y = 109 + i * 59
            width = 255 * value / (max(values) or 1)
            svg.append(f'<rect x="{x}" y="{y}" width="255" height="24" rx="4" fill="#dee4ef"/>')
            svg.append(
                f'<rect x="{x}" y="{y}" width="{width:.2f}" height="24" rx="4" fill="{color}"/>'
            )
            label(x + 268, y + 18, f"{value:,.2f}" if field == "seconds" else f"{value:,.1f}")
    return "".join(svg) + "</g></svg>"


def write_report(log, directory):
    rows, keys = audit(log)
    if not keys:
        raise ValueError("尚无完整四组数据")
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "cost.svg").write_text(chart(rows, keys), encoding="utf8")
    sample = rows[keys[0], "direct"]
    ordered = [rows[k, m] for k in keys for m in MODES]
    with (directory / "tasks.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "task",
                "title",
                "mode",
                "before",
                "ok",
                "visible_count",
                "held_count",
                "changed",
                "repairs",
                "seconds",
                "calls",
                "tokens",
            ],
            extrasaction="ignore",
        )
        writer.writeheader()
        writer.writerows(ordered)

    def total(field):
        return sum(r[field] for r in ordered)

    md = [
        "# CodePilot 四组对照实验",
        "",
        f"华为云 · {sample['model']} · 温度 0 · 单轮 · 非流式文本 · {len(keys)} 道相同题目",
        "",
        f"共 {len(ordered)} 次任务，{total('calls')} 次成功模型调用，{total('tokens'):,} Token。成功任务及未通过测试的任务累计耗时 {total('seconds') / 60:.2f} 分钟。用量按模型接口返回值相加，未计入连接探测和未返回完整记录的请求。",
        "",
        "| 策略 | 通过题数 | 通过率 | 均时（秒） | 中位数（秒） | 平均 Token | 总 Token | 调用次数 | 执行后修复轮数 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for mode, label in MODES.items():
        group = [rows[k, mode] for k in keys]
        passed = sum(r["ok"] for r in group)
        times = [r["seconds"] for r in group]
        tokens = sum(r["tokens"] for r in group)
        md.append(
            f"| {label} | {passed}/{len(keys)} | {passed / len(keys):.1%} | {mean(times):.2f} | {median(times):.2f} | {tokens / len(keys):,.1f} | {tokens:,} | {sum(r['calls'] for r in group)} | {sum(r['repairs'] for r in group)} |"
        )
    md += [
        "",
        "## 修复效果",
        "",
        "初稿在全部生成结束后由本地 QuickJS 补测。各组分别生成初稿，组间差异可能来自采样波动。只有执行反馈组和多智能体组可以在修复时看到公开测试日志。自我反思组会额外审查一次，计入调用次数。",
        "",
        "| 策略 | 初稿通过 | 代码文本变化 | 失败转通过 | 通过转失败 |",
        "|---|---:|---:|---:|---:|",
    ]
    for mode, label in MODES.items():
        group = [rows[k, mode] for k in keys]
        md.append(
            f"| {label} | {sum(r['before'] for r in group)} | {sum(r['changed'] for r in group)} | {sum(not r['before'] and r['ok'] for r in group)} | {sum(r['before'] and not r['ok'] for r in group)} |"
        )
    md += [
        "",
        "## 单题示例 · 连续字符压缩",
        "",
        "| 策略 | 公开测试 | 保留测试 | 秒 | Token |",
        "|---|---:|---:|---:|---:|",
    ]
    for mode, label in MODES.items():
        r = rows[keys[0], mode]
        md.append(
            f"| {label} | {r['visible_count']}/{len(r['public'])} | {r['held_count']}/{len(r['held'])} | {r['seconds']:.2f} | {r['tokens']} |"
        )
    md += ["", "## 未通过的任务", ""]
    if all(r["ok"] for r in ordered):
        md.append("所有终稿均通过了现有用例。有限的测试覆盖无法证明任意输入均正确。")
    for r in ordered:
        if not r["ok"]:
            part = "公开" if r["visible_count"] < len(r["public"]) else "保留"
            t = next(t for t in r["public"] + r["held"] if not t["ok"])
            md.append(
                f"- {r['title']} · {MODES[r['mode']]} · {part}测试。首个失败用例为 "
                + chr(96)
                + json.dumps(t, ensure_ascii=True)
                + chr(96)
            )
    md += [
        "",
        "## 复现与局限",
        "",
        f"题库指纹 {sample['fingerprint']}。逐题数据见 [tasks.csv](tasks.csv)。四组依次调用同一模型，每道题同时通过公开与保留用例才算通过。各组调用预算不同，网络与排队时间包含在耗时中。单轮结果仅描述本次样本。",
    ]
    md.insert(md.index("## 修复效果"), "![单题平均耗时和 Token 用量](cost.svg)\n")
    (directory / "results.md").write_text("\n".join(md) + "\n", encoding="utf8")
    print("\n".join(md[:11]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("log", type=Path)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    write_report(args.log, args.directory)
