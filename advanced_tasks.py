"""Deterministic public examples and independent local tests for CodePilot."""

import itertools as it
import random
import re
from collections import Counter, OrderedDict
from urllib.parse import unquote_plus


def suite():
    bank = {}
    rng = random.Random(20261221)

    def add(key, group, title, spec, oracle, examples, extra, bug=""):
        # Each item has exactly one argument, including structured arrays.
        if bug:
            spec = "修复下列有缺陷的 JavaScript 函数，返回完整替代函数。\n" + bug + "\n" + spec
        spec += " 只接收一个参数。使用纯 ECMAScript，无浏览器或 Node API。"
        if group == "组合":
            spec += " 将各阶段封装为函数内部的多个辅助函数，最终只输出一个函数表达式。"
        cases = []
        for x in it.chain(examples, extra):
            if any(x == args[0] and repr(x) == repr(args[0]) for args, _ in cases):
                continue
            cases.append([[x], oracle(x)])
        assert len(examples) == 3 and len(cases) >= 8 and key not in bank, key
        bank[key] = {
            "title": title,
            "group": group,
            "spec": spec,
            "bug": bug,
            "public": cases[:3],
            "held": cases[3:],
        }

    def fix(key, title, spec, bug, oracle, examples, extra):
        add(key, "修复", title, spec, oracle, examples, extra, bug)

    # GCAH-derived requirements adapted to a single JSON argument.
    fix(
        "lower",
        "首次定位",
        "[升序整数数组,target]，二分查找首个目标下标，不存在返回 -1。",
        "([a,x])=>{let l=0,r=a.length-1;while(l<=r){let m=(l+r)>>1;if(a[m]===x)return m;if(a[m]<x)l=m+1;else r=m-1}return -1}",
        lambda p: p[0].index(p[1]) if p[1] in p[0] else -1,
        [[[2, 2, 2], 2], [[], 5], [[0, 2], 1]],
        ([sorted(rng.choices(range(-3, 5), k=i)), rng.randrange(-4, 5)] for i in range(1, 41)),
    )

    def money(a):
        if not all(re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?", s) for s in a):
            return None
        cents = sum(int(s.split(".")[0]) * 100 + int((s.partition(".")[2] + "00")[:2]) for s in a)
        return f"{cents // 100}.{cents % 100:02d}"

    fix(
        "money",
        "精确汇总",
        "非负金额字符串数组，整数部分为一位或多位 ASCII 数字，允许前导零。可选小数点后必须有一至两位数字。任一非法则返回 null，否则精确求和，输出两位小数。整数部分最长 40 位。",
        "a=>a.reduce((s,x)=>s+Number(x),0).toFixed(2)",
        money,
        [["0.1", "2.07"], ["1.005"], []],
        [
            ["999999999999999999999999.99", "0.01"],
            ["001.2"],
            [".2"],
            ["1."],
            ["2e5"],
            [" 1"],
            ["0x1"],
            ["-1"],
            ["1\n"],
            [""],
            ["9" * 40, "3.3"],
        ],
    )

    def query(s):
        out = {}
        for item in s.removeprefix("?").split("&"):
            if item:
                k, _, v = item.partition("=")
                out.setdefault(unquote_plus(k), []).append(unquote_plus(v))
        return list(map(list, out.items()))

    fix(
        "query",
        "查询串归组",
        "输入合法 UTF-8 百分号编码的查询串。去掉至多一个开头的 ?，按 & 分段，跳过空段，只在第一个 = 分割，无等号则值为空。键值中 + 视为空格后再百分号解码，按解码后的键首次出现顺序返回 [键,值数组] 的数组。允许空键。",
        "s=>s.split('&').map(p=>p.split('='))",
        query,
        ["?a=b+c&a=%2B", "x=2=3&k", ""],
        [
            "?",
            "?=x&&=y",
            "2=b&1=c&2=d",
            "__proto__=&constructor",
            "q=%E4%B8%AD",
            "%61=1&a=2",
            "??q",
            "a%3Db=x%26y",
            "a+b=x&a%20b=y",
        ],
    )

    fix(
        "bytes",
        "UTF-8 长度",
        "输入 Unicode 字符串，返回 UTF-8 编码字节数。",
        "s=>s.length",
        lambda s: len(s.encode()),
        ["a🙂", "猫", ""],
        ["\0", "\u007f", "\u0080", "\u07ff", "\u0800", "e\u0301", "👩‍💻", "😀" * 120, "\U0010ffff"],
    )

    def page(p):
        a, n, k = p
        return a[(n - 1) * k : n * k] if all(type(x) is int and x > 0 for x in [n, k]) else None

    fix(
        "page",
        "分页参数",
        "输入 [数组,页码,页长]，页码从 1 开始，页码和页长都必须为正整数数值，否则返回 null。越界页返回空数组。",
        "([a,n,k])=>a.slice(n*k,(n+1)*k)",
        page,
        [[[1, 2, 3], 2, 2], [[], 1, 3], [[0], 0, 1]],
        (
            [[1, 0, 2, 3], n, k]
            for n, k in it.product([1, 2, 6, -2, 1.5, "2", True, None], [2, 0, 1.5, "1"])
        ),
    )

    def inventory(a):
        c = Counter()
        for key, n in a:
            c[key] += n
        return list(map(list, c.items()))

    fix(
        "stock-ledger",
        "库存归并",
        "输入 [货号字符串,整数增量] 的数组，按货号首次出现顺序输出 [货号,累计数量] 的数组。保留零和负数。",
        "a=>Array.from(new Map(a))",
        inventory,
        [[["b", 2], ["a", 1], ["b", -2]], [], [["2", 0]]],
        (
            [
                [rng.choice(["10", "2", "__proto__", "a", "", "猫"]), rng.randint(-3, 3)]
                for _ in range(n)
            ]
            for n in range(1, 22)
        ),
    )

    def cycle(a):
        deg = [0] * len(a)
        for u in it.chain.from_iterable(a):
            deg[u] += 1
        queue = [i for i, d in enumerate(deg) if not d]
        for u in queue:
            for v in a[u]:
                deg[v] -= 1
                if not deg[v]:
                    queue.append(v)
        return len(queue) != len(a)

    fix(
        "cycle",
        "有向图环",
        "输入有向图的邻接表数组，第 i 项存放 i 的出邻居下标。可有平行边、自环、非连通分量。判断是否有环。",
        "a=>a.some((row,i)=>row.includes(i))",
        cycle,
        [[[1], [0]], [[1, 2], [2], []], []],
        [[[0]], [[], [2], [1]], [[1, 1], []]]
        + [[[i for i in range(n) if rng.random() < 0.16] for _ in range(n)] for n in range(2, 19)],
    )

    def lru(p):
        k, ops = p
        cache = OrderedDict()
        res = []
        for op in ops:
            x = op[0]
            if len(op) == 2:
                cache[x] = op[1]
            else:
                res.append(cache.get(x))
            if x in cache:
                cache.move_to_end(x)
            if len(cache) > k:
                cache.popitem(last=False)
        return res

    fix(
        "lru",
        "LRU 缓存",
        "[非负容量,操作数组]。操作 [键,整数值] 写入，[键] 读取。字符串键。写入及命中均刷新最近使用次序，超容量淘汰最久未用项。返回所有读取结果，缺失为 null。",
        "([k,ops])=>{let c=new Map,r=[];for(let o of ops){if(o.length===1)r.push(c.get(o[0])||null);else c.set(...o);if(c.size>k)c.delete(c.keys().next().value)}return r}",
        lru,
        [
            [1, [["a", 0], ["a"]]],
            [2, [["a", 1], ["b", 2], ["a"], ["c", 3], ["b"]]],
            [0, [["z", 4], ["z"]]],
        ],
        (
            [
                n % 4,
                [
                    [rng.choice(["", "a", "b", "c", "d"])]
                    + ([rng.randint(-1, 2)] if rng.random() < 0.55 else [])
                    for _ in range(24)
                ],
            ]
            for n in range(24)
        ),
    )

    def window(p):
        a, k = p
        return [max(a[i : i + k]) for i in range(len(a) - k + 1)]

    fix(
        "window",
        "窗口过期",
        "输入 [整数数组,正整数窗口长度]，返回每个完整滑动窗口的最大值，窗口大于数组长度返回空数组。",
        "([a,k])=>{let q=[],out=[];a.forEach((x,i)=>{while(q.length&&q.at(-1)<x)q.pop();q.push(x);if(i>=k-1)out.push(q[0])});return out}",
        window,
        [[[4, 1, 2], 2], [[], 3], [[2, 2], 1]],
        ([[rng.randrange(-6, 4) for _ in range(n)], rng.randrange(1, 7)] for n in range(1, 30)),
    )

    def paths(a):
        cwd = []
        for x in a.split("/"):
            if x == "..":
                if cwd:
                    cwd.pop()
            elif x and x != ".":
                cwd.append(x)
        return "/" + "/".join(cwd)

    fix(
        "normal",
        "路径化简",
        "输入绝对 POSIX 路径。合并重复 /，忽略整段 .，整段 .. 回退一级且不能越过根，其他段原样保留。非根输出无尾斜杠。",
        "s=>'/'+s.split('/').filter(x=>x&&!x.startsWith('.')).join('/')",
        paths,
        ["/a/../b", "/.hidden/", "/"],
        ["/../../a", "///", "/a.b/./...", "/😀/x/../", "/a/b/../../c", "/ /a..", "/./../.x/."],
    )

    def algo(key, title, spec, oracle, examples, extra):
        add(key, "算法", title, spec, oracle, examples, extra)

    def slices(a):
        return [a[i:j] for i in range(len(a)) for j in range(i + 1, len(a) + 1)]

    def interval_sum(p):
        a, l, h = p
        return sum(l <= sum(s) <= h for s in slices(a))

    algo(
        "ranges",
        "区间和计数",
        "[整数数组,L,H]。统计和在闭区间 [L,H] 内的非空连续子数组个数，相同内容不同位置分别计数。数组长度不超过 60。",
        interval_sum,
        [[[-2, 5, -1], -2, 2], [[0, 0], 0, 0], [[], 1, 2]],
        (
            [[rng.randint(-10, 10) for _ in range(n)], rng.randint(-12, 0), rng.randint(0, 12)]
            for n in range(1, 45)
        ),
    )

    def schedule(a):
        best = (0, 0)
        for n in range(1, len(a) + 1):
            for s in it.combinations(sorted(a), n):
                if all(x[1] <= y[0] for x, y in it.pairwise(s)):
                    best = max(best, (sum(x[2] for x in s), -n))
        return [best[0], -best[1]]

    algo(
        "schedule",
        "带权调度",
        "输入至多 10 个 [开始,结束,整数收益]，开始小于结束，区间左闭右开。任选互不重叠的任务，可不选，先最大化总收益再最小化任务数。返回 [总收益,任务数]。",
        schedule,
        [[[0, 2, 3], [2, 4, 3], [0, 4, 6]], [[3, 5, -1]], []],
        (
            [[s, s + rng.randint(1, 5), rng.randint(-3, 9)] for s in rng.choices(range(10), k=9)]
            for _ in range(32)
        ),
    )

    def travel(p):
        n, edges, k = p
        a = {0: 0}
        for _ in range(k):
            b = a.copy()
            for u, v, c in edges:
                if u in a:
                    b[v] = min(b.get(v, 10**9), a[u] + c)
            a = b
        return a.get(n - 1)

    algo(
        "flights",
        "限步最短路",
        "[节点数 n,有向边数组,最多边数 k]，节点编号 0 至 n-1。边为 [起点,终点,整数费用]，允许负边、自环、重边和重复经过节点。求从 0 到 n-1 至多走 k 条边的最低费用，不可达返回 null。n、k 均不超过 10，允许零步。",
        travel,
        [[3, [[0, 1, 1], [1, 2, 1], [0, 2, 6]], 1], [1, [], 0], [2, [], 3]],
        [[2, [[0, 0, -3], [0, 1, 1]], 3], [2, [[0, 1, 2], [0, 1, 1]], 0]]
        + [
            [
                n,
                [[rng.randrange(n), rng.randrange(n), rng.randint(-3, 7)] for _ in range(n * 3)],
                rng.randrange(8),
            ]
            for n in list(range(1, 9)) * 4
        ],
    )

    def ring(a):
        n = len(a)
        if not n:
            return 0
        return max(sum((a + a)[i : i + j]) for i in range(n) for j in range(1, n + 1))

    algo(
        "circle",
        "环形最大和",
        "环形整数数组中，求不重复经过同一下标的非空连续片段最大和。空数组返回 0。",
        ring,
        [[5, -3, 5], [-3, -7], []],
        [[0], [-1], [1, 2, 3]] + [[rng.randrange(-8, 9) for _ in range(n)] for n in range(2, 32)],
    )

    def subseq(s):
        return {"".join(t) for n in range(len(s) + 1) for t in it.combinations(s, n)}

    def lcs(p):
        both = subseq(p[0]) & subseq(p[1])
        return min(both, key=lambda s: (-len(s), s))

    def word(n, abc="abca"):
        return "".join(rng.choices(abc, k=n))

    algo(
        "lcs",
        "字典序最小公共子序列",
        "输入由两个小写英文字母字符串组成的数组，长度均不超过 10。输出最长公共子序列，有多个则取字典序最小者。字符可不连续。",
        lcs,
        [["bac", "abc"], ["", "a"], ["ab", "ba"]],
        [["bdcaba", "abcbdab"], ["aaaa", "aa"]] + [[word(8), word(9)] for _ in range(32)],
    )

    def regex(p):
        return bool(re.fullmatch(p[1], p[0]))

    algo(
        "match",
        "模式串整串匹配",
        "输入 [小写英文字符串,模式串]，模式由小写字母或 . 组成，每个字符后可选一个 * 表示该字符重复任意次（可零次），. 匹配任意单字符。模式合法。返回能否整串匹配的布尔值，请自行实现匹配过程。",
        regex,
        [["aab", "c*a*b"], ["", ".*"], ["ab", "a"]],
        [["", ""], ["ab", ".*c"], ["aaa", "a*a"], ["abc", "a*b*c*"]]
        + [
            [
                word(i % 7, "ab"),
                "".join(rng.choice(["a*", "b*", ".*", "a", "b", "."]) for _ in range(5)),
            ]
            for i in range(45)
        ],
    )

    def split(p):
        a, k = p
        best = 10**9
        for cuts in it.combinations(range(1, len(a)), k - 1):
            ends = (0, *cuts, len(a))
            best = min(best, max(sum(a[i:j]) for i, j in it.pairwise(ends)))
        return best

    algo(
        "partition",
        "负数分段",
        "[整数数组,k]。按原顺序切成恰好 k 个非空连续段，最小化各段和中的最大值并返回该值。允许负数，1≤k≤数组长度≤12。",
        split,
        [[[7, 2, 5, 10, 8], 2], [[-2, -3], 1], [[5, -9, 5], 2]],
        [[[-5, -5, -2], 2], [[0], 1]]
        + [
            [[rng.randint(-10, 9) for _ in range(n)], rng.randint(1, n)]
            for n in list(range(2, 13)) * 3
        ],
    )

    def min_window(p):
        s, t = p
        if not t:
            return ""
        need = Counter(t)
        return min((u for u in slices(s) if Counter(u) >= need), key=len, default="")

    algo(
        "cover",
        "最短覆盖串",
        "输入 [s,t]，按 Unicode 码点，返回 s 中覆盖 t 全部字符及其重数的最短连续子串。等长取起点最早者，t 为空或无解返回空串。长度不超过 25。",
        min_window,
        [["ADOBECODEBANC", "ABC"], ["a", "aa"], ["abc", ""]],
        [["abxba", "ab"], ["🙂x🙂", "🙂🙂"], ["😃🙂", "🙂"], ["ba🙂ac", "ca"]]
        + [[word(16, "ab🙂😃"), word(4, "ab🙂😃")] for _ in range(30)],
    )

    def perm(a):
        p = sorted(set(it.permutations(a)))
        return list(p[(p.index(tuple(a)) + 1) % len(p)])

    algo(
        "perm",
        "下一个排列",
        "输入可重复的整数数组（长度≤8），返回按数值字典序紧随其后的不同排列。没有更大排列则回绕到最小排列，空数组返回空数组。",
        perm,
        [[1, 3, 2], [2, 2, 1], []],
        [[1], [3, 3], [10, 2, 1], [2, 2, 3, 2]]
        + [rng.choices([-3, 1, 2, 10], k=7) for _ in range(18)],
    )

    def topo(a):
        return next(
            (
                list(p)
                for p in it.permutations(range(len(a)))
                if all(p.index(i) < p.index(j) for i, row in enumerate(a) for j in row)
            ),
            None,
        )

    algo(
        "topo",
        "拓扑序择优",
        "有向图的邻接表数组，第 i 项存放 i 的出邻居编号。编号从 0 开始，允许平行边和自环。返回数值字典序最小拓扑序，无解返回 null。最多 7 个节点。",
        topo,
        [[[2], [2], []], [[1], [0]], []],
        [[[1, 1], [], []], [[0]], [[], [], [0, 1]]]
        + [[rng.choices(range(6), k=rng.randrange(3)) for _ in range(6)] for _ in range(25)],
    )

    def edge(key, title, spec, oracle, examples, extra):
        add(key, "边界", title, spec, oracle, examples, extra)

    def version(p):
        numbers = []
        for v in p:
            if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", v):
                return None
            parts = list(map(int, v.split(".")))
            while parts and not parts[-1]:
                parts.pop()
            numbers.append(parts)
        a, b = numbers
        return int(a > b) - int(a < b)

    edge(
        "version",
        "超长版本号",
        "比较 [A,B] 两个版本字符串。每个版本含一段或多段用英文点分隔的非空 ASCII 数字段，允许前导零，每段最多 60 位。逐段按整数比较，缺段视为 0，A 小、等、大分别返回 -1、0、1，任一非法返回 null。",
        version,
        [["1.02", "1.2.0"], ["2.10", "2.9"], ["", "0"]],
        [[x, "1"] for x in [".", "1.", "1. 0", "1\n", "1..0", "1e0", "01.0000.0", "１", "0.1"]]
        + [["1." + "9" * 50, "1." + "9" * 49 + "8"], ["0.000", "00"], [".1", "0.1"]],
    )

    import datetime as dt

    def shift(p):
        s, n = p
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", s):
            return None
        try:
            return (dt.date.fromisoformat(s) + dt.timedelta(days=n)).isoformat()
        except (ValueError, OverflowError):
            return None

    edge(
        "calendar",
        "公历日期偏移",
        "[日期字符串,整数天数]，使用公历向前或向后平移，正数往未来，年份范围 0001 至 9999。日期必须严格为 ASCII YYYY-MM-DD 且有效。无效或结果越界返回 null，否则返回同格式字符串。",
        shift,
        [["2024-03-01", -1], ["2023-02-29", 0], ["1999-12-31", 1]],
        [
            ["0001-01-01", -1],
            ["0000-01-01", 1],
            ["9999-12-31", 1],
            ["0099-12-31", 1],
            ["0100-02-28", 1],
            ["0004-02-28", 1],
            ["2020-4-01", 0],
            ["2020-01-01\n", 0],
            ["2100-03-01", -1],
            ["2000-01-01", -366],
            ["2024-04-31", 0],
        ],
    )

    def cutoff(p):
        b = p[0].encode()[: p[1]]
        return b.decode(errors="ignore")

    edge(
        "cutoff",
        "字节预算截断",
        "[字符串,非负整数字节预算]。返回 UTF-8 编码后不超过预算的最长前缀。不得截断码点，允许截断字素簇。输入没有孤立代理项。",
        cutoff,
        [["A🙂B", 4], ["中文", 3], ["hello", 0]],
        [[s, i] for s in ["e\u0301猫", "😅a😀", "\0x\u07ff\u0800", "👩‍💻!"] for i in range(13)],
    )

    from decimal import ROUND_HALF_EVEN, Decimal, localcontext

    def rounded(s):
        with localcontext() as ctx:
            ctx.prec = 80
            val = Decimal(s).quantize(Decimal(".01"), rounding=ROUND_HALF_EVEN)
            return format(val if val else Decimal("0.00"), "f")

    edge(
        "round",
        "银行家舍入",
        "输入合法十进制字符串，可有负号及前导零，整数部分 1 至 40 位，小数部分可省略或含 1 至 10 位。精确舍入到两位小数，正好居中时取末位为偶数者。返回固定两位十进制字符串，零统一为 0.00，不保留多余前导零。",
        rounded,
        ["1.225", "1.235", "-0.004"],
        [
            "0.005",
            "-0.005",
            "-1.235",
            "-1.225",
            "2.675",
            "000.009",
            "1.0050000001",
            "-99.995",
            "9" * 40 + ".995",
            "00123",
            "1.2",
            "1.0250",
            "-0",
        ],
    )

    def natural(a):
        def parts(s):
            return [
                (0, int(w)) if w.isdigit() else (1, w.lower())
                for w in re.findall("[0-9]+|[a-zA-Z]+", s)
            ]

        return sorted(a, key=parts)

    edge(
        "natural",
        "稳定自然排序",
        "输入仅由 ASCII 英文字母和数字组成的字符串数组（可有空串），按连续数字段和连续字母段分词，逐段比较。数字段小于字母段。数字按精确整数值比较，忽略前导零，最长 40 位。字母忽略大小写按 ASCII 字典序。前面各段相同则段数少者在前，完全等价保持输入相对顺序。返回原字符串组成的新数组。",
        natural,
        [["a10", "A02", "a2"], ["b", "1", ""], []],
        [
            ["A", "a", "A0", "a00"],
            ["1a", "1", "01", "01A"],
            ["b9", "ab2", "a9"],
            ["a" + "9" * 35, "a" + "9" * 34 + "8"],
        ]
        + [[word(rng.randint(0, 10), "abAB00129") for _ in range(16)] for _ in range(14)],
    )

    def multi(key, title, spec, oracle, examples, extra):
        add(key, "组合", title, spec, oracle, examples, extra)

    import csv

    def csv_total(lines):
        c = Counter()
        for line in lines:
            name, num = next(csv.reader([line], strict=True))
            c[name] += int(num)
        return [[k, c[k]] for k in sorted(c, key=lambda k: (-c[k], k))]

    multi(
        "csv",
        "CSV 解析与排名",
        "输入合法 CSV 行的数组，每行恰有两列，第一列是 ASCII 名称，第二列是带可选负号的整数（绝对值≤1000）。字段可用双引号包裹，字段内双引号以两个双引号转义，允许引号内逗号。无换行，保留名称空格。解析后按名称汇总，按总量降序再按名称 ASCII 升序返回 [名称,总量] 数组。",
        csv_total,
        [['"a,b",2', "z,1", '"a,b",-1'], ['"a""b","5"'], []],
        [
            [",0", '"",1'],
            ['" x ",1', "x,1"],
            ['",",3', '"""",3'],
            ["__proto__,1", "2,1", "11,1"],
            ['"a,b","-1"', "a,2"],
            ["Z,2", "a,2", "A,2"],
            ["x,-3", "x,3", "y,0"],
        ],
    )

    def expand(s):
        while "[" in s:
            s = re.sub(r"([0-9]+)\[([a-z]*)\]", lambda m: m[2] * int(m[1]), s)
        return "".join(c for c, _ in it.groupby(s))

    multi(
        "expand",
        "嵌套展开与压缩",
        "字符串由小写英文字母及重复结构 n[片段] 拼接而成，可嵌套，合法，n 为 0 至 15 的十进制整数，片段可空。先展开全部重复结构，再将每一段连续相同字符压缩为一个，返回字符串。中间展开长度最多 10000。",
        expand,
        ["2[aba]", "a0[z]a", "2[a2[bc]]"],
        [
            "",
            "2[]",
            "10[a]",
            "15[ab]",
            "2[3[a]b]b",
            "0[12[ab]]c",
            "2[ab]3[ba]",
            "xy2[yx2[z]]z",
            "3[2[aba]b]",
        ],
    )

    def sessions(p):
        events, gap = p
        users = {}
        for uid, t in events:
            users.setdefault(uid, set()).add(t)
        out = []
        for uid in sorted(users):
            groups = []
            for t in sorted(users[uid]):
                if not groups or t - groups[-1][-1] > gap:
                    groups.append([])
                groups[-1].append(t)
            out.append([uid, len(groups), sum(g[-1] - g[0] for g in groups)])
        return out

    multi(
        "sessions",
        "事件去重与会话",
        "[事件数组,非负阈值]，事件为 [ASCII 用户名,整数时间戳]。按用户去重相同时间戳并升序排列。相邻差严格大于阈值才开启新会话。会话时长为末次减首次。返回 [用户,会话数,总时长] 的数组，按用户名 ASCII 升序。",
        sessions,
        [[[["a", 4], ["a", 1], ["a", 1]], 3], [[], 2], [[["b", 0], ["a", 1], ["b", 3]], 2]],
        [
            [
                [
                    [rng.choice(["10", "2", "x", "A", "__proto__"]), rng.randint(-8, 10)]
                    for _ in range(25)
                ],
                i,
            ]
            for i in range(12)
        ],
    )

    def ledger(p):
        start, ops = p
        seen = set()
        rejected = []
        for i, (oid, d) in enumerate(ops):
            if oid in seen:
                continue
            seen.add(oid)
            if start + d < 0:
                rejected.append(i)
            else:
                start += d
        return [start, rejected]

    multi(
        "ledger",
        "订单幂等与回滚",
        "[非负整数初始余额,操作数组]。操作 [字符串订单号,整数变动额] 按顺序处理，同一订单号只处理首次，即使首次被拒也不能重试。若执行会使余额为负，则拒绝该操作并保持余额。输出 [最终余额,被拒绝的操作的原始零基下标数组]。重复项忽略且不算拒绝。",
        ledger,
        [[1, [["a", -2], ["a", 10]]], [0, []], [4, [["b", -4], ["a", -1]]]],
        [
            [
                i,
                [
                    [
                        rng.choice(["a", "b", "1", "01", "", "__proto__", "toString"]),
                        rng.randint(-12, 7),
                    ]
                    for _ in range(24)
                ],
            ]
            for i in range(12)
        ],
    )

    def rank(p):
        a, k = p
        c = Counter(re.findall("[a-z]+", " ".join(a).lower()))
        return [[x, c[x]] for x in sorted(c, key=lambda x: (-c[x], x))[:k]]

    multi(
        "ranking",
        "词频分析流水线",
        "[ASCII 字符串数组,k]。分别提取每个字符串中连续的英文字母段作为单词，转小写后合并计数。频数降序，同频按小写字典序，返回前 k 个 [词,频数]。k 是非负整数。",
        rank,
        [[["B2a", "a-b"], 1], [["12"], 4], [["abc"], 0]],
        [[["constructor", "toString", "a__a"], 4], [["Y", "X"], 2], [["foo", "bar", "FOO!"], 3]]
        + [[[word(20, "aABc12_ ") for _ in range(6)], i] for i in range(10)],
    )

    return bank
