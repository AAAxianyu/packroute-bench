# 独立观察表达实验（B/C 40 槽位）

**预登记主终点：含缺行任务完整交付 B 0/8，C 4/8。C 视图纠正了缺行的编辑模式；是否能完整交付取决于机台编号是否为 M+数字风格，改名实验 8/8 对整体翻转。** n=8，单次尝试，两个推理种子的动作序列 19/20 相同、终局排程 20/20 相同，实际独立观察约 4 对；8 对同任务同种子配对 C 胜 4、B 胜 0、无平局交付。非缺行故障两臂 8/8，干净负控两臂 4/4 且零误改。复核方随后只改机台编号、其余全同的 20 槽位实验（下文「设备编号敏感性」）把 C 的 4 次交付完全归因于栖禾的 M 风格编号，所以本页不得写成 C 视图提升交付率。本页不写结论，也不能与首轮 60 次或 1.0 的 108 次相加或相除。

[行为锁](../field-data/contrast-lock.json) · [开发小试汇总](../field-data/contrast-pilot-summary.json) · [开发小试记录](../field-data/contrast-pilot/) · [首轮实验](field-results.md)

本页的运行记录暂不公开。实验用到白沙、栖禾两份留出工作簿，公开后它们就不能再当留出用，所以离线报告 `field-data/contrast.html`、汇总 `field-data/contrast-summary.json`、预登记协议与运行目录 `field-data/contrast/`，以及设备编号改名实验的原件都没有放进公开仓库，完整记录在离线移交包里。下面的数字都是真实结果。Tarigan 上的两条 C 开发小试是公开的。

## 动机与设计

首轮留出含缺行任务 0/16，典型失败是模型在 inspect 已返回 current=null、row 实有 0 预期 1 并给出 free_start 后，仍在不存在的行上反复选 label。首轮留出已开封，只能用于发现问题。于是事先约定好设计，另造两份未见材料，在行为锁冻结后才交给实现方，检验“同一组公开事实换一种表达会不会改变实际交付”。

- **B** 是首轮的 B 臂原样：逐行标记字段的结构化反馈。**C** 用同一反馈、同一系统合同、同一工具、同一预算和判据，只在 inspect 出现不一致之后，把当时已呈现的实际值与预期值用一句通用英文机械复述（如“条目数预期 1、实有 0，行缺失”）。不含工单标签、故障清单、目标动作、设备建议或解法。每一步同时记录字段原文 original 与实际请求 request，可逐条核对 C 没有新增事实。
- 材料为复核方原创合成的白沙（9 单 37 道，第二可行计划）与栖禾（23 单 92 道，参考一），来源族 review-quay、review-plain，均为 heldout，CC BY 4.0，不是真实工厂。输入清单 SHA-256 `bb0c4cb64c8b54aa6950cf480b4d4600cb1e351b16489a8522ffdf05ee40d05b` 在冻结前由复核方登记。
- 2 工作区 × 5 类（干净、工时、工艺、双漏行、混合）× B/C × 推理种子 107、149，故障种子 29，共 40 槽位，单次尝试，无重试，不入训练。行为锁 `2801dca63e35bb251d0a65c2a28b44ff156cbd1465e0820856fdce631d065a73`（`packroute field contrast lock`），独立模块 `contrast.py` 摘要 `7e48c845…`，核心锁与首轮相同 `f4196f29…`。协议 `protocol.json` 摘要 `4b48a3cd8185a803f5928ecd7aa3a5f451fd03871e3670bf2ba927052a32c09c`，在首次推理前登记。
- 开发小试仅在 Tarigan 做 2 条 C（故障 29，推理 103）：missing 8 步命中 2/2，mixed 11 步命中 3/3，均完整交付。保存在 `field-data/contrast-pilot`，不入 40 槽位分母。

## 结果

| 问题 | B 完整交付 | C 完整交付 | B 命中 | C 命中 | B 无效调用 | C 无效调用 |
|---|---:|---:|---:|---:|---:|---:|
| 干净负控 | 4 / 4 | 4 / 4 | 不适用 | 不适用 | 0 | 0 |
| 单处工时 | 4 / 4 | 4 / 4 | 4 / 4 | 4 / 4 | 0 | 0 |
| 单处工艺 | 4 / 4 | 4 / 4 | 4 / 4 | 4 / 4 | 0 | 0 |
| 双漏行 | 0 / 4 | 2 / 4 | 0 / 8 | 6 / 8 | 47 | 22 |
| 混合退单 | 0 / 4 | 2 / 4 | 6 / 12 | 8 / 12 | 36 | 22 |
| **含缺行合计（主终点）** | **0 / 8** | **4 / 8** | 6 / 20 | 14 / 20 | 83 | 44 |
| 全部故障 | 8 / 16 | 12 / 16 | 14 / 28 | 22 / 28 | 83 | 44 |

