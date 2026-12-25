"""Built-in tasks and read-only GCAH fixture adapter."""

import json
from dataclasses import dataclass
from pathlib import Path

from exercises import EXERCISES


@dataclass
class Task:
    title: str
    spec: str
    visible: list
    held: list
    draft: str = ""
    fixed: str = ""
    hint: str = ""


def tasks(gcah=None):
    data = {
        "runs": Task(
            "连续字符压缩",
            "输入字符串，将连续相同的字符压缩为一个，保留后续再次出现的字符。按 Unicode 码点处理。",
            [["aaabb"], ["aabba"]],
            [[""], ["🙂🙂a🙂"], ["zzzzz"], ["abcba"]],
            "s => [...new Set(s)].join('')",
            "s => Array.from(s).filter((c, i, a) => i === 0 || c !== a[i-1]).join('')",
            "比较相邻字符，全局去重会丢失非连续重复项。",
        ),
        "rotate": Task(
            "数组循环右移",
            "将数组循环右移 k 位，返回新数组。k 为整数，负值表示左移。",
            [[[1, 2, 3], 1], [[1, 2, 3], 4]],
            [[[], 3], [[1, 2, 3], -4], [[1], 0], [[2, 4, 6, 8], 6]],
            "(a,k) => a.slice(-k).concat(a.slice(0,-k))",
            "(a,k) => { const n=a.length; if(!n) return []; const d=((k%n)+n)%n; return a.slice(n-d).concat(a.slice(0,n-d)); }",
            "将偏移量按长度取模，单独处理空数组。",
        ),
        "pairs": Task(
            "配对计数",
            "给定整数数组和目标值，统计和等于目标值的下标对 i < j 的数量。",
            [[[1, 2, 3], 4], [[2, 2, 2], 4]],
            [[[], 0], [[-1, 1, 0, 0], 0], [[3, 3, 3, 3], 6], [[1], 2]],
            "(a,t) => a.filter((v,i) => a.slice(i+1).includes(t-v)).length",
            """(a,t) => {
  const seen = new Map();
  let count = 0;
  for (const x of a) {
    count += seen.get(t-x) || 0;
    seen.set(x, (seen.get(x) || 0) + 1);
  }
  return count;
}""",
            "记录已出现数字的频次，每次累加补数的频次。",
        ),
    }
    for key, title, spec, draft, fixed, examples in EXERCISES:
        args = [[arg] for arg, _ in examples]
        data[key] = Task(
            title,
            spec + " 函数只接收一个参数。",
            args[:2],
            args[2:],
            draft,
            fixed,
            "先核对公开样例，再检查边界输入。",
        )
    inputs = {
        "stable-deduplication": (
            [[[2, 0, 2, ""]], [[]]],
            [[[1, 1, 0, 1]], [[False, 0, False]], [["b", "a", "b"]]],
        ),
        "empty-average": ([[[]], [[1, 3]]], [[[0, 4]], [[-4, 1]], [[0]]]),
        "immutable-sort": ([[[10, 2]], [[]]], [[[-1, -2, 3]], [[1, 1, 0]], [[21, 3, 4]]]),
        "unicode-reversal": ([["a🙂"], ["abc"]], [[""], ["猫🐈狗"], ["🚀🌙"]]),
        "utc-leap-day": (
            [["2024-02-29"], ["2023-01-01"]],
            [["1999-12-31"], ["2000-02-28"], ["1900-02-28"]],
        ),
    }
    if not gcah:
        bundled = json.loads(
            Path(__file__).with_name("gcah_cases.json").read_text(encoding="utf-8")
        )
        for key, (visible, held) in inputs.items():
            data[key] = Task(
                **bundled[key], visible=visible, held=held, hint="检查边界条件与输入约束。"
            )
        return data
    # Parse only literal string arguments. Never execute TypeScript or Node test scripts.
    for line in (
        (Path(gcah) / "apps/cli/src/evaluation-cases.ts").read_text(encoding="utf-8").splitlines()
    ):
        if not line.strip().startswith('repair("'):
            continue
        rest = line.split("repair(", 1)[1]
        key, _ = json.JSONDecoder().raw_decode(rest)
        if key not in inputs:
            continue
        fields = []
        for _ in range(6):
            field, end = json.JSONDecoder().raw_decode(rest)
            fields.append(field)
            rest = rest[end:].lstrip(", ")
        _, title, _, spec, draft, fixed = fields

        def expression(s, key=key):
            if not s.startswith("module.exports = "):
                raise ValueError(key)
            return s.split(" = ", 1)[1].strip().removesuffix(";")

        data[key] = Task(
            title,
            spec,
            *inputs[key],
            expression(draft),
            expression(fixed),
            "检查边界条件与输入约束。",
        )
    missing = inputs.keys() - data.keys()
    if missing:
        raise ValueError(f"GCAH 格式不匹配，缺少 {missing}")
    return data


# Independent expectations in visible + held order.
answers = {
    "runs": ["ab", "aba", "", "🙂a🙂", "z", "abcba"],
    "rotate": [[3, 1, 2], [3, 1, 2], [], [2, 3, 1], [1], [6, 8, 2, 4]],
    "pairs": [1, 3, 0, 2, 6, 0],
    "stable-deduplication": [[2, 0, ""], [], [1, 0], [False, 0], ["b", "a"]],
    "empty-average": [None, 2, 2, -1.5, 0],
    "immutable-sort": [[2, 10], [], [-2, -1, 3], [0, 1, 1], [3, 4, 21]],
    "unicode-reversal": ["🙂a", "cba", "", "狗🐈猫", "🌙🚀"],
    "utc-leap-day": ["2024-03-01", "2023-01-02", "2000-01-01", "2000-02-29", "1900-03-01"],
}

answers.update({key: [v for _, v in cases] for key, *_, cases in EXERCISES})
