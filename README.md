# CodePilot · 多智能体代码生成与执行反馈实验

| 姓名 | 学号 | 分工|
|---|---|---|
| 冯思博 | 241250108 | 模型接口与角色调度，代码执行与测试集 |
| 杨旭 | 241250115 | 网页与交互，对照实验、统计与复现 |

## 研究问题

生成的函数可能通过示例却在边界输入上失败。我们比较同一模型在四种条件下的任务通过率、总耗时、调用数和 token 开销，观察运行反馈和额外规划是否值得增加的成本。

## 本地演示

已在 Windows、Python 3.12 上验证。首次使用可在 PowerShell 中运行以下命令。离线演示和查看两轮实测结果均无需 API Key。

~~~powershell
git clone https://github.com/250-BadBrain/CodePilot.git
Set-Location -LiteralPath 'CodePilot'
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
~~~

打开 http://127.0.0.1:8765/ 。按 Ctrl+C 退出，端口占用时可追加 `--port 8766`。首先选择“连续字符压缩”，分别运行“直接生成”和“多智能体协作”。预设初稿把 aabba 变成 ab，反馈指出预期为 aba。修复版改用相邻比较，实测通过数从 3/6 变为 6/6。

## 队友接手

- 先看 [基础实验](results/results.md) 和 [进阶实验](results/advanced/results.md)。仓库包含逐题指标、汇总和两个案例，原始调用日志保留在实验机器的 `reports/` 中。重新调用模型可能计费。
- 网页界面在 `index.html`，本地服务在 `app.py`，策略调度和模型接口分别在 `engine.py` 与 `provider.py`。进阶题和评分逻辑见 `advanced_tasks.py`、`advanced.py` 和 `advanced_report.py`。
- 建议每人用自己的 GitHub 账号在独立分支开发，运行下方单元测试后提交 Pull Request。没有写入权限的组员也可先 Fork 仓库。
- 提交课程作业前，按实际贡献补齐开头的组员信息和分工，并核对参考资料与模型服务条款。

## 方法

| 模式 | 流程 | 每题模型调用数（真实模式） |
|---|---|---|
| direct | Coder 生成一次 | 1 |
| reflect | Coder 生成，Reviewer 在无运行反馈时改写 | 2 |
| feedback | Coder 根据公开测试反馈修复，最多两轮 | 1–3 |
| team | Planner 规划，Coder 实现，Debugger 根据公开测试反馈修复，最多两轮 | 2–4 |

角色通过独立对话和提示词实现，使用同一模型。Tester 和 Judge 为确定性程序。所有策略共享题目和公开示例，保留测试仅在最终评分时执行。任务通过要求两类测试全部通过。不同策略的调用预算不同，不能将差异完全归因于角色分工。

- `engine.py` 负责调度、模型接口和 QuickJS 执行。每例新建上下文，内存上限 16 MiB，执行时间限制 0.15 秒。仅支持同步 JavaScript 函数、JSON 参数及返回值，禁止修改输入，无 Node API。进程内限额无法提供容器级隔离，仅供本地课程实验。
- `tasks.py` 与 exercises.py 共同组织 45 道自编题和 5 道 GCAH 改编题，提供独立评分数据。
- `app.py` 提供本地 HTTP 服务与批量评测。`index.html` 逐步展示角色输出、初稿、终稿和各测试结果。

## 测试与批量复现

~~~powershell
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe -X utf8 app.py --bench --repeat 2
~~~

默认使用仓库内的 50 道题，无需安装 GCAH。若需对照原项目的本地开发版本，可追加 `--gcah '你的GCAH目录'`，从 apps/cli/src/evaluation-cases.ts 读取同一组 5 道题，替换随附版本。该文件未包含在核对时的 GCAH 公开主分支中。

离线回归实测共 50 题 × 4 策略 × 2 轮，直接生成 0/100，自我反思、执行反馈和多智能体协作各 100/100，接口错误为零。离线模式刻意提供错误初稿和正确修复稿，只用于验证执行链路。

在网页的“对照实验”里切换华为云实测和离线回归。点击“导入 .summary.json”可在本地浏览器查看新报告。切换回“单题调试”可查看每一步的累计耗时、模型返回的 token 用量和测试反馈。题库指纹覆盖题目、脚本和断言，跨批次对比前需核对指纹、模型版本和运行环境。

## 华为云实测结果

