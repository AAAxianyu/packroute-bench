"""Portable CLI for the returned-workbook workflow."""

from pathlib import Path

from .bundle import audit, build, expand, facts
from .common import digest, fresh, load, read, require, safe, save, write
from .engine import Script
from .field_batch import execute, prepare
from .field_case import FORMAT, KINDS, create, open_case, positive_actions, reset_case
from .field_model import FieldModel
from .field_policy import source_policy, validate_source
from .field_trace import lock, replay, run
from .materials import LOCAL, declaration


def register(commands):
    field = commands.add_parser("field", help="1.1 现场退单、返修、配对验证、导出和离线报告")
    sub = field.add_subparsers(dest="op", required=True)

    def add(name, doc, args=""):
        p = sub.add_parser(name, description=doc, help=doc)
        for a in args.split():
            p.add_argument(a, metavar=a.upper(), type=Path)
        return p

    add("lock", "输出本地工具与协议摘要")
    p = add("contention", "查找两道工序争用空档的反例，生成可离线操作的本地页", "task out")
    p.add_argument("--plan", type=Path)
    p = add("verify-contention", "复算难例筛选、两个公开观察脚本和全部分支", "root")
    p.add_argument("--anchor")
    p = add("interact", "从 stdin 接收单行动作，仅通过 stdout 发送公开观测与末次回执", "case out")
    p.add_argument("--arm", choices=("A", "B"), default="B")
    p.add_argument("--rounds", type=int, default=16)
    p = add("verify-interact", "核验本地外部客户端逐行交互与脚本回放", "case out")
    p.add_argument("--anchor", help="独立保存的 index.json 字节摘要")
    extra = sub.add_parser("contrast", help="单独比较相同诊断的 B/C 表达").add_subparsers(
        dest="mode", required=True
    )
    for action, args in [
        ("lock", ""),
        ("prepare", "suite out"),
        ("batch", "root"),
        ("verify", "root"),
        ("summary", "root"),
        ("report", "root html"),
        ("replay", "case run"),
    ]:
        q = extra.add_parser(action)
        for a in args.split():
            q.add_argument(a, metavar=a.upper(), type=Path)
        if action == "report":
            q.add_argument("--link-main", action="store_true", help="链接发行包的首轮报告")
        if action == "prepare":
            q.add_argument("--pilot", action="store_true", help="仅开发材料的小试，单列")
        if action == "batch":
            q.add_argument("--model", type=Path, required=True)
        if action not in ("prepare", "lock"):
            q.add_argument("--anchor", help="协议或单次回放的封签摘要")
        if action == "verify":
            q.add_argument("--summary", type=Path, help="与独立复算的汇总严格比对")
    p = add("diagnose", "从原工作簿独立检查一份已退回的六列 CSV，不需要参考计划", "input csv out")
    p.add_argument("--source", type=Path, help="仅使用解析配置，报告始终私有")
    for name, args, doc in (
        ("preflight", "input", "检查六表兼容性和来源配置"),
        ("intake", "input out", "复制六表为独立任务，默认私有"),
        ("demo", "input out", "一次完成换料、建包、脚本对照、核验和单条报告"),
    ):
        p = add(name, doc, args)
        p.add_argument("--source", type=Path, help="显式来源配置，省略则忽略目录中的公开标记")
        if name == "demo":
            p.add_argument("--case", dest="kind", choices=KINDS, default="mixed")
            p.add_argument("--plan", type=Path)
    p = add("create", "从任务、合法候选和退单事件创建可复位工作区", "task out")
    p.add_argument("--plan", type=Path, help="JSON 候选或六列 CSV，缺省为参考一")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--case", dest="kind", choices=KINDS, default="mixed")
    group.add_argument("--event", type=Path)
    p.add_argument("--seed", type=int, default=17)
    add("reset", "生成只含公开输入与草稿的新工作区", "case out")
    p = add("run", "运行一次模型或动作脚本", "case out")
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--model", type=Path)
    source.add_argument("--script", type=Path)
    source.add_argument("--control", choices=("blind", "reachable"))
    p.add_argument("--arm", choices=("A", "B"), default="A")
    p.add_argument("--seed", type=int, default=17)
    p.add_argument("--rounds", type=int, default=16)
    for name, doc, args in (
        ("replay", "重放实际交互并重评分", "case run"),
        ("review", "单个真实或脚本案例的本地报告", "case run html"),
    ):
        p = add(name, doc, args)
        p.add_argument("--anchor", help="可信 seal.json 字节摘要")
    add("prepare", "预登记来源、任务和不读取观测的脚本", "suite out")
    p = add("batch", "串行执行尚未开始的计划，拒绝重抽", "root")
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--anchor", help="可信 protocol.json 字节摘要")
    for name, doc, args in (
        ("verify", "全量重放及导出验证", "root"),
        ("summary", "已执行与未执行分母", "root"),
        ("export", "输出互斥来源、逐轮标签、去重索引及失败分析", "root out"),
        ("report", "独立本地报告，含可操作的工作表实验", "root html"),
    ):
        p = add(name, doc, args)
        p.add_argument("--anchor", help="可信 protocol.json 字节摘要")
        if name == "report":
            p.add_argument("--example", type=Path, help="额外可复算的独立脚本示例目录")
            p.add_argument("--legacy", action="store_true", help="添加同级发行结构中的历史报告入口")
        if name == "verify":
            p.add_argument("--dataset", type=Path, help="按字节复核指定导出目录")


