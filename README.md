# PackRoute Bench

PackRoute Bench 把包装车间的排产工作表编译成可以复位、回放、独立判分的 Agent 任务。模型只能通过几个受限工具查看和修改排产表，每一步都会落盘；判定器不看模型说了什么，而是回到原始工作表，逐道工序重新核算。所有记录都能在普通 CPU 上冷回放。

示例领域是包装排产，真实数据来自 Tarigan 2025 公开的软包装排产数据集。项目是为魔搭 AI 公开赛 2027 课题 8.1 准备的，当前版本 1.1.0。

## 为什么做

一张排产表交上去，表面上每张订单都有开工和完工时间，交期也可能对得上，但里面可能漏了一道工序，或者把某道工序排到了做不了这道工艺的机台上。只看最后交没交、延期几单，这类错误看不出来，要逐道工序对照原表的工艺路线、工时和机台能力才能查出来。

评测 Agent 也有同样的问题。只看模型最后有没有提交，分不清它是查清楚之后改对了，还是碰巧交了一份没改的表。所以这里的判定分两层：业务层从原表复算每道工序，检查覆盖、工时、工艺、机台能力和时间冲突；过程层检查模型有没有先检查、是否调查了对应工序再动手、有没有改动无关的行、改完是否复核再提交。

## 它做什么

- 输入：六张同格式的工作表（机台、工艺、路线、幅宽、产品类型、订单），可以再加一份被退回的交接表（CSV）。
- 1.0：从空表开始排产，并响应停机和急单。
- 1.1：拿到一份被退回的排产表，调查、局部修改、复核、提交。退单事件有干净、工时错误、工艺错误、漏两行、混合五类，由工具按随机种子注入。模型只能用 check、inspect、edit、submit 四个工具。
- 不用模型也能用：`packroute field diagnose` 直接对照工作簿检查一份退回的 CSV，逐行给出源单元格坐标、违反的规则和修改建议。
- 外部 Agent 可以通过标准输入输出的 JSONL 协议接到同一个任务上，结果单独标记，不混进模型实跑的统计。
- 导出轨迹和训练候选时做来源隔离：只有开发来源、完整交付、没有无效动作的模型轨迹才进入筛选，再从中挑出与具体工单直接相关的回合，并检查它们与留出数据没有重合。

## 安装

需要 Python 3.11 或更高版本。测试环境是 macOS arm64 上的 Python 3.12。CPU 部分只依赖 openpyxl、et-xmlfile、defusedxml 三个包，版本锁在 `requirements.lock`。

```bash
python3 -m venv .venv
```

```bash
. .venv/bin/activate
```

```bash
pip install -e .
```

国内网络可以指定镜像，例如阿里云，也可以换成其他国内镜像：

```bash
pip install -i https://mirrors.aliyun.com/pypi/simple/ -e .
```

装好后检查一下环境：

```bash
packroute doctor
```

下面的命令都在仓库根目录执行。输出目录必须是新的或空的，重跑同一条命令前先删掉 `work/` 下对应的目录。返回码 0 表示记录一致；业务上是否通过看输出 JSON 里的 complete、feasible、reasons 等字段，核验一条真实的失败记录同样返回 0。

## 在 CPU 上复算 1.0 结果

1.0 的正式矩阵是 6 个工作区 × 3 个场景（原始、停机、急单）× 2 种反馈 × 3 个种子，共 108 次本地模型实跑，原始请求、模型回复、工具回执都在 `evidence/` 里。

```bash
packroute verify evidence --quick
```

```bash
packroute verify evidence
```

```bash
packroute demo evidence work/demo
```

`--quick` 只重放 12 个快检槽位；不加则从原始事件重放全部 108 次和附加实验，并重新计算汇总，输出里 verified 应为 108。在一台 M1 Pro 上全量只要几秒。`demo` 在 `work/demo/report.html` 重新生成离线报告。也可以直接用浏览器打开 `evidence/derived/report.html`，不需要联网。

## 1.1 的退单工具

诊断一份退单，不需要模型：

```bash
packroute field diagnose examples/lake examples/returned.csv work/check-before
```

```bash
packroute field diagnose examples/lake examples/corrected.csv work/check-after
```

退回件 43 行，报 3 处问题：191 号单第 4 步工时短 1 tick，404 号单第 1 步工艺写成 P9（应为 P1），103 号单第 4 步 P5 漏了。修订件 44 行，通过。`report.html` 是给人看的，`diagnosis.json` 保存逐项判定。两份 CSV 都是从虚构的 Lake 工作簿人工改出来的。