使用 deepseek-v4.1-flash-1017 对 50 道题各运行四种策略，共 200 条任务记录、301 次模型调用、348,786 Token。各组最终均通过 50 题。单题平均耗时从直接生成的 6.25 秒增加到多智能体的 16.02 秒，后者的平均 Token 用量约为前者的 2.78 倍。当前测试集的正确率已经达到上限，无法据此判断哪种策略在更难的任务上更强。

[完整实验报告](results/results.md) · [逐题指标](results/tasks.csv) · [实测汇总](results/huawei.summary.json)

![四种策略的平均单题开销](results/cost.svg)

唯一一次执行反馈修复出现在多智能体组的“岛屿数量”。Planner 给出 Python 示例，Coder 也输出了 Python，QuickJS 在解析阶段报错。Debugger 改写为 JavaScript，公开测试 2/2、保留测试 3/3。启动服务后访问 http://127.0.0.1:8765/#repair 查看本次记录，不消耗模型额度。后续实验可在规划阶段同样明确目标语言，单独验证其影响。

### 使用页面连接复现

在网页中连接模型后，在项目目录另开 PowerShell，运行以下命令。第一次可追加 --limit 1 仅测试首题。完整单轮通常需要 300 至 500 次模型调用，可能产生费用。每个新实验使用新的文件名，同一个文件名会跳过已完成的题目和策略。此方式在首个接口错误时停止，排查后重新执行即可继续。使用默认网页服务的非流式文本配置。

~~~powershell
.\.venv\Scripts\python.exe -X utf8 session_bench.py --output reports/new-run.jsonl
.\.venv\Scripts\python.exe -X utf8 analyze_live.py reports/new-run.jsonl reports/new-analysis
~~~

## 进阶实验

第二轮使用独立题库，包含 10 道修复题、10 道算法题、5 道边界题和 5 道组合题。每道题有 3 个公开用例，全套另有 706 个保留用例。修复组使用相同的错误函数作为四组输入，其中首次定位、金额、查询串、字节数、分页、库存和图判环改编自 GCAH 的任务。各组的初稿指首次模型输出。评测只检查行为，不能据此判定是否采用指定算法或拆分了辅助函数。

