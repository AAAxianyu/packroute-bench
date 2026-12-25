# PackRoute Bench

把六张包装排产工作表编译成可复位的 Agent 任务。模型通过受限工具排程、读取事件和提交，独立判定器从原表复算每道工序。**本地发行候选 1.0.0**，未对外发布。

[打开离线报告](evidence/derived/report.html) · [结果与失败分析](docs/results.md) · [输入与评分合同](docs/contracts.md) · [数据卡](docs/data-card.md) · [适配说明](docs/integration.md) · [发行准备](docs/release.md)

| 目的 | 从这里开始 |
|---|---|
| 评委复核 13 号单 | 在报告切换到“评分校准 → 缺少工序”。可见产品 18、路线 4 的第三步 P2b 和原始坐标，再切换到两份合法排程 |
| 开发者换料 | 复制 [Lake 工作簿](examples/lake)，更新来源声明和订单，执行下文 audit、build、run、replay |
| 研究者比较模型行为 | 查看[逐次结果](evidence/derived/summary.json)、[去重索引](evidence/derived/positive-index.json)，再用 verify 从原始日志重建分母 |

**结果边界**　同一模型的 108 次正式尝试全部可行，54 对中有 50 对排程逐行相同。B 组多用 10,776 个输入 token，质量 1 对更好、3 对更差。按任务和排程去重只剩 20 份，精确动作序列仅 6 种。独立的三段生产交接通过，另一次局部返修耗尽 16 轮，处置正确 0/2。批次工具承担排程计算，成功率不能代表独立工业诊断水平。真实来源仅 Tarigan V1，另有一个自编样例族。

## 无模型看结果

直接用浏览器打开 `evidence/derived/report.html`，无需服务或联网。所有图表使用内嵌数据。查看具体证据时选择工作簿、场景、观察条件和尝试，点击工序条，再点“查看动作”。“补充实验”保留连续交接、局部返修和单轮压力三种记录。

以下命令从解压后的产品根目录执行。CPU 环境需 Python 3.11+。实测 macOS arm64 上的 Python 3.12.14，另有 Python 3.14.6 独立 CPU 复核。在已有锁定依赖的环境可直接运行 `PYTHONPATH=src python -m packroute_bench --help`。新环境设 `WHEELS` 为已有的本地依赖 wheel 目录。所有安装示例均禁用在线索引。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --no-index --find-links "$WHEELS" -r requirements.lock
python -m pip install --no-index --no-build-isolation --no-deps .
packroute doctor
packroute demo evidence work/demo
packroute verify evidence --quick
```

demo 在新目录重建基础任务、复位两次、生成受控错例、重放固定 12 条并导出 HTML 和 JSONL。快检是正式 108 次中的子集。每个输出路径应为空目录或新路径，避免覆盖已有记录。即使模型和网络均不可用，已有证据也能从头复算。

```sh
packroute replay evidence/tasks/tarigan-base evidence/runs/tarigan-base-A-17
packroute verify-chain evidence/extra/chain
packroute verify-repair evidence evidence/extra/repair
packroute replay evidence/tasks/tarigan-base evidence/extra/stress
packroute report evidence work/report
```

replay 成功表示记录一致。核验一条真实失败也可返回 0，业务结论看 passed 和 level。score 对业务失败返回 1，材料、环境或完整性错误返回 2 并写标准错误。每个命令均支持 --help。

## 换一份工作簿

```sh
mkdir -p work
cp -R examples/lake work/input
packroute audit work/input --out work/audit.json
packroute build work/input work/base --scenario base
packroute reset work/base work/state
packroute reset work/base work/state
packroute reference work/base --out work/refs
packroute sample work/base work/cases
packroute score work/base work/refs/alternative.json
packroute run work/base work/script --script configs/script.json
packroute replay work/base work/script
packroute review work/base work/script work/view
```

该示例是诊断脚本，可核对端到端接口。若只有 1 或 2 个订单，按实际批次数提供脚本。停机和插单用 `--scenario outage` 或 `--scenario rush` 生成新包，事件脚本见 [notice.json](configs/notice.json)。在真实换料时先改 work/input/source.json 的作者、许可、来源、版本和改动。未确认可公开的输入请标 public 为 false，或省略声明后只在本地处理。单独指定声明用 --source FILE。

标题行、列名映射、主键和单位限制见[接入合同](docs/contracts.md)。原件 4-Width.xlsx 内有五张副本。只更改另一个订单文件会触发冲突，应使用单表模板或显式 authority。若出现公式或日期错误，按反馈坐标将公式转为值并核对日历差。若提示 no eligible P1 machine，检查产品颜色和设备映射。若任务摘要错误，请核对该提交真正来自哪一版输入，禁止直接替换任务号来绕开核验。

## 重跑模型

推理独立于 CPU 安装。使用已准备的本地 MLX 环境或以独立虚拟环境和本地 wheels 安装 [requirements-mlx.lock](requirements-mlx.lock)。`MODEL_DIR` 指向已存在的 Qwen3-4B-Instruct-2507-4bit 目录。使用前校验 [全部模型文件摘要](src/packroute_bench/model-files.json)，修订和解码详见[实跑合同](docs/results.md)。权重不随包提供。命令不会下载模型，找不到精确版本时停止推理。复用本地缓存优先。今后如确需大文件，只可在核实国内 Wi-Fi 直连及魔搭国内站实际地址后单独准备，无法确认就暂停该项，不回退至其他站点。

```sh
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
packroute run work/base work/model --model "$MODEL_DIR" --group B --seed 17
packroute baseline examples work/paired --model "$MODEL_DIR"
packroute chain examples/tarigan work/chain --model "$MODEL_DIR"
packroute repair evidence work/repair --model "$MODEL_DIR"
```

baseline 加 --quick 可新跑 12 次。省略 --model 仅预先构建和校准，随后可运行 `packroute resume work/paired --model "$MODEL_DIR"`。resume 只跳过已封签且重放通过的槽位，遇到未封闭记录会停止，保留现场。用 `packroute summarize work/paired` 检查实际分母。复跑会产生新运行号和可能不同的回答，不改写这里公布的尝试。chain 每段重置模型上下文，仅传递验过的业务提交，前段失败即止。repair 是额外的已知任务复现，不纳入矩阵。

## 核验发行包

```sh
packroute check-release .
packroute verify evidence
python -m unittest discover -s tests -v
```

也可在安装核心依赖后用 `sh scripts/offline.sh` 一次完成。对照独立保存的 SHA256.json 文件摘要时加 `--anchor "$INDEX_SHA"`。完整发行包包含源码、原件、脚本、测试、离线报告和所有正式证据。仅安装代码 wheel 时，样例与证据请仍从配套 ZIP 读取。独立构建、许可和公开前门禁见[发行说明](docs/release.md)。

## 扩展适配

[扩展文档](docs/integration.md)给出 DataFlow 1.0.13 的真实文件接入、单条可信导出、独立 mk01 工序图检查和接入限制。核心不要求上游训练框架，工具和观察的稳定边界为 UTF-8 JSON / JSONL。版本和材料引用见 [CITATION.cff](CITATION.cff)、[NOTICE](NOTICE) 与 [LICENSE](LICENSE)。
