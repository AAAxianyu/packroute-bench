"""Standalone, escaped evidence viewer. It never invokes a tool or writes a product record."""

from pathlib import Path

from .common import canonical, load, require, safe, same, write
from .field_case import FORMAT, open_case
from .field_data import dataset
from .field_policy import source_policy
from .field_trace import replay


def compact(case):
    data = case["data"]
    return dict(
        manifest=case["manifest"],
        source=data["audit"]["source"],
        private=not source_policy(data["audit"])["eligible_source"],
        spec=case["spec"],
        event=case["event"],
        clean=case["clean"]["rows"],
        draft=case["draft"],
        initial=case["initial"],
        orders=case["facts"]["orders"],
        frozen=case["facts"]["frozen"],
        scope=case["calibration"]["scope"],
    )


def entry(name, meta, result):
    return dict(
        id=name,
        meta=meta,
        score=result["score"],
        gate=result["gate"],
        receipt=result["receipt"],
        header=result["header"],
        events=result["events"],
        rows=result["state"]["rows"],
    )


def save_page(path, cases, runs, summary=None, counts=None, legacy=False, contrast=False, related=False):
    payload = dict(
        cases=cases,
        runs=runs,
        summary=summary,
        counts=counts,
        legacy=legacy,
        contrast=contrast,
        related=related or legacy,
        private=any(c["private"] for c in cases.values()),
        heldout=any(r["meta"].get("split") == "heldout" for r in runs),
    )
    tpl = Path(__file__).with_name("field_report.html").read_text(encoding="utf-8")
    raw = canonical(payload).replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    write(path, tpl.replace("__PACKROUTE_FIELD__", raw))
    return dict(
        version=FORMAT, verified=True, local_only=payload["private"], runs=len(runs), html=Path(path).name
    )


def single(case, result, html):
    header = result["header"]
    row = dict(
        source="local",
        case="local",
        kind=case["spec"].get("kind", "custom"),
        split=header["split"],
        arm=header["arm"],
        seed=header["seed"],
        control=None if header["driver"]["kind"] == "model" else "script",
    )
    return save_page(html, {"local": compact(case)}, [entry("local", row, result)])


def render(html, bundle, summary, example=None, legacy=False):
    cases = {k: compact(c) for k, c in bundle["cases"].items()}
    runs = [entry(meta["slot"], meta, bundle["models"][meta["slot"]]) for meta in bundle["protocol"]["plan"]]
    for name, r in bundle["controls"].items():
        case, ctrl = name.rsplit("-", 1)
        src, kind = case.rsplit("-", 1)
        meta = dict(
            source=src,
            case=case,
            kind=kind,
            split=bundle["protocol"]["sources"][src]["split"],
            arm="A",
            seed=r["header"]["seed"],
            control=ctrl,
        )
        runs.append(entry(name, meta, r))
    if example:
        path = safe(example)
        case = open_case(path / "case")
        ticket = load(path / "receipt.json")
        record = replay(case, path / "run", ticket["seal"])
        same(record["receipt"], ticket, "additional script")
        require(ticket["driver"] == "script", "additional example must be a script")
        cases["example"] = compact(case)
        runs.append(
            entry(
                "example",
                dict(
                    case="example",
                    source="example",
                    kind="custom",
                    control="example",
                    split="unassigned",
                    arm=ticket["arm"],
                    seed=ticket["seed"],
                ),
                record,
            )
        )
    counts = None
    if not any(c["private"] for c in cases.values()):
        counts = dataset(bundle, summary)["index.json"]["counts"]
    return save_page(html, cases, runs, summary, counts, legacy)
