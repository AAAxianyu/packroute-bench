# 退单数据集与复核约定

本页描述首轮实验的导出 `field-data/derived` 和它的原始记录 `field-data/official`。这两个目录包含留出材料的运行，暂不公开，完整内容在离线移交包里；下面引用的命令和文件只能在那里使用。导出和核验的命令本身在公开仓库里可用，可以对自己跑出的批次执行。

在发行包根目录直接核验或重新导出。所有命令只读来源目录。写出前需要原材料、任务和完整脚本与模型记录。

~~~sh
P=9852c53fc65a02c49727d022a1b68595cd5608bcc52a35581250607579c79e22
packroute field verify field-data/official --dataset field-data/derived --anchor "$P"
packroute field export field-data/official work/my-data --anchor "$P"
packroute field verify field-data/official --dataset work/my-data --anchor "$P"
~~~

## 两层选择

先对全部 60 次请求序列、生成原文、工具回执、版本、状态、逐项预算、封签、终局文件和独立评分重算。还要复核 45 份脚本、15 个案例的可解性与反例、分组和共享原件。缺少回执、计划漂移、任务换源、未知目录、重复运行号、伪造反馈、截断、导出记录错位均会报错。核验一条真实失败仍算核验成功。

第一层筛轨迹。来源必须显式允许使用、标明 CC BY 4.0 且通过示例指纹检查。私有、未授权、包含明显敏感路径或秘密形态的输入不写入数据流。只要一份来源不合格，整批导出停止。开发与留出依据来源族、规范化六表、文件指纹、任务编号联合阻止跨组别名。内容归一化会忽略表文件名及列顺序。改动事实后刻意声称完全不同的家族仍需人工核对。训练只接受开发来源、已封签的真实模型实跑、完整交付、无无效动作、无原地重复读或错误显式值的轨迹。单条试跑、脚本、外部用户输入和附加视图验证都不进入。

第二层筛回合。按检查后位置、调查、修改、复核的实际时序证明，可以进入训练的动作限于两种。

- inspect 的当前请求有非空待查列表，订单位置确在列表内，后续同版本有与该调查关联的编辑。
- edit 的当前请求有针对这道工序的具体调查事实，内容与有序记录完全一致。

保留所有通过轨迹中 48 个回合的统计，初查、复验与提交只留在交互流。按含角色的完整三条消息规范 JSON 计算 SHA-256，合并原样重复。另按两条输入消息计算 request_id。候选请求或完整消息与任意留出回合完全相同时，记录冲突摘要并阻断进入训练。不按留出得分或成功标签选取。初筛前有 2 种请求和 2 种完整消息与留出重合，按工单条件筛出的 16 回合形成 8 条唯一候选，两个交集均为零，未发现同一请求对应多种回复。精确匹配不能发现所有近重复。

## 输出结构

| 文件 | 行或对象 | 允许用途 |
|---|---|---|
| interactions.jsonl | 60 个真实模型运行，含完整事件、来源、终局行、分项判据与 gate | 审计，还原成功和失败的上下文。包含留出，不做默认训练输入 |
| training.jsonl | 8 条明确调查或修改任务的角色消息，含模型原文、label 和所有重复成员 | 经许可审阅后的监督数据接口小样。不能据此宣称训练效果 |
| failures.jsonl | 24 条未完整交付的诊断，含拒绝细节、行证据、失败原因和命中 | 错误分析，training 固定为 false |
| index.json | 来源声明、槽位、计量、按动作、请求或任务与终局组合的成员索引 | 追查排除原因和重复关系 |
| dataflow-input.jsonl | 每条只有受信训练样本的 id | 上游文件存储的输入白名单 |
| summary.json | 按来源、组、问题、视图和脚本的逐次与配对统计 | 对照分母、成本及失败 |
| manifest.json | 同目录其余文件的字节摘要 | 辅助核对。verify --dataset 另从原实验重算每份字节 |
| official-categories.json（新导出才有） | 官网三类失败归类的派生视图：各类计数、每个未完整槽位的类别、Agent 细分原因 | 对照官方基线要求。不在 manifest 内，verify --dataset 遇到它时按 summary 重算比对；冻结的 derived 目录没有此文件 |

一个可直接读取的样本包含 messages，顺序严格为 system、user、assistant。最后一条 content 保留生成时的原始 JSON 文本。label 为解析后的操作对象。members 每项指定 source、slot、case_id、run_id、step、封签、事件哈希、状态前后摘要和独立工件摘要。对应原件在 field-data/official/runs 下的同名槽位，events.jsonl 从 1 开始计行。by_request 可审查同一输入下的多个输出。by_case_output 根据案例编号与终局排程行分组，by_actions 根据动作数组分组。多个任务最终完全相同也可能源自不同调查。

~~~python
import json
from pathlib import Path

root = Path("field-data/derived")
records = [json.loads(line) for line in (root / "training.jsonl").read_text(encoding="utf-8").splitlines()]
for row in records:
    context = row["messages"][:-1]
    target = row["messages"][-1]["content"]
    assert json.loads(target) == row["label"]
    print(row["id"][:12], row["label"], len(row["members"]))
~~~

真实文件存储接入见[DataFlow 示例](integration.md)。请保留来源和权利说明。发布、外发、训练资格、技术完整性是四个独立判断。要识别整体重写的材料，需从可信渠道获得 SHA256.json 文件摘要，并先运行 packroute check-release . --anchor "$INDEX_SHA"。protocol.json 仅承诺预登记计划与案例，不能独自证明此后记录的模型身份。