def intake_options(src, source=None):
    if source:
        return declaration(load(source))
    implicit = safe(src) / "source.json"
    config = declaration(load(implicit)) if implicit.exists() else {}
    return {**LOCAL, **{k: config[k] for k in ("columns", "groups", "authority") if k in config}}


def intake(src, out, source=None):
    config = intake_options(src, source)
    root = fresh(out)
    xlsx = fresh(root / "workbooks")
    for f in sorted(safe(src).iterdir()):
        if f.suffix.lower() in (".xlsx", ".xlsm", ".xls"):
            write(xlsx / f.name, read(f, 4 << 20))
    save(xlsx / "source.json", config)
    a = audit(xlsx)
    status = validate_source(a)
    data = build(xlsx, root / "task")
    return dict(
        version=FORMAT,
        task="task",
        id=data["task"]["id"],
        summary=data["task"]["summary"],
        source=status,
        manual="显式使用 --source 授权配置"
        if source
        else "默认私有。仅复制工作簿和解析所需配置，忽略原目录中的授权。",
        retained=sorted(config.keys() - LOCAL.keys()),
    )


def dispatch(x):
    op = x.op
    if op in ("contention", "verify-contention"):
        from .field_contention import generate, verify

        return generate(x.task, x.out, x.plan) if op == "contention" else verify(x.root, x.anchor)
    if op in ("interact", "verify-interact"):
        from .field_interact import interaction, verify

        return (
            interaction(x.case, x.out, x.arm, x.rounds)
            if op == "interact"
            else verify(x.case, x.out, x.anchor)
        )
    if op == "contrast":
        return observation(x)
    if op == "diagnose":
        from .field_diagnose import diagnose

        return diagnose(x.input, x.csv, x.out, x.source)
    if op == "lock":
        value = lock()
        return dict(sha256=digest(value), protocol=value)
    if op == "preflight":
        a = audit(x.input, x.source)
        status = source_policy(a)
        if x.source:
            validate_source(a)
        return dict(
            version=FORMAT,
            summary=facts(a, expand(a)),
            declaration=status,
            retained=sorted(intake_options(x.input, x.source).keys() - LOCAL.keys()),
            intake_public=bool(x.source and status["eligible_source"]),
            manual="请核对单位、日期、设备组、权威工作表与授权范围",
            default="field intake 默认仅继承 columns、groups、authority，授权须显式指定 --source",
        )
    if op == "intake":
        return intake(x.input, x.out, x.source)
    if op == "demo":
        root = fresh(x.out)
        first = intake(x.input, root / "intake", x.source)
        case = create(root / "intake" / "task", root / "case", x.plan, x.kind)
        reset_case(case, root / "work")
        receipt = run(case, root / "run", Script(positive_actions(case)))
        result = replay(case, root / "run", receipt["seal"])
        from .field_report import single

        single(case, result, root / "report.html")
        return dict(
            version=FORMAT, source=first, control=receipt, verified=True, report="report.html", training=False
        )
    if op == "create":
        case = create(x.task, x.out, x.plan, x.kind, x.seed, x.event)
        return dict(
            version=FORMAT,
            id=case["manifest"]["id"],
            initial=case["manifest"]["draft"],
            confirmed_feasible=case["calibration"]["reference"]["feasible"],
            affected=len(case["event"]["edits"]),
            source=source_policy(case["data"]["audit"]),
        )
    if op in ("reset", "run", "review", "replay"):
        case = open_case(x.case)
        if op == "reset":
            return reset_case(case, x.out)
        if op == "run":
            if x.model:
                driver = FieldModel(x.model)
            elif x.script:
                driver = Script(load(x.script))
            else:
                driver = Script(
                    positive_actions(case)
                    if x.control == "reachable"
                    else [{"tool": "check"}, {"tool": "submit"}]
                )
            return run(case, x.out, driver, x.arm, x.seed, rounds=x.rounds)
        result = replay(case, x.run, x.anchor)
        if op == "review":
            from .field_report import single

            return single(case, result, x.html)
        return {k: result[k] for k in ("receipt", "gate", "score")}
    if op == "prepare":
        return prepare(x.suite, x.out)
    if op == "batch":
        return execute(x.root, x.model, x.anchor)
    from .field_data import workflow

    return workflow(x)


def observation(x):
    from . import contrast
    from .common import same
    from .field_data import summarize

    if x.mode == "lock":
        obj = contrast.view_lock()
        return dict(sha256=digest(obj), protocol=obj)
    if x.mode == "prepare":
        return contrast.prepare(x.suite, x.out, x.pilot)
    if x.mode == "replay":
        result = contrast.replay(open_case(x.case), x.run, x.anchor)
        return {k: result[k] for k in ("receipt", "gate", "score")}
    bundle = contrast.batch(x.root, x.anchor, getattr(x, "model", None))
    summary = summarize(bundle, contrast=True)
    if x.mode == "summary":
        return summary
    if x.mode == "report":
        from .field_report import compact, entry, save_page

        cases = {k: compact(c) for k, c in bundle["cases"].items()}
        runs = [entry(m["slot"], m, bundle["models"][m["slot"]]) for m in bundle["protocol"]["plan"]]
        require(not bundle["protocol"]["pilot"], "the pilot only has one arm, use contrast summary")
        return save_page(x.html, cases, runs, summary, contrast=True, related=x.link_main)
    if getattr(x, "summary", None):
        same(load(x.summary), summary, "contrast summary")
    return dict(
        version=contrast.VERSION,
        verified=True,
        protocol=bundle["sha"],
        attempts=len(bundle["models"]),
        pilot=bundle["protocol"]["pilot"],
        totals=summary["totals"],
        training=False,
    )