[进阶实验报告](results/advanced/results.md) · [逐题指标](results/advanced/tasks.csv) · [网页查看](http://127.0.0.1:8765/#advanced)

### 进阶实验结果

同一模型在 30 道进阶题上运行四种策略，最终 119/120 份代码通过全部用例。独立复跑终稿得到 3,169/3,184 个用例通过。15 个失败用例全部集中在同一份代码中。

| 策略 | 通过题数 | 平均耗时 | 平均 Token |
|---|---:|---:|---:|
| 直接生成 | 30/30 | 20.60 秒 | 3,298.2 |
| 自我反思 | 29/30 | 47.09 秒 | 7,775.8 |
| 执行反馈 | 30/30 | 19.49 秒 | 2,899.5 |
| 多智能体协作 | 30/30 | 38.78 秒 | 6,532.5 |

120 份初稿均通过现有测试。自我反思组在「稳定自然排序」中将数字和字母的优先级改反，最小反例见[报告中的初稿与终稿](results/advanced/results.md#稳定自然排序为何在审查后失败)。执行反馈组和多智能体组均未触发后续修复，因此这轮数据无法估计修复成功率。直接生成与执行反馈的首轮使用相同生成流程，分别调用模型。两组间的开销差异不能归因于执行反馈。

本轮通过华为云调用 deepseek-v4.1-flash-1017，温度 0，非流式文本模式。中断后从第 70 条任务续跑，将单次请求超时从 60 秒延长至 150 秒。曾出现 6 次超时，首轮仍缺失的两份结果为「窗口过期」多智能体组和「字典序最小公共子序列」自我反思组，均在单独补测后取得。完整结果共记录 180 次调用、615,178 Token，未计入中断、连接探测及超时尝试，不能直接用于推算账单。

### 复现实验

先单独执行 `advanced.py` 可离线验证题库。连接华为云后，以下命令会调用模型并可能计费。一个新日志对应 120 个任务，每个任务可能包含 1 至 4 次调用，超时默认再试一次。沿用相同的日志路径可跳过已经写入的记录。不要同时启动两个批次。

~~~powershell
.\.venv\Scripts\python.exe -X utf8 advanced.py --output reports/advanced.jsonl
.\.venv\Scripts\python.exe -X utf8 advanced_report.py reports/advanced.jsonl results/advanced --partial --dashboard
~~~

首轮任务全部写入后，可选择仅补测超时任务一次。补测保留原始日志，生成独立副本。已返回代码却未通过测试的任务不会重试。

~~~powershell
.\.venv\Scripts\python.exe -X utf8 advanced.py --output reports/advanced.jsonl --retry-timeouts
.\.venv\Scripts\python.exe -X utf8 advanced_report.py reports/advanced.recovered.jsonl results/advanced --dashboard
~~~

报告脚本只在本地复跑测试。第一张表把接口失败单列并计入未通过，第二种统计只比较四组都返回了代码的题。阶段报告排除尚未集齐四组记录的题。耗时与 Token 统计不包含中断和超时尝试，不能直接用于推算账单。网页服务单次请求超时时间默认为 60 秒，启动前可设置 `$env:CODEPILOT_TIMEOUT = '150'` 以容纳较长响应。

## 真实模型实验

### 在网页连接华为云

按本地演示步骤启动，在“单题调试”中展开“连接华为云 MaaS”。粘贴控制台提供的 HTTPS 基础 URL 或完整的 /chat/completions 地址，核对预填模型名 `deepseek-v4.1-flash-1017`，输入 API Key。程序使用 Bearer 鉴权。点击“连接并测试 1 次”仅发送一条简短请求，可能计费。连接成功后页面切换到“直接生成”，需要手动运行实验。

当前服务进程的所有本地页面共享连接。关闭网页不会断开。用完点击“断开并清除密钥”或停止服务。网页输入的凭据不会写入配置文件，也不会传递给另行启动的批量评测进程。接口格式参考[华为云 MaaS 标准 API V2](https://support.huaweicloud.com/intl/zh-cn/model-call-maas/model-call-019.html)，实际地址与模型权限以所在区域控制台为准。

### 命令行与批量实验

使用支持 Chat Completions 的服务。启动前在 PowerShell 7 设置环境变量，替换示例地址和模型名。程序仅在路径缺少 /chat/completions 时追加该后缀。调用可能计费，并向所选服务发送题目、公开示例及相应代码和反馈。

~~~powershell
$env:CODEPILOT_BASE_URL = 'https://example.invalid/v1'
$env:CODEPILOT_MODEL = '替换为模型名'
$env:CODEPILOT_API_KEY = Read-Host 'API Key' -MaskInput
.\.venv\Scripts\python.exe app.py --live --port 8766
~~~

访问 http://127.0.0.1:8766/ 可选自定义任务，末条测试留作评分。若服务支持 SSE 和工具调用，可分别追加 `--stream` 和 `--tools`。前者要求流返回 [DONE]，并请求末帧用量。后者让产出代码的角色通过 run_validation 提交函数，本地仅执行固定测试，禁止模型选择命令或文件。规划角色依旧使用文本输出。服务不支持这些参数时使用默认文本模式。

建议先跑单题对照，确认返回格式和用量后再扩大范围。

~~~powershell
.\.venv\Scripts\python.exe -X utf8 app.py --live --bench --limit 1 --stream --tools
~~~

每题遍历四种策略，正常完成需要 6 至 10 次请求。去掉 `--limit 1` 会跑完 50 题，每轮 300 至 500 次请求。可用 `--repeat 2` 重复两轮。密钥仅从环境变量读取，结束后可用 `Remove-Item Env:CODEPILOT_API_KEY` 清除当前会话变量。

每次批量执行都会在 reports 目录生成 JSONL 明细，包含题号、轮次、代码、调用轨迹、测试、耗时和用量。完整运行后生成同名 .summary.json。每组任务通过率以所有尝试为分母，调用错误单列并计入未通过。若某组有接口错误，该组均值留空。用量缺失时不推算 token。修复轮数仅统计获得执行反馈后的修改。连续三次接口失败会中止，已写入的明细保留。

提交前请按实际情况补齐组员信息、分工与模型服务使用条款。

## 参考与依赖

- [quickjs-ng Python 绑定](https://github.com/genotrance/quickjs-ng)，0.18.0.2，MIT。
- [GCAH](https://github.com/250-BadBrain/GCAH) 是 250-BadBrain 的前期个人项目，未配置开源许可证。gcah_cases.json 改编自其本地开发版的 5 道题，沿用了题意、错误初稿和修复示例。provider.py 将本地 packages/llm/src/chat-stream.ts 的 SSE 分帧、工具参数拼接和用量处理逻辑移植为 Python，benchmark.py 借鉴原评测的题库指纹和重复运行设计。CodePilot 独立编写了测试输入、期望输出、角色调度、对照实验和网页。
