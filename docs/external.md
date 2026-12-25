# 把本地 Agent 接入退单任务

只需要 CPU 和已安装的核心依赖。在解压目录执行下面的命令。先用示例客户端处理 Lake 合成工作簿。客户端只解读每轮的公开消息。工作区、源表和独立判定留在服务端进程。

~~~sh
packroute field intake examples/lake work/local
packroute field create work/local/task work/issue --plan examples/corrected.csv --case mixed
python scripts/local_agent.py work/issue work/client --bad-first > work/client.json
SEAL=$(python -c 'import json; print(json.load(open("work/client.json"))["anchor"])')
packroute field verify-interact work/issue work/client --anchor "$SEAL"
packroute field review work/issue work/client/run work/client.html
~~~

--bad-first 用于故意发送首条非法 JSON。原文及拒绝记录均被保留。删去该参数可运行正常路径，换新输出目录后再试。该策略读到位置后调查，依据字段选择修改模式，缺行时取可用设备中最早的起点。对复杂的设备相互依赖和多个连续缺失没有求解保证。它是可读、可替换的确定性策略，用于连接测试。

## 输入输出顺序

~~~sh
packroute field interact work/issue work/interactive --arm B --rounds 16
~~~

1. stdout 每行一个 JSON 对象，首条 type 为 observation，另有外部来源标记 origin、从 1 起始的 seq 以及当前公开 messages 数组。messages 的第一条为系统合同，第二条为当前用户观测。取第二条 content 的首行解码为 JSON。错误通过下一轮 history 出现。备选 A 与 B 仅在诊断字段编码不同。
2. 向 stdin 写入一行未经包装的动作原文，例如 {"tool":"check"}，立即刷新。可以使用[示例客户端](../scripts/local_agent.py)的 main 作为传输层，替换 choose(messages) 接入自己的本地规则或模型。命令行不会解释传来的 Python、程序路径、网址或插件。
3. UTF-8 文本，使用换行分帧，单次上限 65,536 个字符。超过 2,048 字符的动作会保留整行，在脚本重放层截断为长度错误并耗费一步。无效输入和不合规动作同样计步。最多 16 步，提交后立即停止。已产生操作后提前 EOF 会形成 script_end。首答前即断开或超过传输上限会保留现场并退出 2。
4. 最后一行 type 为 terminal，含完整交付、业务可行、命中、无效步骤、脚本封签 seal 与会话索引摘要 anchor。请独立保存 anchor。其余标准错误不属于协议。客户端应读取到终止或进程关闭。

## 可验证范围

exchange.jsonl 记录每条公开消息和实际输入。external.json 明确标记 external-unverified，训练资格恒为否。run 下是同一原文数组通过 Script 重放的完整动作记录、每步回执、状态版本、修改前后行与独立评分。verify-interact 核对索引、原文、每轮观测、反馈、动作与终局。field review 读取的是脚本复核层。脚本使用零模型 token 计量，沿用公开请求中的额度字段，不核验外部模型身份、采样参数、计算时间或真实 token 消耗。不能把这类轨迹合并到正式模型矩阵。

外部程序与本地文件没有操作系统层面的隔离。客户端示例主动遵守只读当前观测的约定，系统不能阻止同权限程序自行读其他文件。请只运行可信本地客户端，避免在含机密或留出材料的环境运行不受信代码。消息和报告可能包含订单及路径片段，默认在本地保管。
