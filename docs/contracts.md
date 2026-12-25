# 公开协议与评分规则

## 1　工作簿接入

以 [Lake](../examples/lake/) 作为干净模板。每个文件名可以变化，表名不参与识别。每张表在前 32 行内必须出现一组完整表头，允许前置标题、列重排、行重排，忽略列名两侧空白。只接受下列逻辑列。多余非空列、未知表、宏、外部工作簿关联、必需公式、错误值、空必填项、日期时间非零点或单位不明时停止。数值以存储的值为准，优先使用实际数值单元格，编号不能写作字符串。

| 表键 | 必需列 | 解释 |
|---|---|---|
| machine | No, Machine Name, Code, Color, MinSpeed, Ratio Speed, SetupTime | No 和 Code 各自唯一，MinSpeed 为米/分钟，Ratio Speed 为正倍率，SetupTime 为非负分钟。印刷机必填 Color |
| process | Code, Process | 区分大小写，P2b 独立于 P2 |
| route | No, Routing | 工序代码按连字符连接，按出现顺序保留所有位置 |
| width | No, Tipe Press Roll, Lebar Bahan | 正宽度，供核对产品外键 |
| product | No, Lebar Bahan, Jumlah Warna, Routing | 宽度号、颜色需求、路线号 |
| order | No, Prioritas, Tipe Produk, Running Meter, InDate, Deadline, Day, Due Dates | 产品号、正长度米、日历零点、日期差天数与相对分钟 |

日期用 Excel 零点或 YYYY-MM-DD。No 为 1 到 10⁹ 的整数，颜色与优先级允许 0。倍率、速度和长度不超过 10⁹。代码只接受 1–32 个英文字母、数字、下划线或点。单工序计算结果为 1 到 10¹² tick。每个目录最多 12 个 XLSX、24 张表，每文件最多 12 张表和 4 MiB，解压最多 20 MiB 和 512 个条目。每表最多 5,000 行、64 列和 40,000 个存储单元格，路线至多 32 步，总计不超过 3,000 道工序。此版本适合中小规模材料。只使用本地隔离工具可读取的字节。运行工具不是操作系统级沙箱。

来源模板见 [source.json](../examples/tarigan/source.json)。version 为整数 1，family 是同源划分键，author、title、origin、edition、license、changes 填写真实责任方、来源或内部授权、版本、许可与变更。public 是布尔值。省略声明时仅本地评估。所有副本都保留坐标与语义哈希，单表内重复键拒绝，跨表同内容择首，冲突须显式选权威表。以下三个可选键可合并进自己的完整声明。重命名列映射的方向是标准名到实际名，groups 是全量映射，不能只传要改的那一项。P2 和 P2b 须共用相同设备列表。

```json
{
  "columns": {"order": {"Running Meter": "Meters"}},
  "authority": {"order": "orders.xlsx#Orders"},
  "groups": {"P1":["M1","M3"],"P2":["M4"],"P2b":["M4"],"P5":["M14"]}
}
```

## 2　任务包和运行身份

- 格式 1 使用 UTF-8 JSON / JSONL。规范表示按对象键排序、无多余空白、中文直接编码，不允许重复 JSON 键、非有限数字或布尔值冒充数值。语义 SHA-256 为规范字节摘要，实际文件字节含结尾换行并另算哈希。任务订单按编号、工序按位置排序。输入文件摘要、清洗配置、事件、规则、初始快照均参与任务身份，时间戳和绝对路径不参与。
- inputs/ 保留原件与来源声明，audit.json 包括 files、sheets、selected、tables、points。每个来源都可定位到 文件#表名!坐标。problem.json 的 orders 包含 order、product、route、release、due、source 与 steps。每步的 position 从 1 开始，predecessor 为前一位置或 null，durations 按机器代码指定整数 tick。task.json 的 id 是去掉自身 id 的任务对象摘要，manifest.json 保存每个文件 SHA-256。rules.json 给出合同，initial.json 给出初态。任务加载从原件重建和核对，材料与双参考校准通过后才能执行。
- reference.json、alternative.json 是分别按到期日和长度编制的两份可行解。前者选最早完工，后者优先最早开始，必要时以释放顺序和小幅推迟破同解。reference_scores.json 保存独立评分，calibration.json 是受控样例清单。counterfactual.json 在有事件时记录旧计划原规则、旧计划新规则、参考修订新规则三次评分。普通 score 从不接受跨任务身份。
- reset 使用 owner.json 和新的 state-NNNNNN 目录，初态与公开输入为只读。每次 run 从相同 initial.json 新开一次状态，输入、状态和事件日志分离，用户可以保留之前的运行。拒绝越界路径、符号链接及未标记工作区。工具动作不接受路径、代码或网络地址。

例中 id 占位内容需换为同一任务的完整摘要。只列一行用于说明结构，单独交这一行会被判为部分完成。impact 为可选元数据，候选自报统计不参与判定。每一排程行只接受六个键。

```json
{"version":1,"task_id":"TASK_ID","rows":[
  {"order":13,"position":1,"process":"P1","machine":"M3","start":60857952,"end":63770556}
]}
```

