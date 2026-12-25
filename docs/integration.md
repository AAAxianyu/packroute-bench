# 读写适配与扩展

## 独立数据导出

先从发行包外核对可信的 SHA256.json 摘要。举例取出首条正式记录的封签，核验后重新生成一条公开候选记录。

```sh
packroute check-release . --anchor "$INDEX_SHA"
SEAL=$(python -c 'import json; print(json.load(open("evidence/receipts/tarigan-base-A-17.json"))["seal"])')
packroute export evidence/tasks/tarigan-base evidence/runs/tarigan-base-A-17 work/export --anchor "$SEAL"
```

export 默认拒绝无锚点的正例。实际模型提交必须通过独立重算。脚本、参考、私有来源和损坏记录无法进入正例。工具能复现的失败轨迹可单独存储。脚本若先自行重写所有摘要再传入，不能构成外部信任。完整性与作者身份需要分别验证。

## DataFlow 的最小契约

CPU 核心无需 DataFlow。自定义存储可直接调用 `VerifiedRecords("evidence").run(storage)`。存储通过 read(output_type="dict") 给出记录列表，每条含已登记的 slot。算子从固定 evidence 根目录和白名单推导路径，核对回执、身份、事件和重评分，通过 write(list_of_dict) 输出任务、运行号、业务通过值、导出资格、证据路径和摘要。未知槽位拒绝，无法让模型指定任意路径。

已有上游安装时，在产品根目录运行以下示例。传入的是上游 FileStorage，产物在新的 work/dataflow 目录。

```python
from pathlib import Path
from dataflow.utils.storage import FileStorage
from packroute_bench.bridge import dataflow_operator

Path("work/dataflow").mkdir(parents=True, exist_ok=True)
store = FileStorage(
    first_entry_file_name="configs/dataflow-input.jsonl",
    cache_path="work/dataflow",
    file_name_prefix="packroute",
    cache_type="jsonl",
)
operator = dataflow_operator("evidence")
operator.run(store.step())
print(store.step().read(output_type="dict"))
```

独立实测 OpenDCAI/DataFlow 1.0.13，提交 [3025ae6](https://github.com/OpenDCAI/DataFlow/tree/3025ae6a7928ce08203ad93860d07de69e3ed061)。在 Python 3.12.14、numpy 1.26.4、pandas 2.2.3、colorlog、rich、openpyxl 3.1.5 和 defusedxml 0.7.1 环境，使用原版 OperatorABC 与 FileStorage。三条[输入](../configs/dataflow-input.jsonl)均与证据对应，未知槽位被拒绝。另有本包的轻量契约测试。只覆盖指定本地文件路径，未验证完整训练栈或其他存储，也未申请上游收录。

## 1.1 退单回合的 DataFlow 算子

1.1 的训练候选是“回合”而不是“整条运行”：每条含 system、user、assistant 三条消息、解析后的 label 与全部重复成员，见[数据集](dataset.md)。`packroute_bench.bridge.VerifiedTurns(root, dataset, anchor)` 接受上游存储读出的 id 白名单（`field-data/derived/dataflow-input.jsonl`，每条只有 id），从 `field-data/official` 冷重算全部 60 次与 45 份脚本，再按 `field-data/derived` 的字节重建训练流，只写回白名单内且复核通过的回合。未知 id、路径形态的 id、重复 id、改动槽位均拒绝。导出目录被篡改时 `verify_dataset` 报错。`field-data/official` 和 `field-data/derived` 暂不公开，下面的脚本只能在离线移交包里运行。

```sh
PYTHONPATH=src python scripts/dataflow_field.py work/dataflow-field --anchor 9852c53fc65a02c49727d022a1b68595cd5608bcc52a35581250607579c79e22
```

脚本在已安装 OpenDCAI/DataFlow 1.0.13 的环境运行，用原版 FileStorage 做一次 jsonl 读写往返并与 `training.jsonl` 严格比对，期望读回 8 条。无 DataFlow 时，`tests/test_field_release.py` 以等价的内存存储覆盖同一契约；公开仓库里这组测试因为缺少首轮记录而跳过。B/C 观察实验、外部客户端轨迹、脚本对照与诊断输出都不会出现在该流中。

## 外部 Agent 与本地策略

[外部接入](external.md)定义 `field interact` 的 JSONL 协议；[local_agent.py](../scripts/local_agent.py) 是只读公开消息的确定性参考客户端，`choose(messages)` 可替换为任何本地规则或模型调用。外部轨迹经 `verify-interact` 核验后可用 `field review` 生成单条报告，但始终标为 external-unverified，不参与矩阵与训练。接入方应自行记录模型身份、采样参数与成本，本工具不核验这些信息。

## 不带交期的异源材料

```sh
packroute mk01 "$LOCAL_MK01_JSON"
```

只接受调用者另行授权准备的本地文件。原始版本和许可见[数据卡](data-card.md)。提交 `68e5de6ecf1627425f3e3cbf896341aa053c4846`，文件 SHA-256 为 `95a8bdd3e2d594a19a959e0b427c2b3a84b1c8b78a50a15b9af9dcf4084c3e0a`。已核验 10 作业、6 设备、55 工序、115 选项。作业和设备保留原始从零编号，路线位置从 1 开始，时长为原始单位。due_dates、late、tardiness 均为 null。哈希不一致的 kacem1 不会被误当作 mk01。该入口只检验图转换，没有为异源材料编造交期或套用包装合同。

## 新领域

让读取器先验证来源、主键、单位和外键，再产出订单、保序步骤、前驱、合格机器到时长的映射以及单元格证据。单独定义适用约束和评价向量，缺少的数据显式标为空。新领域应新增独立的材料适配和评分逻辑，沿用运行记录与封签形式。当前可直接执行的领域只有 packaging-v1。更换同格式工作簿无需编辑源码。