把一份工作簿变成退单任务，并用一个明确标注的可解脚本走一遍：

```bash
packroute field demo examples/lake work/demo-field --plan examples/corrected.csv
```

重放仓库里公开的 1.1 记录（P2b 中间工序补行示例、机台争用示例、Tarigan 上的一条 C 视图小试）：

```bash
packroute field replay field-data/p2b/case field-data/p2b/run --anchor 78ef70686c2d0cdff8cc6bef1114e1d85e62afcc75a6e5dc15e4cffd614d494a
```

```bash
packroute field verify-contention field-data/contention --anchor 4cb97e77d1854e3325faa1191fc89dded71a44f4e627b7f391ffc9c98b36b076
```

```bash
packroute field contrast replay field-data/contrast-pilot/cases/tarigan-mixed field-data/contrast-pilot/runs/tarigan-mixed-C-103
```

争用示例可以直接打开 `field-data/contention/index.html` 试：两个订单的中间工序都丢了，先补哪一道、用哪台机器，会决定另一道还能不能接上。

接一个外部 Agent。示例客户端只读每轮发来的公开消息，`--bad-first` 故意把第一步写成非法 JSON，看工具怎么记录和拒绝：

```bash
packroute field intake examples/lake work/local
```

```bash
packroute field create work/local/task work/issue --plan examples/corrected.csv --case mixed
```

```bash
python scripts/local_agent.py work/issue work/client --bad-first > work/client.json
```

```bash
SEAL=$(python -c 'import json; print(json.load(open("work/client.json"))["anchor"])')
```

```bash
packroute field verify-interact work/issue work/client --anchor "$SEAL"
```

```bash
packroute field review work/issue work/client/run work/client.html
```

替换 `scripts/local_agent.py` 里的 `choose(messages)` 就能接自己的规则或模型。外部程序和本地文件之间没有操作系统级隔离，只运行可信的客户端。协议细节见 [docs/external.md](docs/external.md)。

## 用本地 MLX 模型实跑

需要 Apple Silicon 的 Mac（macOS 14 或更高）。被评测的模型是 Qwen3-4B-Instruct-2507 的 MLX 4bit 量化版，权重约 2.3 GB，不随仓库提供，从魔搭下载：

- 模型：`mlx-community/Qwen3-4B-Instruct-2507-4bit`
- 魔搭版本：master 分支，提交 `ec7ca96008a45bebdd03ad3d09d86f6e61a3e4af`
- 实验时用的上游修订是 `50d427756c6b1b2fe0c0a10f67fbda1fc8e82c1b`，魔搭上 11 个模型文件的 SHA-256 与它逐个相同

`packroute` 加载模型前会逐个核对 [model-files.json](src/packroute_bench/model-files.json) 里的摘要，对不上就拒绝运行，不会自动下载任何东西。

```bash
pip install -r requirements-mlx.lock
```

```bash
pip install modelscope
```

```bash
modelscope download --model mlx-community/Qwen3-4B-Instruct-2507-4bit --revision ec7ca96008a45bebdd03ad3d09d86f6e61a3e4af --local-dir models/Qwen3-4B-Instruct-2507-4bit
```

两条 `pip install` 同样可以加 `-i` 指定国内镜像。然后在 Lake 工作簿上建一个混合退单任务，让模型跑一次，再冷回放核对：

```bash
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
```

```bash
packroute field intake examples/lake work/lake
```

```bash
packroute field create work/lake/task work/case --plan examples/corrected.csv --case mixed --seed 17
```

```bash
packroute field run work/case work/model --arm B --seed 17 --model models/Qwen3-4B-Instruct-2507-4bit > work/model-receipt.json
```

```bash
SEAL=$(python -c 'import json; print(json.load(open("work/model-receipt.json"))["seal"])')
```

```bash
packroute field replay work/case work/model --anchor "$SEAL"
```

```bash
packroute field review work/case work/model work/model.html
```

最多 16 步，每步最多生成 160 token，在一台 M1 Pro 上一次约 45 秒。每次复跑都会得到新的运行号，模型回答也可能不同，不会改写仓库里已有的记录。批量实验（预登记协议、脚本对照、串行执行、导出）见 [docs/field.md](docs/field.md) 第 4 节。

## 结果摘要