| 臂 | 完整交付 | 命中 | 无效调用 | 重复无效 | 原地重读 | 总步数 | 完整输入 token | 生成 token | 旁改 / 错值 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| B | 12 / 20 | 14 / 28 | 83 | 67 | 11 | 176 | 85,216 | 3,285 | 0 / 0 |
| C | 16 / 20 | 22 / 28 | 44 | 40 | 0 | 150 | 69,122 | 2,518 | 0 / 0 |

20 对配对中均交付 12、均未交付 4、仅 C 4、仅 B 0；终局排程逐行相同 14 对，动作序列相同 12 对。C 的输入 token 反而少 16,094，因为无效调用和步数更少，复述文字本身的开销小于节省的轮次；两臂不是等 token 比较。16 次含缺行任务中，首次看到缺行后的下一步动作：B 8/8 在不存在的行上 edit/label，C 8/8 edit/insert。这只说明观察与随后动作的先后关系，不是对模型内部推理的断言。按工作区拆开看，C 的 4 次交付全部来自栖禾（双漏行 8 步 2/2，混合 11 步 3/3，两个种子动作完全相同）；白沙的双漏行与混合两臂均 0/4，C 在白沙分别命中 1/2 与 1/3 后在 16 轮上限结束，每次 11 个无效调用。同一工作区内两个推理种子的结果和命中完全一致，所以“两个种子各 2/4”实际上是同一工作区的重复，不是两份独立证据。记录全部保存在 `field-data/contrast/runs`（暂不公开）。栖禾与白沙的差别由下一节的改名实验解释：两者机台编号风格不同。

## 复算

以下四条需要暂不公开的 `field-data/contrast`，只能在离线移交包里运行。公开仓库里可以重放的是开发小试：`packroute field contrast replay field-data/contrast-pilot/cases/tarigan-mixed field-data/contrast-pilot/runs/tarigan-mixed-C-103`。

~~~sh
python scripts/field_stats.py .
packroute field contrast verify field-data/contrast --summary field-data/contrast-summary.json --anchor 4b48a3cd8185a803f5928ecd7aa3a5f451fd03871e3670bf2ba927052a32c09c
packroute field contrast replay field-data/contrast/cases/fresh1-missing field-data/contrast/runs/fresh1-missing-C-107
packroute field contrast report field-data/contrast work/contrast.html --link-main
~~~

`contrast verify` 重放 40 条并与汇总严格比对，`--anchor` 是 `field-data/contrast/protocol.json` 的字节摘要；`replay` 对单条核对 original 与 request 的对应关系、回执、版本与终局评分；`report` 重新生成离线页面到新路径，不覆盖发行页。

## 设备编号敏感性（复核方改名实验，仅 C 臂 20 槽位）

**结果：含缺行 8 对逐一翻转。** 白沙的机台改成 M 编号后，双漏行 2/2、混合 3/3 完整交付（原 C 两类各 0/2，原记录每条 11 次编辑引用不存在的 M3）；栖禾的机台改成 PR/CT/SL/FIN 编号后，双漏行 1/2、混合 2/3 到 16 轮上限（原 C 两类各 2/2，改名记录分别 11 次与 8 次编辑引用不存在的 M2）。主终点合计改名后 4/8、原记录 4/8，命中 16/20 对 14/20。12 个干净与单项故障对照两边 12/12、零误改；逆映射后改名案例的干净计划与原案例逐行相等（all_clean_rows_equal=true）。两个推理种子的结果仍完全相同。

- **设计**：复核方在原 B/C 协议（`4b48a3cd…`）与行为锁（`2801dca6…`）不变的前提下，只把两份留出工作簿里的机台编号按固定映射改名：白沙 K2/K7/K8/D9/D10/H_4/H_5/FIN1–3 → M1–M5、M10、M11、M14–M16；栖禾 M1/M3/M4/M6/M7/M8/M14/M15 → PR1/PR3/CT4/CT6/SL7/SL8/FIN1/FIN2。其余文件、故障种子 29、推理种子 107 与 149、五类任务、16 轮预算、判据全部相同，只跑 C 臂，20 槽位单次尝试。协议 `protocol.json` 摘要 `4c0de329bfb289b27dda6a9ed0def5601f4dc61daee8442ff9d360756c4b9586`，于 2026-12-15 08:29:41 UTC 在首次推理前登记（`registered.json`）。运行器 `alias_runner.py` 只复用冻结模块 `contrast.perform` / `contrast.replay`，不写入 `field-data`。
- **逐槽位**（原 C 记录 → 改名后；交付 = 完整交付，幽灵 = 编辑引用不存在机台的次数）：

