import json
import os
import re
import time

import quickjs

from provider import model_call
from tasks import answers

MODES = {
    "direct": "直接生成",
    "reflect": "自我反思",
    "feedback": "执行反馈",
    "team": "多智能体协作",
}


def execute(code, args):
    ctx = quickjs.Context()
    ctx.set_memory_limit(16 * 1024 * 1024)
    ctx.set_max_stack_size(512 * 1024)
    ctx.set_time_limit(0.15)
    ctx.eval("""const encode = JSON.stringify.bind(JSON);
    const finite = Number.isFinite;
    const run = (fn, args) => {
      const value = fn(...args);
      if(typeof value === 'number' && !finite(value)) throw Error('Non-finite number');
      return encode([encode(value),args]);
    };""")
    raw = ctx.eval("run((" + code + "\n)," + json.dumps(args) + ")")
    value, after = json.loads(raw)
    if json.dumps(after) != json.dumps(args):
        raise ValueError("输入被修改")
    return json.loads(value)


def check(code, cases):
    results = []
    for args, expected in cases:
        try:
            value = execute(code, args)
            ok = json.dumps(value, sort_keys=True) == json.dumps(expected, sort_keys=True)
        except (quickjs.JSException, ValueError, TypeError, RecursionError, OverflowError) as e:
            value, ok = str(e)[:180], False
        results.append({"args": args, "expected": expected, "actual": value, "ok": ok})
    return results


def solve(key, task, mode="team", live=False, emit=lambda event: None, settings=None):
    started = time.perf_counter()
    events, usage = [], []

    def log(role, text, **metrics):
        event = dict(
            role=role,
            text=text,
            step=len(events) + 1,
            elapsed_ms=round((time.perf_counter() - started) * 1000, 2),
            **metrics,
        )
        events.append(event)
        emit(event)

    def ask(role, prompt, fixture):
        before = time.perf_counter()
        metrics = {}
        if live:
            content, metrics = model_call(
                role, prompt, lambda part: emit({"delta": part, "role": role}), settings
            )
            usage.append(metrics["total_tokens"])
            if role != "Planner" and os.getenv("CODEPILOT_TOOLS") == "1":
                metrics["tool"] = "run_validation"
        else:
            content = fixture
        content = re.sub(r"^\x60{3}(?:javascript|js|json)?\s*|\s*\x60{3}$", "", content).strip()
        log(role, content, duration_ms=round((time.perf_counter() - before) * 1000, 2), **metrics)
        return content

    visible = list(zip(task.visible, answers[key][: len(task.visible)], strict=True))
    held = list(zip(task.held, answers[key][len(task.visible) :], strict=True))
    spec = (
        task.spec
        + " 禁止修改输入。示例 [参数列表,返回值] "
        + json.dumps(visible, ensure_ascii=False)
    )
    instruction = "\n只返回一个同步 JavaScript 函数表达式，无分号结尾，无 Markdown，无 Node API，返回 JSON 可表示的值。"
    plan = ""
    if mode == "team":
        plan = ask("Planner", spec + "\n简述算法和边界条件。", task.hint)
    code = ask("Coder", spec + "\n" + plan + instruction, task.draft).rstrip(";")
    initial = code
    first = check(initial, visible)
    if mode == "reflect":
        code = ask(
            "Reviewer", spec + "\n审查并改进这份代码：" + code + instruction, task.fixed
        ).rstrip(";")
    repairs = 0
    if mode in ("team", "feedback"):
        for i in range(3):
            tests = first if not i else check(code, visible)
            feedback = json.dumps(tests, ensure_ascii=False)
            log("Tester", feedback)
            if all(t["ok"] for t in tests) or i == 2:
                break
            repairs += 1
            code = ask(
                "Debugger" if mode == "team" else "Coder",
                spec + "\n修复代码 " + code + "\n执行结果 " + feedback + instruction,
                task.fixed,
            ).rstrip(";")
    public = (
        tests
        if mode in ("team", "feedback")
        else first
        if mode == "direct"
        else check(code, visible)
    )
    final = check(code, held)
    passed = sum(t["ok"] for t in final)
    log("Judge", f"保留测试通过 {passed} / {len(final)}")
    return {
        "task": key,
        "mode": mode,
        "live": live,
        "model": (settings or os.environ).get("CODEPILOT_MODEL") if live else "fixture",
        "repairs": repairs,
        "initial_public": first,
        "initial": initial,
        "code": code,
        "public": public,
        "held": final,
        "events": events,
        "ok": all(t["ok"] for t in public + final),
        "calls": len(usage),
        "tokens": None if None in usage else sum(usage),
        "seconds": round(time.perf_counter() - started, 4),
    }
