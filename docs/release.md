# 1.1.0 发行说明

本版在 1.0.0 的工作簿编译器、可重置任务、独立判定、真实模型轨迹、正式基线与离线报告之上，新增现场退单返修任务协议与 CLI（`packroute field`）、无参考计划的坏表诊断、外部 Agent JSONL 接口、机台争用案例生成器与练习页、退单数据集导出与 DataFlow 回合算子，以及两组已封存的研究记录（首轮 60 次、独立 B/C 40 次）。两组研究记录用到了留出工作簿，运行记录暂不公开，见下文「公开范围」。

被评测模型为 Qwen3-4B-Instruct-2507-4bit（MLX-LM 0.32.2）。诊断脚本、参考流程、脚本对照、外部客户端示例和人工错例都另行标记，不与模型实跑混计。

开发中使用了 AI 辅助：1.0 与 1.1 的实现、测试、分析和文档主要由 OpenAI Codex 辅助完成。Anthropic Claude 独立复核了 1.1 的 B/C 记录，设计、登记并运行了设备编号改名实验，还参与了 1.1 的文档整合、在干净环境里重装验收、打包，以及整理这个公开仓库。实验数据是本地模型真实跑出来的，整理过程中没有重算、改写或删除任何研究记录。

## 1.1 相对 1.0 的变化

| 范围 | 1.0.0 | 1.1.0 |
|---|---|---|
| 任务 | 从空表排程，响应停机与急单 | 新增：拿到一份被退回的交接表，调查、局部修改、复核、提交；五类退单事件，可指定中间工序 |
| 命令 | audit、build、run、replay、verify、demo 等 | 新增 `field` 子命令 21 个：diagnose、preflight、intake、demo、create、reset、run、replay、review、prepare、batch、verify、summary、export、report、lock、interact、verify-interact、contention、verify-contention、contrast |
| 判据 | 硬约束与质量向量 | 新增过程判据：初查、同版本调查后再修改、命中全部故障、无旁改与错改、末次修改后复核、正式提交 |
| 实验 | 108 次正式矩阵 + 附加实验 | 新增首轮 60 次 + 45 份脚本对照，独立 B/C 40 次，各自预登记协议与行为锁；复核方另做设备编号改名实验 20 次。三者的运行记录暂不公开 |
| 数据 | 108 条正例与去重索引 | 新增两层筛选的 8 条训练回合、24 条失败分析、60 条交互流、来源隔离与留出交集检查 |
| 接口 | DataFlow VerifiedRecords | 新增 VerifiedTurns 回合算子、外部 Agent JSONL 协议、争用练习页 |
| 版本 | 1.0.0 | 1.1.0，`legacy/` 保留 1.0 README 与发行索引；1.0 命令、证据与报告原样保留 |

1.0 的核心、证据和报告未改动，1.1 的核心代码由两把行为锁约束：首轮 `f4196f29d10b9075c3157b72717ce9bd6bc8d1a7cdd034746c2df425f2457c58`，B/C `2801dca63e35bb251d0a65c2a28b44ff156cbd1465e0820856fdce631d065a73`。改动锁内文件会使 `packroute field lock` 或 `packroute field contrast lock` 的摘要变化，相关实验必须另开目录重新登记。报告模板、文档、脚本示例和非行为工具可独立更新。

## 发行索引

`SHA256.json` 列出固定的几个根文件（LICENSE、NOTICE、CITATION.cff、README.md、pyproject.toml、两份依赖锁、.gitignore）和 configs、diagnostics、docs、evidence、examples、field-data、legacy、scripts、src、tests 十个目录下全部文件的 SHA-256。README 在索引内，不能写进索引自己的摘要，所以索引的摘要放在根目录的 `SHA256.json.sha256`（不在索引内），同时写在首次提交的提交信息里。

```sh
packroute check-release . --anchor "$(cut -d ' ' -f 1 SHA256.json.sha256)"
```

输出 anchored=true 且返回码为 0，说明 `SHA256.json` 与记录的摘要一致，所列文件逐字节一致。公开仓库的索引只覆盖公开的文件，README、NOTICE 和 docs 也按公开范围改写过，所以它的摘要和离线移交包里的索引不同。仓库用 `.gitattributes` 关闭了换行符转换，在 Windows 上克隆也应得到相同字节。

改动任何被索引的文件后，删掉 `SHA256.json` 再运行下面的打包脚本，会重新生成索引，同时在新目录里构建 ZIP 和代码 wheel；然后用 `shasum -a 256 SHA256.json > SHA256.json.sha256` 更新摘要文件。打包脚本在临时目录离线构建 wheel，需要环境里已有 setuptools 80.9.0 和 wheel 0.45.1。

