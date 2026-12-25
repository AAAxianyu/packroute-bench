"""Command line for local evaluation and offline reproduction."""

import argparse
import platform
import sys
from importlib import metadata
from pathlib import Path

from . import __version__
from .bundle import SCENARIOS, audit, build, expand, facts, open_task, reset, sample
from .common import Fault, canonical, fresh, load, save
from .judge import evaluate


def parser():
    p = argparse.ArgumentParser(prog="packroute", description="工作簿审计、Agent 排产与离线核验")
    p.add_argument("--version", action="version", version=__version__)
    commands = p.add_subparsers(dest="cmd", required=True)

    def add(name, text, args=""):
        cmd = commands.add_parser(name, description=text, help=text)
        for arg in args.split():
            cmd.add_argument(arg, type=Path, metavar=arg.upper())
        return cmd

    add("doctor", "显示 Python 与可选推理环境")
    for name in ("audit", "build"):
        cmd = add(
            name,
            "审计六张表" if name == "audit" else "生成含双参考和校准的任务",
            "input" if name == "audit" else "input out",
        )
        cmd.add_argument("--source", type=Path, help="来源与字段映射 JSON")
        if name == "build":
            cmd.add_argument("--scenario", choices=SCENARIOS, default="base")
        else:
            cmd.add_argument("--out", type=Path, help="保存全量审计 JSON")
    add("reset", "建立新一代工作区并保留历史", "task work")
    add("reference", "重新证明两份排程可行", "task").add_argument("--out", type=Path)
    add("sample", "导出受控错例及预期判据", "task out")
    add("score", "独立核验一个候选文件", "task candidate")
    cmd = add("run", "用本地模型或显式动作数组执行一次", "task run")
    source = cmd.add_mutually_exclusive_group(required=True)
    source.add_argument("--model", type=Path)
    source.add_argument("--script", type=Path)
    cmd.add_argument("--group", choices="AB", default="A")
    cmd.add_argument("--seed", type=int, default=17)
    cmd.add_argument("--rounds", type=int, default=16)
    for name, description in [("replay", "离线重放并重评分"), ("export", "核验后导出单次记录")]:
        cmd = add(name, description, "task run" if name == "replay" else "task run out")
        cmd.add_argument("--anchor", help="外部已知的 seal.json 文件摘要")
    for name, description in [
        ("report", "生成离线 HTML"),
        ("verify", "重放整套证据并验证汇总"),
        ("summarize", "从证据重建统计"),
    ]:
        cmd = add(name, description, "evidence out" if name == "report" else "evidence")
        cmd.add_argument("--quick", action="store_true")
    cmd = add("baseline", "准备或执行固定实验矩阵", "examples out")
    cmd.add_argument("--model", type=Path)
    cmd.add_argument("--quick", action="store_true")
    add("resume", "仅执行未开始的计划，不覆盖既有尝试", "evidence").add_argument(
        "--model", type=Path, required=True
    )
    add("chain", "新建并执行三段连续交接", "input out").add_argument("--model", type=Path, required=True)
    add("repair", "执行独立的模型故障定位", "evidence out").add_argument("--model", type=Path, required=True)
    add("verify-repair", "从真实旧表重新注入故障并重放处置", "evidence out")
    add("verify-chain", "按前序提交重建三段任务", "evidence")
    add("review", "为单个运行生成离线报告", "task run out")
    add("demo", "从空目录建立离线演示并复核", "evidence out")
    add("mk01", "检查独立下载的 mk01 文件", "input")
    add("check-release", "核对发行目录 SHA-256", "input").add_argument("--anchor")
    from .field_cli import register

    register(commands)
    return p


def doctor():
    env = {}
    for name in ("openpyxl", "defusedxml", "et-xmlfile", "mlx-lm", "mlx"):
        try:
            env[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            env[name] = None
    return dict(
        version=__version__,
        python=platform.python_version(),
        os=platform.system(),
        machine=platform.machine(),
        dependencies=env,
        default_mode="offline",
    )


def execute(x):
    cmd = x.cmd
    from .field_policy import validate_source

    if cmd == "field":
        from .field_cli import dispatch as field

        return field(x)
    if cmd == "doctor":
        return doctor()
    if cmd == "audit":
        a = audit(x.input, x.source)
        validate_source(a)
        summary = facts(a, expand(a))
        if x.out:
            save(x.out, a)
        return dict(
            version=1,
            **summary,
            source=a["source"],
            files=a["files"],
            sheets=[{k: v for k, v in s.items() if k != "points"} for s in a["sheets"]],
        )
    if cmd == "build":
        validate_source(audit(x.input, x.source))
        data = build(x.input, x.out, x.scenario, x.source)
        return dict(
            version=1, id=data["task"]["id"], **data["task"]["summary"], calibrated=len(data["calibration"])
        )
    if hasattr(x, "task"):
        data = open_task(x.task)
        if cmd == "reset":
            return reset(data, x.work)
        if cmd == "reference":
            if x.out:
                out = fresh(x.out)
                for k in ("reference", "alternative", "reference_scores", "counterfactual"):
                    save(out / f"{k}.json", data[k])
            return data["reference_scores"]
        if cmd == "sample":
            return sample(data, x.out)
        if cmd == "score":
            try:
                obj = load(x.candidate)
            except (OSError, Fault) as exc:
                return dict(
                    version=1,
                    task_id=data["task"]["id"],
                    passed=0,
                    level="failed",
                    feasible=False,
                    cause="unreadable_candidate",
                    evidence=[str(exc)],
                    export_eligible=False,
                )
            return evaluate(data["task"], data["audit"], obj)
        from .trace import export, replay, run

        if cmd == "review":
            from .report import single

            return single(data, x.run, x.out)
        if cmd == "run":
            from .engine import LocalModel, Script

            driver = LocalModel(x.model) if x.model else Script(load(x.script))
            return run(data, x.run, driver, x.group, x.seed, x.rounds)
        if cmd == "replay":
            return replay(data, x.run, x.anchor)
        if cmd == "export":
            validate_source(data["audit"])
            return export(data, x.run, x.out, x.anchor)
    if cmd in ("repair", "verify-repair"):
        from .repair import process

        return process(x.evidence, x.out, getattr(x, "model", None))
    if cmd == "mk01":
        from .bridge import mk01

        return mk01(x.input)
    if cmd == "check-release":
        from .release import check

        return check(x.input, x.anchor)
    from .matrix import dispatch

    return dispatch(x)


def main():
    x = parser().parse_args()
    try:
        result = execute(x)
        print(canonical(result))
        return int(x.cmd == "score" and not result["passed"])
    except (Fault, OSError, KeyError, TypeError, ValueError, IndexError, ImportError, RuntimeError) as exc:
        print(
            canonical(
                dict(version=1, error=getattr(exc, "kind", "environment"), message=str(exc), command=x.cmd)
            ),
            file=sys.stderr,
        )
        return 2