| 槽位（两种子相同） | 原 C：交付 / 命中 / 步数 / 幽灵 | 改名后：交付 / 命中 / 步数 / 幽灵 |
|---|---|---|
| fresh1 白沙 clean、duration、process（6 槽位） | 是 / 全部 / 2 或 5 / 0 | 是 / 全部 / 2 或 5 / 0 |
| fresh1 白沙 missing ×2 | 否 / 1/2 / 16 上限 / 11 | **是** / 2/2 / 8 / 0 |
| fresh1 白沙 mixed ×2 | 否 / 1/3 / 16 上限 / 11 | **是** / 3/3 / 11 / 0 |
| fresh2 栖禾 clean、duration、process（6 槽位） | 是 / 全部 / 2 或 5 / 0 | 是 / 全部 / 2 或 5 / 0 |
| fresh2 栖禾 missing ×2 | 是 / 2/2 / 8 / 0 | **否** / 1/2 / 16 上限 / 11 |
| fresh2 栖禾 mixed ×2 | 是 / 3/3 / 11 / 0 | **否** / 2/3 / 16 上限 / 8 |

- **机制**：首轮 60 次中含缺行全部失败，是因为模型看到缺行后用 label 而非 insert（每条缺行槽位 9–13 次 label 被拒）；C 视图把这一步纠正为 insert，16 条含缺行记录首次看到缺行后 8/8 是 insert。但 insert 之后，若机台不是「M+数字」风格，模型在第二处缺行反复编造 M2 或 M3，直到预算耗尽。Tarigan、岚桥、栖禾的机台是 M 风格；松浦、白沙不是（见[数据卡](data-card.md)的「机台编号风格」列）。
- **表述**：B/C 对照里「C 4/8 对 B 0/8、效应集中在栖禾」由机台编号风格完全解释，C 视图的收益只在 M 风格编号下兑现。全部文档统一写成「C 视图纠正了缺行的编辑模式；是否能完整交付取决于机台编号是否为 M+数字风格，改名实验 8/8 对整体翻转」，不写成 C 视图提升交付率。这是本 4B 模型的局限，也是基准区分度的真实来源之一。
- **边界与处置**：不改变 B/C 与首轮的冻结结论，20 条记录不入训练、不进任何分母，不按机台名重排候选；提示中不加「机台名以现场为准」之类的修补，若要修补须作为新臂另开实验。原件（改名案例、协议、登记、20 条运行记录与回执、`summary.json`、`run.log`）与运行器暂不公开，保存在离线移交包的 `verification/alias-test/`。
- **复算**（只能在离线移交包根目录运行，CPU）：

~~~sh
PYTHONPATH=packroute-bench-1.1/src python verification/alias-test/alias_runner.py verify verification/alias-test packroute-bench-1.1/field-data/contrast OUT.json
~~~

预期输出 primary 的 alias_complete=4、original_complete=4、alias_ghost=38、original_ghost=44，controls 两边 12/12，all_clean_rows_equal=true；OUT.json 的 rows 给出逐槽位比较，白沙四条 complete 0→1、栖禾四条 1→0。脚本以相对导入复用冻结模块，必须带 PYTHONPATH 或在已安装 wheel 的环境执行。

## 边界

- 两份材料由同一复核方编写，数量和规模都小；不同工作区、种子与类别共享同一模型，不是独立样本。没有做显著性检验，也不应做。
- C 的表达是人工设计的单一变体，没有探索其他表达方式；能确认的只有“同一公开事实的自然语言复述与结构化字段并列呈现时，该模型看到缺行后的首次动作由 label 变为 insert”；交付是否完整另取决于机台编号风格（见上节），不能归因于 C 视图本身。
- 首轮 60 次（A/B）与本实验（B/C）臂定义不同、材料不同、故障种子不同，任何合并比例都是错误的。首轮结论不因本实验改动。
- 本实验全部记录不进入 training.jsonl，`eligible` 为 0。
