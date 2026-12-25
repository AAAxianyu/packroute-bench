# 数据卡与复用边界

## 材料和归属

- Masmur Tarigan，2025，*Data for Flexible Packaging Scheduling*，Mendeley Data V1。[DOI](https://doi.org/10.17632/h66hb89k6z.1) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。[原件](../examples/tarigan/)共六份 XLSX，按[发布者的逐文件哈希](../configs/tarigan-sha256.json)核验。文件字节未改，旁边另附来源声明。工作簿作者没有参与本项目的演示性删改。
- [Hopalı 2026 V1](https://doi.org/10.17632/32w9p7pj9r.1) 用于理解包装建模口径。独立验收者在隔离环境用已有可行排程做对照。该排程及其求解器均未随包提供，未输入模型。外部工作报告的 8 单延期属于原有结果。
- Lake 为独立编写的虚构工作簿，5 台机器、12 单，日期与参数均为示例，按 CC BY 4.0 准备。停机、急单、故障注入均由本工具合成，不应解读为工厂历史。
- 代码按 [Apache-2.0](../LICENSE) 准备。原件及其衍生部分保留署名、许可链接和修改说明。权重、运行环境、上游训练栈和其他求解器均不在发行包中。MLX、Qwen、DataFlow、Python 库各自适用原许可。被评测模型 Qwen3-4B-Instruct-2507 按 Apache-2.0 发布，不限制模型输出的再分发，公开仓库里的运行记录据此一并发布。导出资格只表示通过本地数据筛选。
- [FJSPLib mk01](https://github.com/ScheduleOpt/benchmarks/blob/68e5de6ecf1627425f3e3cbf896341aa053c4846/flexible-jobshop/instances/json/mk01.json) 是可选的独立输入，按 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) 单独获取与处理。只在本地校验。发行包中没有原文件或其图数据。

## 总量与划分

| 工作区 | 来源族 | 变换 | 单数 |
|---|---|---|---:|
| tarigan | tarigan-v1 | 原件，列与副本按内容审计 | 59 |
| odd | tarigan-v1 | No 为奇数 | 30 |
| even | tarigan-v1 | No 为偶数 | 29 |
| first20 | tarigan-v1 | No 不大于 20 | 20 |
| last20 | tarigan-v1 | No 大于 39 | 20 |
| lake | lake | 原创，主键不连续 | 12 |

1.1 另有五份用于退单实验的材料。公开仓库只含 Tarigan，它的任务包在 `field-data` 的 p2b、contention、contrast-pilot 里；另外四份是留出工作簿，暂不公开，下表只列它们的基本信息：

| 工作区 | 来源族 | 作者与性质 | 单数 / 工序 | 机台编号风格 | 用途 |
|---|---|---|---:|---|---|
| tarigan | tarigan-v1 | Tarigan V1 原件，合法历史为 1.0 的 A-17 真实提交 | 59 / 237 | M+数字（M1–M15） | 首轮开发来源；争用示例默认材料 |
| hold1 松浦 | review-estuary | 复核方原创合成，中文表头映射，CC BY 4.0 | 13 / 59 | 非 M（A6、A10、CU、L1、L2、SL、ZP、ZQ） | 首轮留出，取参考一 |
| hold2 岚桥 | review-pass | 复核方原创合成，CC BY 4.0 | 17 / 69 | M+数字（M1、M3、M4、M5、M9、M15） | 首轮留出，取合法替代 |
| fresh1 白沙 | review-quay | 复核方原创合成，英文别名表头与自定义设备组，CC BY 4.0 | 9 / 37 | 非 M（K2、K7、K8、D9、D10、H_4、H_5、FIN1–3） | B/C 留出，取第二可行计划 |
| fresh2 栖禾 | review-plain | 复核方原创合成，六个文件拆表，CC BY 4.0 | 23 / 92 | M+数字（M1、M3、M4、M6、M7、M8、M14、M15） | B/C 留出，取参考一 |

机台编号风格一列来自各任务包 `clean.json` 的设备能力表；复核方的改名实验表明本 4B 模型在 C 视图下能否完整交付含缺行任务取决于该风格（见[观察实验](observation.md)「设备编号敏感性」），后续难度阶梯与数据划分应把机台标识的多样性纳入考虑。这里的复核方指项目内部与实现分开的复核环节，不是外部第三方。四份工作簿由复核方在行为锁冻结后才投放，实现方在冻结前没有接触；它们是合成样例，不是第二家真实工厂，也不代表真实故障率。它们已作留出使用，一旦公开就不再具备留出身份，所以目前没有放进公开仓库，等下一轮留出材料造好后再考虑公开；完整材料和运行记录在离线移交包里。报告页面在含留出实跑时会显示说明横幅。公开范围见[发行说明](release.md)。退单事件全部由工具按种子注入。`examples/returned.csv` 与 `examples/corrected.csv` 是从 Lake 合成表按绑定位置人工改动的退回件与修订件，仅作诊断示例。

每份材料构造基础、停机、插单三个任务，只有两个来源族。开发者已接触材料和样例，全部属于开发评估。后续若训练，须以来源族为单位划分，严禁把切片或事件版本分到另一侧充当独立验证。四种切片经过取列、去副本、重写表头与行筛选。复建程序同时产出独立样例，采用指定的 openpyxl 版本和固定 ZIP 时间。

```sh
PYTHONPATH=src python scripts/materials.py examples/tarigan work/rebuilt-examples
```

## 记录的使用

[运行数据](../evidence/runs/)逐次保存真实请求、响应、动作、可见反馈、时间、前后摘要和行级改动。[导出正例](../evidence/derived/positive.jsonl)每行含任务与运行号、来源组、提示和回复、反馈、最终提交和复算结论。字段说明见[协议](contracts.md)。模型只看工具返回的材料片段，脚本和参考不算训练正例。完整证据能重放，单独的训练行仅作索引和内容载体。

[去重索引](../evidence/derived/positive-index.json)保留每个任务与排程组合在固定计划顺序中的第一个槽位及全部成员。相同工序行可能对应不同输入、策略或种子。另按完整工具实参数组计算不同动作序列，不把重复次数当成独立决策。正式失败集为空。单轮压力和局部返修的真实负例另存在 [extra](../evidence/extra/) 及独立报告视图，各自保留不同预算或工具协议，禁止并入正式监督数据。

### 1.1 记录的使用

首轮记录 `field-data/official` 含 15 个退单任务包、60 条模型运行与 45 份脚本运行、每条回执与预登记协议；导出 `field-data/derived` 含 60 条交互流、8 条训练回合、24 条失败分析、去重索引与 DataFlow 白名单，边界见[数据集](dataset.md)。B/C 记录 `field-data/contrast` 含 10 个任务包与 40 条运行，训练资格恒为否。这三个目录包含留出材料的运行，暂不公开。[开发小试](../field-data/contrast-pilot/)2 条单列，是公开的。[争用示例](../field-data/contention/)与 [P2b 示例](../field-data/p2b/)是脚本轨迹，不入任何分母。训练只允许来自开发来源（Tarigan）、通过两层筛选且与留出精确交集为零的回合；留出来源的成功与失败一律不入训练，公开后它们不再具备留出身份。

默认全程本地。用户新材料应先确认使用权限，清除个人名、工厂标识、设备账号、商业价格和其他敏感信息。无声明的输入自动按私有处理。来源声明、订单键、文件名、单元格文本和模型输出都可能含敏感内容，导出前仍需逐项人工复核。正则过滤只能发现部分常见路径及密钥形态，不提供隐私保证。