## 3　零容差合同

时间原点为最早 InDate 的本地日历零时，不跨时区换算。每天 1,440 分钟，每分钟 1,200 tick。Day 等于 Deadline 与 InDate 的日期差，Due Dates 等于 Day × 1,440。交期为释放时刻加相对分钟，恰在截止时刻结束算准时。优先级仅作上下文。设备能力和工艺是建模假设，未由工厂现场确认。

| 工序 | 设备池 | 附加判据 |
|---|---|---|
| P1 | M1–M3 | 颜色容量不小于产品颜色 |
| P2、P2b | M4–M6 | 共享资源，两个位置都必须出现 |
| P3 | M7–M8 | 不抢占 |
| P4 | M9–M13 | 不拆单 |
| P5 | M14–M15 | 不重叠 |

时长取 `round_half_even(1200 × (米数 / (MinSpeed × Ratio Speed) + SetupTime))`，精确有理数计算，只在最后一步舍入。准备时间占机。区间左闭右开，相邻合法，相交 1 tick 即失败，检查所有仍活跃的区间。没有额外宽度约束、转运、休息日或顺序相关换线。普通时间字段为 0 至 2⁵³−1 的整数。候选最多 6,000 行。

[独立判定器](../src/packroute_bench/judge.py) 从审计后的原表逐项重建工序和可选设备，重算交期、用商余数实现半偶舍入，不导入规划器。工具和判定器共用基础读表和已公开的设备组假设，解析层的系统性偏差仍可能影响两者。需配合异源排程和换料测试。

- identity、format 核对绑定、字段和类型。coverage、unique、extra、process 核对工单及路线位置。machine、capacity、duration、release、predecessor、overlap 核对工艺、资源和时间。frozen、cut、outage、rush 核对事件。checks 中 total 为检查机会，applicable 为可判项，passed、violations 分别为通过和违规。无适用项为 0，比例记为不适用。并发按同机区间对计数，错误证据最多保留 256 个，剩余见 omitted。
- 覆盖率分子是出现恰好一次、字段有效且工序名正确的键。任意硬约束失败都不通过，质量为空。feasible 是排程本身的合规性。独立候选的 submitted 为 null，level 可为 feasible、partial、failed。真实运行还要求显式提交，完整为 complete，未提交且零进展为 failed，部分进展为 partial。材料、环境和评分器错误另列，不算模型答错。
- 末道完工 C 与绝对交期 D 决定质量。先比较延期单数，再比较 Σ max(0, C−D)，最后比较 max C，三者均越低越好。impact 另列变动工序数、新增工序数、原订单延期变化和急单准时性。

## 4　事件与工具

已有旧计划按开始时间、单号、位置排序，取从零起第 floor(工序数/3) 个起点为切点。不能形成正切点或变更无效时停止。合成停机从切点起占用被命中机器 480 分钟。合成急单取最小订单号对应产品，订单号为已有最大号加一，长度 24,000 米，切点释放，一天后到期。所有 start < cut 的旧行逐字段冻结，包括跨切点在制项，其他行最早从切点开始。连续交接的第三段取一般切点与前次停机结束的较晚者。

| JSON 动作 | 唯一效果 |
|---|---|
| `{"tool":"status"}` | 查看最新状态 |
| `{"tool":"notice"}` | 显式读取未处理事件。事件前禁止重排和提交 |
| `{"tool":"inspect","order":13}` | 也可单用 product、route、machine。返回首个匹配及最多 5 个步骤和区间 |
| `{"tool":"plan","batch":1,"sort":"due","choose":"finish"}` | 按截止日和编号排成至多 3 个批次，处理一个指定批次。可用 orders 数组代替 batch，限 1–10 个互异编号 |
| `{"tool":"undo"}` | 恢复最近一次 plan 前的草稿 |
| `{"tool":"submit"}` | 原样提交并结束，不补排 |

排序可选 due、release、length，选机可选 finish、start、speed。工具只移除所选订单的可动部分，保留其他排程，在可用日历空隙中按序插入。A 返回计数和最多 10 个待修订单编号。B 额外提供最多 3 条位置诊断及 3 个延期量。每轮自动带当前状态，模型仍需自己执行操作。诊断脚本以 JSON 数组给出动作，来源标为 script。

## 5　轨迹、版本与信任

header.json 保存任务、模型与软件标识、代码文件摘要、预算、提示、种子及 UUID。events.jsonl 按序记录实际 request、response、解析、完整可见反馈、变更行、前后状态、时间和用量。首条 previous 绑定运行头，各条 hash 绑定完整事件及前序。draft.json 为终态，只有显式提交才有 submission.json。verdict.json 为当时评分，seal.json 封闭事件条数、末摘要、终态与工件哈希。离线 replay 重新执行每次操作并核对现场请求、结果与新评分，不生成模型回复。延迟和 token 计数为记录值，离线只复核范围、来源标记、总预算与封签，不重新推理或重算分词。

