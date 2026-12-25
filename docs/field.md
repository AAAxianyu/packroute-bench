# 退单工作流与操作合同

以下命令从发行包根目录执行。已有核心 Python 环境可将命令开头的 packroute 换成 PYTHONPATH=src python -m packroute_bench。路径有空格时使用双引号。每一步都写入新目录。旧目录可以被检查，禁止原地覆盖。示例使用相对路径，不会自动读取账号、访问网络或上传材料。

## 1　收到一份坏表

只用原工作簿和实际交接表，直接按基础场景复核。无需模型、参考排程或故障清单。与六表匹配的样例可以直接执行。

~~~sh
packroute field diagnose examples/lake examples/returned.csv work/check-before
packroute field diagnose examples/lake examples/corrected.csv work/check-after
~~~

查看 work/check-before/report.html。退回件有 43 行，少一行、一个工时短了 1 tick、一个工艺代码不符。修订件有 44 行，通过现有约束。两份样例均来自 Lake 合成表，按绑定的工序位置人工改动，便于检查准确性。诊断命令不会自动纠正输入或修改工作簿。用自己的材料时请把这两条命令的前三个路径依次替换为六表目录、实际 CSV 以及新的本地输出目录。

- CSV 用 UTF-8，可有 BOM。列名 order、position、process、machine、start、end 各一次，次序不限。行标识为订单号和从 1 起的路线位置。开始和结束都是距首个入单日 00:00 的整数 tick，1 分钟为 1,200 tick。日期和机器映射见[六表合同](contracts.md)。
- 总大小至多 8 MiB，至多 6,000 行。结构异常如列缺失、多列、空行、引号不闭合、编码不符会中止并返回 2。数字仅接受至多 16 位 ASCII 数字，超范围或错误值保留在送评行中并判错。检查真实行，不剔除重复。CSV 行号含表头，多行字段按起始物理行号定位。
- 正常生成诊断时进程返回 0。业务结果读取 JSON 中的 feasible。分项检查可能对同一条记录分别报错，例如重复会同时影响唯一性和覆盖。违规总数完整保留。至多 256 条明细，超出数量在 omitted。重复位置最多列 32 个行号，完整数据保存在 rows。纠正重行后请再次核验时间冲突和相邻工序。
- report.html 给出规则、坐标、建议和原记录，diagnosis.json 保存来源哈希、解析配置、关联行、校验细目及机器判定，candidate.json 是同批数据按字段类型转换后的候选，manifest.json 记录三个文件的字节摘要。请另存原始 CSV，用 input_sha256 核对它。所有诊断均为私有。即便源工作簿公开，交接表也可能含私密信息。
- 本命令直接从六表生成基础规则，按源数据核对时间、工艺、设备、顺序、冲突和漏项。若处理含冻结区的动态事件，请使用已建事件任务与原有 score。只有通过校验的交接表才能作为下节的历史输入。

## 2　让自有材料成为可重放任务

最短路径用默认私有配置把工作簿转成任务，生成模拟退单并由明确标注的可解脚本处理。输出目录含 intake、case、可重置 work、run 和 report.html。脚本读取标准计划，仅证明可解，训练资格恒为否。

~~~sh
packroute field demo examples/lake work/demo --plan examples/corrected.csv
~~~

分步运行便于检查映射、保留候选以及切换事件。