```sh
pip install setuptools==80.9.0 wheel==0.45.1
PYTHONPATH=src python scripts/package_release.py dist
cd dist
shasum -a 256 -c SHA256SUMS
```

## 测试覆盖

| 核验范围 | 方法与局限 |
|---|---|
| 原件、换料、精确工时、错例 | tests/test_domain.py 验证行列重排、日期平移、重复与授权、键和边界。独立已知排程只用于外部核对 |
| 轨迹篡改和来源 | tests/test_replay.py 检验重排、删改、截断、伪造反馈、来源、路径和 HTML 注入。依赖外部可信摘要 |
| 退单任务、诊断与导入 | tests/test_field.py 覆盖五类事件、显式值、过早提交、旁改拒绝、坏 CSV、BOM 与乱序列、私有继承 |
| 外部交互与争用 | tests/test_interact.py、tests/test_contention.py 检验 JSONL 分帧、非法输入、EOF、脚本重放一致与选例器 |
| 研究记录重建 | tests/test_field_release.py 从原始事件重建 60 次导出与 40 次 B/C 汇总并按字节比对。这 7 项需要暂不公开的记录，公开仓库里会跳过并给出原因 |
| 1.0 结果重建 | tests/test_experiments.py 与 `packroute verify evidence` 复算 108 次、5 个附加阶段、正例和汇总 |
| 发行字节 | `check-release` 核验所有索引文件 |
| 浏览器 | 离线检查桌面与 375 像素窄屏、具名复核按钮、键盘焦点、筛选来源与通过/失败/脚本。其他平台未作兼容承诺 |

已知限制：真实来源只有 Tarigan V1，其余五份材料都是合成的；单一 4B 模型，不能区分任务难度与模型能力；留出含缺行任务 0/16，B/C 的交付差异完全由机台编号风格解释；训练候选只有 8 条；离线回放不能独立证明原模型身份；工艺与设备组为公开假设；判定器与编译器共用读表层，独立的日历核算脚本由复核方保存，没有放进仓库；外部 Agent 接口不隔离文件系统。完整 DataFlow 训练链、赛事正式基线与主办方的额外限制尚未验证。

## 公开范围

| 内容 | 来源与许可 | 公开仓库 |
|---|---|---|
| src、tests、scripts、configs、docs、legacy、diagnostics | 本项目代码与文档，Apache-2.0 | 包含 |
| examples/tarigan，evidence 与 field-data 里的 Tarigan 任务包 | Masmur Tarigan 2025 V1 原件及其编译结果，CC BY 4.0 | 包含，NOTICE 署名 |
| examples/lake、examples/returned.csv、examples/corrected.csv，odd、even、first20、last20 切片 | 本项目原创合成，或 Tarigan 派生切片，CC BY 4.0 | 包含 |
| evidence（1.0 全部实跑、附加实验与派生报告） | Tarigan、Lake 与本地 Qwen3-4B 实跑 | 包含 |
| field-data 的 p2b、contention、pilots、contrast-pilot 与两把行为锁 | Tarigan 材料上的脚本示例、开发小试与 C 小试 | 包含 |
| 四份留出工作簿：松浦、岚桥（首轮）、白沙、栖禾（B/C） | 复核方原创合成，CC BY 4.0 | 暂不公开 |
| field-data/official、field-data/derived、field-data/report.html | 首轮 60 次实跑、45 份脚本、导出与报告，含松浦、岚桥 | 暂不公开 |
| field-data/contrast、contrast-summary.json、field-data/contrast.html | B/C 40 次实跑、汇总与报告，含白沙、栖禾 | 暂不公开 |
| 设备编号改名实验原件 | 改名后的白沙、栖禾与 20 次实跑 | 暂不公开 |
| 模型权重、离线依赖 wheel、移交 ZIP | 第三方或构建产物 | 不放进仓库 |

留出材料一旦公开，任何人（包括今后的模型训练数据）都能看到，就不能再用来做留出测试。等下一轮留出材料造好后再考虑公开这些记录。它们的完整内容在离线移交包里。

报告模板 `src/packroute_bench/field_report.html` 里有两条说明横幅：`#privacy` 只在存在私有来源时显示，`#heldout` 只在页面含留出来源实跑时显示。用户自己导入的六表与退回 CSV 默认按私有处理，诊断输出不进入任何数据流。