核验发行 SHA256.json 需可信外部锚点。攻击者若能同时重写程序、工件和所有摘要，自签链不能证明模型来源。单次 replay 无外部摘要时可复算，不授予正例资格。正例还要求真实模型来源、许可声明为公开 CC BY 4.0、完整重放和显式有效提交。只有已核验的配套收据才应作为 export 的 --anchor。每行导出包含 task_id、run_id、family、source、model、group、seed、interactions、artifact、verdict、seal。

本版不迁移未知主版本。不要把旧任务的 id 写入新任务。规则、工具、清洗或实验设计变更后另开目录、更新版本并保留旧版环境。原协议须用匹配版本的源文件和锁回放。依赖冲突、损坏记录和不可评估错误返回非零或独立机器字段，不能用改写日志恢复。

## 6　1.1 退单任务、诊断与外部接入

本节只列边界，完整定义见[退单工作流与操作合同](field.md)、[外部接入](external.md)、[争用案例](contention.md)与[数据集](dataset.md)。1.1 不改变上文 1–5 节的任何格式、判定或信任规则；1.0 的任务包、轨迹和导出保持原样。

- **退单任务包** 由 `field create` 从版本 1 任务目录与一份该任务下合法的计划生成。目录含 spec.json（事件类别与注入种子）、event.json（受控改动的行键与方式，仅评测端读取）、clean.json（合法历史，仅评测端读取）、draft.json（模型看到的退单草稿）、initial.json、calibration.json、index.json 与 manifest.json。五类事件为 clean、duration（一道工序结束提前 1 tick）、process（工艺码误记）、missing（两个不同订单各漏末道）、mixed（三个订单分别漏末行、提前 1 tick、工艺误记）；`--event` 可显式给至多四个不重复位置，含中间工序。行键以任务编号、注入种子、类别与行键的 SHA-256 稳定选取，排除已开工冻结行。
- **模型可见事实与动作** 只有 check、inspect、edit、submit 四个工具。check 返回按公开规则计算的问题位置（最多 12 个），inspect 返回一个 (order, position) 的记录、源单元格、设备时长与 actual/expected，缺行时给各合格设备首个可用开工；edit 只操作指定位置，mode 为 label、end、insert 或 move，可选同名显式值按原样写入；submit 提交现稿。A、B 只在诊断字段编码上不同，C 仅在 inspect 不一致后追加一句机械复述。每次请求恰为 system 与 user 两条消息，预算 16 轮、每轮 160 生成 token、累计 2,560、输入 4,096、软时限 180 秒。
- **完整交付** 要求：通过基础合同；有初查；每次写入前在同一草稿版本上查到该位置并调查；命中全部注入故障；无旁改、无错改；最后一次修改后复核无冲突；正式提交。业务可行（feasible）与完整交付（complete）分别记录；失败原因枚举为 infeasible、unrepaired、missing_investigation、no_clear_recheck、round_limit、wrong_edit 等，均可从 events.jsonl 重算。训练资格另加：开发来源、真实模型、完整交付、无无效动作、无原地重读、无错误显式值，且回合与留出请求精确交集为零。
- **坏表诊断** `field diagnose INPUT CSV OUT` 读六列 CSV（order、position、process、machine、start、end，UTF-8 可带 BOM，列序任意，至多 8 MiB 与 6,000 行），按原工作簿生成的基础规则逐行核对 coverage、unique、process、machine、capacity、duration、release、predecessor、overlap，不剔除坏行，不自动纠正，不调用模型。结构错误返回 2，业务结果读 diagnosis.json 的 feasible。输出恒为私有，不进入任何导出。
- **外部交互** `field interact CASE OUT --arm A|B --rounds N` 以 JSONL 换行分帧，stdout 每轮一个 observation 对象（origin、seq、messages），stdin 每轮一行动作原文（单行上限 65,536 字符，超过 2,048 字符的动作计为长度错误并耗费一步），终局 terminal 含 complete、feasible、hits、invalid、seal、anchor。原文数组经 Script 重放生成 run/，`verify-interact` 核对索引、原文、每轮观测、反馈与终局。所有外部记录标 external-unverified、零模型 token、training=false，不能并入模型矩阵。命令行不反序列化外部对象、不执行插件、不联网。
- **争用案例** `field contention TASK OUT [--plan FILE]` 只处理 base 任务，至多 400 个非末道位置、每处 16 台合格机器、40,000 对候选，按 (order, position) 升序取首个满足“贪心按最早完工与最早开工都堵死第二道、先看两项稀缺优先可交付”的双缺行对。输出 case/（标准退单任务包）、event.json、comparison.json（全部可操作分支的真实 Desk 执行与判定）、greedy/ 与 scarce/ 两条公开观测脚本的 exchange.jsonl、external.json 与 run/，以及 index.html。`verify-contention ROOT [--anchor SHA]` 复算全部。
- **两组研究记录的协议**（运行记录暂不公开）均在首次推理前登记 protocol.json 字节摘要（首轮 `9852c53f…`，B/C `4b48a3cd…`），行为锁分别为 `f4196f29…`（`field lock`）与 `2801dca6…`（`field contrast lock`）。锁覆盖核心实现文件、提示、模型文件摘要、预算与解码参数；报告、文档、非行为工具不在锁内。