~~~sh
mkdir -p "work/我的六表"
cp examples/lake/*.xlsx "work/我的六表/"
packroute field preflight "work/我的六表"
packroute field intake "work/我的六表" work/input
packroute field create work/input/task work/case --plan examples/corrected.csv --case mixed --seed 17
packroute field reset work/case work/desk
packroute field reset work/case work/desk
packroute field run work/case work/run --control reachable
packroute field replay work/case work/run
packroute field review work/case work/run work/review.html
~~~

预检输出有效工单、工序、机器、选中表、来源声明与继承配置。预检时的 declaration 描述输入，自带声明不授予本次导入公开权。默认导入仅继承目录 source.json 中的 columns、groups、authority，并替换为私有授权。人工核对米、分钟、民用日期、工艺与设备组、权威工作表、许可。模板见 [private-source.json](../configs/private-source.json)。例如把 {"order":{"Running Meter":"米数"}} 放进模板的 columns，中文表头将映射到原字段。显式指定 --source 后才采用完整声明。复制示例后改动原件却继承其公开身份会被拒绝。主动声明新来源也需人工核对。诊断入口始终私有。

create 还接受任意兼容任务目录和该任务下合法的版本 1 JSON 计划。省略 --plan 时由编译器提供第一份参考，已验证的替代排程同样可用。受控场景以内部任务编号、注入种子、类别和行键的 SHA-256 稳定选行，跨订单选择，排除已开始的冻结行。来源或解析配置改变后编号也会改变。

| 事件 | 有意改变的事实 |
|---|---|
| clean | 未受损，初查通过后可提交 |
| duration | 一道工序的结束时刻提前 1 tick |
| process | 一道工序误记工艺码 |
| missing | 两个不同订单各漏掉末道工序 |
| mixed | 三个不同订单，分别漏末行、提前 1 tick、工艺误记 |

单量不足时可用 --event 给定至多四个不重复的可动位置，含中间工序。每项由 order、position、kind 三个字段组成。可执行的[事件](../configs/missing-p2b.json)从历史模型交接件中删去 13 号单的二次覆膜。原稿之外，模型仅能获取工作表公开信息。故障清单、初始合法计划、参考动作和独立评分只供评测端使用。每次 reset 新建一代，含公开事实与退单草稿，先前代不删除。run 根据同一封存 case 重新初始化独立内存工作区，不会读取用户改动过的复位目录。

~~~sh
packroute field create evidence/tasks/tarigan-base work/p2b --plan evidence/runs/tarigan-base-A-17/submission.json --event configs/missing-p2b.json
packroute field run work/p2b work/p2b-run --script configs/field-control.json
packroute field review work/p2b work/p2b-run work/p2b.html
~~~

## 3　用真实模型运行

推理需要已在本机准备并核对的 Apple Silicon MLX 环境、[独立依赖锁](../requirements-mlx.lock)及[文件摘要](../src/packroute_bench/model-files.json)匹配的目录。使用 mlx-community/Qwen3-4B-Instruct-2507-4bit 修订 50d427756c6b1b2fe0c0a10f67fbda1fc8e82c1b，mlx-lm 0.32.2。目录和权重不随包提供。禁止自动下载、代理绕行或回退境外来源。后续大文件仅在确认国内 Wi-Fi 直连并核对实际地址为魔搭国内站后单独准备。无法确认则暂停该下载。

~~~sh
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
packroute field run work/case work/model --arm B --seed 17 --model "$MODEL_DIR" > work/model-receipt.json
SEAL=$(python -c 'import json; print(json.load(open("work/model-receipt.json"))["seal"])')
packroute field replay work/case work/model --anchor "$SEAL"
packroute field review work/case work/model work/model.html --anchor "$SEAL"
~~~

封签要在生成后单独保管。对同一目录现取同一文件摘要只能排查意外损坏。无锚点仍可复算，但不会授予样本资格。单条运行没有来源划分，不进入训练。CPU 核验不加载模型，不验证生成内容的作者身份。

### 可见事实与动作

- 每次请求恰有 system 和 user 两条消息。system 为[固定合同](../src/packroute_bench/field_prompt.txt)。user 包含剩余轮数、生成额度、版本、近期动作和当前可见诊断。最多携带最近两条动作概要，预算不足时缩短到一条或零条。输入上限 4,096 token，单次响应至多 160，生成总计至多 2,560，最长 16 步、180 秒软限制。温度 0.35，top_p 为 0.9。对相同系统提示的精确 token 前缀预填一次，每轮独立复制。输入总量按完整请求计，uncached_prompt 单列扣除公共前缀后的估算，不含一次预填。
- check 根据当前草稿、工单和机器约束计算问题数量，最多呈现前 12 个位置。inspect 精确指定一个 order、position，可见记录、源单元格、设备时长与 actual、expected。缺行显示各合格设备的首个可用开工时刻，空值表示未找到空档。工时期望结束是已记录开始加公开时长。模型选位置、修改方式、设备、是否传值和复核顺序，工具承担诊断与局部算术。
- edit 只操作指定位置。同名可选参数 label、end 可显式给工艺或绝对结束时刻，省略时使用公开规则。合法但错误的值原样落地。insert 必须选择机器，省略 start 时仅在指定设备找首个可行间隙，显式给值时不会替用户挪动其他行。move 可重新分配已补入的缺行。改动其他已登记记录会被判为旁改或错改。一次修改即更新草稿版本并作废历史调查。
- submit 提交现稿。允许过早提交，也会记录被拒、无效 JSON 和重复读取。提交与合格独立。无提交的终局草稿也会被评分。业务可行要求通过基础合同，完整交付还要求检查、对每次写入在同版本先查到位置再调查、命中全部故障、无旁改与错改、最后一次修改后复核无冲突、正式提交。未受损时不得写入。用其他合法时间补回缺行可以通过。恢复被误改的无关行也仍算旁改。
- 终局命中根据实际工件和写入历史计，错误工时和工艺只能更正对应字段。错值后纠正、无效调用或原地重复读会使训练筛选失败。每次错误尝试都消耗预算。检查记录支持动作关联分析，不证明模型内部推理方式。

## 4　批次和重新计算

从[清单示例](../configs/field-suite.json)删去不用的项目，以清单所在目录为根指定相对路径。计划文件可省略，task 是版本 1 任务目录。名称以小写字母起始，仅用小写字母、数字和短横线，最长 32。分组只能为 development 或 heldout，分别对应开发和留出。不得使用符号链接、绝对路径或上级目录。为避免手工复制错路径，可用以下命令准备独立批次。公开仓库里用 `field-data/contrast-pilot` 只能复原 Tarigan 一份材料；首轮三份材料的清单要从暂不公开的 `field-data/official` 复原（离线移交包里有）。

~~~sh
python scripts/restore_suite.py field-data/contrast-pilot work/materials
packroute field prepare work/materials/suite.json work/batch > work/setup.json
ANCHOR=$(python -c 'import json;print(json.load(open("work/setup.json"))["protocol"])')
packroute field summary work/batch
packroute field batch work/batch --model "$MODEL_DIR" --anchor "$ANCHOR"
packroute field verify work/batch --anchor "$ANCHOR"
packroute field export work/batch work/export --anchor "$ANCHOR"
packroute field verify work/batch --dataset work/export --anchor "$ANCHOR"
packroute field report work/batch work/field.html --anchor "$ANCHOR"
~~~

prepare 会测定 3 类脚本对照，模型只由 batch 启动。中断后原命令仅继续未开始项，已封签项目先重放，已开始却未封签的目录阻止重抽。环境故障记录在独立中断文件，不在分母外隐藏。summary 可在运行中报告缺失，verify 与 export 要求全部落回执。export 拒绝任何含私有来源的批次。[导出合同](dataset.md)说明训练候选和失败证据的边界。

### 附加视图对照

另用 field contrast prepare、batch、verify、summary、report、replay，目录与主矩阵分开。材料清单与以上形式相同，所有正式来源需为 heldout。故障种子 29，推理种子 107 和 149，B 原样，C 仅把 inspect 已呈现的字段复述为简短英文。每一步同时记录字段原文 original 与实际请求 request。复用完全相同的提示、工具和承诺判据，独立模块与核心一并锁定。不生成训练数据。--pilot 只用于开发来源的两个 C 小试。批次生成和重放示例见[观察实验](observation.md)。