下面是本项目自己跑的内部测试，不是比赛或任何第三方的官方成绩。只用了一个模型（本地 Qwen3-4B-Instruct-2507-4bit），结论只适用于这个模型和这套工具协议。三组实验的分母、材料和对照臂都不同，不能相加。

- 1.0 正式矩阵，108 次：全部提交且业务可行。54 对实跑里，B 组多给了诊断字段，有 50 对排出的表逐行相同；按延期单数、总拖期、完工时间依次比较，B 赢 1、平 50、输 3，没有看到额外反馈带来提升。另做的局部返修单次实跑 0/2：模型连续 15 次查看同一行，没有修改也没有提交，这是 1.1 退单任务的起点。
- 1.1 首轮，60 次模型实跑和 45 份脚本对照（运行记录暂不公开）：Tarigan 作开发材料，松浦、岚桥两份合成工作簿作留出，五类退单 × A/B 两种字段呈现 × 两个推理种子。预定主终点是留出的含故障任务完整交付 16/32，A、B 各 8/16。单处工时或工艺错误全部完成；含漏行的任务 0/24，其中留出 0/16。24 次含漏行任务里，模型第一次看到漏行后的下一步，24 次都是在一行并不存在的记录上改标签，而不是插入新行。脚本对照：检查后直接提交 3/15，照搬同一工作簿里工时问题的修法 6/15，按合法计划逐步修复 15/15。
- 1.1 独立 B/C 观察，40 次（运行记录暂不公开）：白沙、栖禾两份新的留出工作簿。C 只是在 inspect 之后把已经给出的字段用一句英文复述一遍，不含建议。预登记主终点是含漏行任务完整交付 B 0/8、C 4/8，n=8，两个种子的动作序列 20 对里 19 对相同，实际独立观察大约 4 对。C 视图纠正了缺行的编辑模式；是否能完整交付取决于机台编号是否为 M+数字风格，改名实验 8/8 对整体翻转：把白沙的机台改成 M 编号后 4/4，把栖禾改成非 M 编号后 0/4。所以这个结果不能写成 C 视图提升了交付率，它暴露的是这个 4B 模型对机台命名的依赖。

详细数字和逐项分母见 [docs/results.md](docs/results.md)、[docs/field-results.md](docs/field-results.md)、[docs/observation.md](docs/observation.md)。

## 数据来源与许可

- 代码：Apache-2.0，见 [LICENSE](LICENSE)。
- 真实数据只有一份：Masmur Tarigan (2025), *Data for Flexible Packaging Scheduling*, Mendeley Data, V1, [doi:10.17632/h66hb89k6z.1](https://doi.org/10.17632/h66hb89k6z.1)，按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 使用。`examples/tarigan` 里的六个 XLSX 是原件，字节未改；`examples` 下的 odd、even、first20、last20 是按订单号筛选的派生切片；`evidence` 和 `field-data` 里的 Tarigan 任务包是编译结果。数据作者没有参与本项目，这些改动不代表作者认可。
- 合成材料，逐项标明：
  - `examples/lake`：虚构的 Lake 车间工作簿，5 台机器、12 张订单，本项目原创，CC BY 4.0。
  - `examples/returned.csv`、`examples/corrected.csv`：从 Lake 人工改出的退回件和修订件，只作诊断示例。
  - 1.0 的停机和急单、1.1 的全部退单事件：由工具按种子生成，不是工厂历史。
  - 松浦、岚桥、白沙、栖禾四份留出工作簿：本项目原创的合成样例，不是真实工厂，暂不公开。
- 模型输出：被评测模型 Qwen3-4B-Instruct-2507 按 Apache-2.0 发布，仓库里的运行记录据此一并公开。模型权重不在仓库里。
- 脚本对照、外部客户端示例和争用脚本都是确定性程序，不是模型输出，记录里都有标记。
- 完整说明见 [NOTICE](NOTICE)、[docs/data-card.md](docs/data-card.md) 和 [CITATION.cff](CITATION.cff)。

## 暂不公开的内容

1.1 的两组实验用到了四份留出工作簿。留出材料一旦公开，任何人（包括今后的模型训练数据）都能看到，就不能再用来做留出测试，所以下面这些暂时没有放进仓库，等下一轮留出材料造好后再考虑公开：

- 四份留出工作簿本身（松浦、岚桥、白沙、栖禾）；
- `field-data/official`、`field-data/derived`、`field-data/report.html`：首轮 60 次实跑、45 份脚本对照、导出的交互流和训练候选、离线报告；
- `field-data/contrast`、`field-data/contrast-summary.json`、`field-data/contrast.html`：B/C 40 次实跑、汇总和报告；
- 设备编号改名实验的原件。

docs 里这两组实验的数字都是真实结果，出现的地方都注明了运行记录暂不公开。完整记录保存在离线移交包里，那是项目内部保留的完整发行 ZIP，包含全部材料和运行记录，目前不公开。受影响的地方：

- `configs/field-suite.json`、`scripts/field_stats.py` 和报告模板 `src/packroute_bench/field_report.html` 里出现了这些目录的路径和材料名，只是名字，不含材料内容。
- `scripts/field_stats.py`、`packroute field verify field-data/official ...`、`packroute field contrast verify field-data/contrast ...` 在公开仓库里无法运行。
- `tests/test_field_release.py` 里有 7 项测试需要这些记录，会跳过并打印原因（Corpus 5 项、Observation 2 项）。

## 完整性核对

```bash
packroute check-release . --anchor "$(cut -d ' ' -f 1 SHA256.json.sha256)"
```

```bash
python -m unittest discover -s tests
```

`check-release` 逐字节核对 `SHA256.json` 列出的全部文件，输出 anchored=true 才算比对了索引摘要。README 本身在索引里，写不进自己的摘要，所以摘要单独放在 `SHA256.json.sha256`，首次提交的提交信息里也有一份。测试共 50 项，在公开仓库里应为 43 项通过、7 项跳过，跳过的就是上一节说的那 7 项。

## 目录

| 路径 | 内容 |
|---|---|
| `src/packroute_bench/` | 编译器、工具、判定器、回放、报告模板 |
| `tests/` | 单元测试 |
| `scripts/` | 本地 Agent 示例、材料复建、批次复原、打包、统计脚本 |
| `configs/` | 来源声明模板、事件示例、Tarigan 原件哈希、清单示例 |
| `examples/` | Tarigan 原件、派生切片、Lake 工作簿、退单示例 CSV |
| `evidence/` | 1.0 的任务、108 次实跑、回执、附加实验和派生报告 |
| `field-data/` | 1.1 的公开部分：P2b 示例、争用示例、开发小试、C 小试、两把行为锁 |
| `docs/` | 合同、数据卡、数据集、外部接入、结果、发行说明 |
| `legacy/` | 1.0 的 README 与发行索引 |
| `diagnostics/` | 1.0 开发阶段的接口小试日志 |

文档入口：[结果总览](docs/results.md) · [退单工作流](docs/field.md) · [外部接入](docs/external.md) · [争用示例](docs/contention.md) · [输入与评分合同](docs/contracts.md) · [数据卡](docs/data-card.md) · [数据集](docs/dataset.md) · [扩展适配](docs/integration.md) · [发行说明](docs/release.md)

## 关于 AI 辅助

开发中用了 AI 编程工具：1.0 和 1.1 的实现、测试、分析和文档主要借助 OpenAI Codex 完成。Anthropic Claude 独立复核了 1.1 的 B/C 记录，设计、登记并运行了设备编号改名实验，还参与了 1.1 的文档整理、在干净环境里重装验收、打包，以及整理这个公开仓库。实验数据是本地模型真实跑出来的，整理过程中没有重算、改写或删除任何研究记录。

## English summary

PackRoute Bench compiles packaging-shop scheduling workbooks into resettable agent tasks. An agent can only act through a few restricted tools (check, inspect, edit, submit); every step is recorded, and an independent judge recomputes each operation from the original workbooks rather than trusting the agent's output. Version 1.1 adds a repair task: the agent receives a returned schedule with injected errors (wrong duration, wrong process, missing operations) and must investigate, fix only the affected rows, recheck and submit. Process criteria separate "read the feedback, then fixed it" from "submitted something". All runs replay offline on a CPU; live runs use a local MLX build of Qwen3-4B-Instruct-2507 downloaded from ModelScope. The only real data source is Tarigan (2025), CC BY 4.0; all other workbooks and events are synthetic and labelled as such. Run records for the 1.1 held-out studies are not published yet, so that the held-out workbooks can still serve as held-out material; their numbers are reported in the docs. All results are internal tests, not official scores. Development was assisted by OpenAI Codex (implementation, tests, analysis and documentation) and Anthropic Claude (an independent check of the 1.1 B/C records; design, registration and runs of the machine-naming experiment; documentation, clean-environment acceptance, packaging and preparation of this public repository). No research record was recomputed, rewritten or deleted during that work. Code is Apache-2.0.
