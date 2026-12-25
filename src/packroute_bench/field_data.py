"""Cold verification and corpus materialization. No side effects until an entire export passes."""

from collections import Counter, defaultdict

from .common import canonical, check_index, checksum, digest, fresh, load, loads, require, safe, same, write
from .field_batch import CONTROLS, opened, verify_slot
from .field_case import FORMAT, KINDS
from .field_policy import safe_record, source_policy

MEASURES = (
    "submitted",
    "feasible",
    "complete",
    "hits",
    "targets",
    "untouched",
    "initial_check",
    "investigated",
    "rechecked",
    "invalid",
    "wrong_edits",
    "wrong_values",
    "repeat_reads",
    "edits",
    "explicit_values",
    "repeat_invalid",
    "rejected_edits",
    "steps",
    "prompt_tokens",
    "generation_tokens",
    "uncached_prompt",
    "elapsed_ms",
    "eligible",
    "budget_stop",
)


def collect(root, anchor=None, partial=False):
    root = safe(root)
    sha = checksum(root / "protocol.json")
    if anchor is not None:
        same(sha, anchor, "protocol anchor")
    protocol, cases, controls = opened(root)
    names = {i["slot"] for i in protocol["plan"]}
    runs = {p.name for p in safe(root / "runs").iterdir()}
    tickets = {p.name for p in safe(root / "receipts").iterdir()}
    require(runs <= names and tickets <= {i + ".json" for i in runs}, "unknown or orphaned attempt")
    if not partial:
        require(
            runs == names and len(tickets) == len(runs), "incomplete matrix, use field summary for status"
        )
    records, ids = {}, set()
    for row in protocol["plan"]:
        name = row["slot"]
        if name + ".json" not in tickets:
            continue
        record = verify_slot(root, cases, row)
        rid = record["receipt"]["run_id"]
        require(
            isinstance(rid, str) and len(rid) == 32 and rid not in ids, "duplicate or invalid model run id"
        )
        ids.add(rid)
        records[name] = record
    return dict(protocol=protocol, sha=sha, cases=cases, models=records, controls=controls)


def measures(record):
    score, events = record["score"], record["events"]
    stats = {
        k: score[k]
        for k in (
            "submitted",
            "feasible",
            "complete",
            "hits",
            "targets",
            "untouched",
            "initial_check",
            "investigated",
            "rechecked",
        )
    }
    stats.update(
        {k: len(score[k]) for k in ("invalid", "wrong_edits", "wrong_values", "repeat_reads", "edits")}
    )
    stats.update({k: sum(e[k] for e in events) for k in ("prompt_tokens", "generation_tokens", "elapsed_ms")})
    rejected = [
        digest([e["before"], e["action"] if e["parsed"] else e["response"], e["reply"]])
        for e in events
        if not e["reply"]["ok"]
    ]
    stats["repeat_invalid"] = len(rejected) - len(set(rejected))
    stats["rejected_edits"] = sum(
        1
        for e in events
        if not e["reply"]["ok"] and isinstance(e["action"], dict) and e["action"].get("tool") == "edit"
    )
    seq = [e["action"] if e["parsed"] else {"raw": e["response"]} for e in events]
    return dict(
        **stats,
        eligible=record["gate"]["eligible"],
        steps=len(events),
        explicit_values=sum(e["explicit_value"] for e in score["links"]),
        uncached_prompt=stats["prompt_tokens"]
        - len(events) * record["header"]["driver"].get("public_prefix_tokens", 0),
        budget_stop=score["reason"] in ("timeout", "round_limit", "generation_limit"),
        failures=score["failures"],
        reason=score["reason"],
        action_hash=digest(seq),
        row_hash=digest(record["state"]["rows"]),
        artifact_hash=score["artifact_hash"],
        seal=record["receipt"]["seal"],
        run_id=record["receipt"]["run_id"],
    )


def totals(rows):
    done = [r for r in rows if r["executed"]]
    out = {k: sum(r[k] for r in done) for k in MEASURES}
    reasons = Counter(r["reason"] for r in done)
    failures = Counter(f for r in done for f in r["failures"])
    return dict(
        planned=len(rows),
        executed=len(done),
        missing=len(rows) - len(done),
        unique_actions=len({r["action_hash"] for r in done}),
        unique_case_outputs=len({(r["case"], r["row_hash"]) for r in done}),
        unique_outputs=len({r["row_hash"] for r in done}),
        reasons=dict(reasons),
        failures=dict(failures),
        **out,
    )


def compare(rows, arms):
    first, second = arms
    pairs = defaultdict(dict)
    for r in rows:
        if r["executed"]:
            pairs[(r["case"], r["seed"])][r["arm"]] = r
    items = []
    diff = second + "_minus_" + first + "_"
    for (case, seed), pair in pairs.items():
        if set(pair) != set(arms):
            continue
        a, b = pair[first], pair[second]
        row = dict(
            case=case,
            seed=seed,
            same_actions=a["action_hash"] == b["action_hash"],
            same_rows=a["row_hash"] == b["row_hash"],
            both=a["complete"] and b["complete"],
            neither=not (a["complete"] or b["complete"]),
        )
        row[first + "_only"] = a["complete"] and not b["complete"]
        row[second + "_only"] = b["complete"] and not a["complete"]
        for name in (
            "hits",
            "steps",
            "prompt_tokens",
            "generation_tokens",
            "invalid",
            "repeat_invalid",
            "wrong_values",
            "wrong_edits",
        ):
            row[diff + name] = b[name] - a[name]
        items.append(row)
    counts = {k: sum(x[k] for x in items) for k in (items[0] if items else {}) if k not in ("case", "seed")}
    return dict(pairs=len(items), items=items, **counts)


def summarize(bundle, contrast=False):
    arms = ("B", "C") if contrast else ("A", "B")
    plan = bundle["protocol"]["plan"]
    models, controls = bundle["models"], bundle.get("controls", {})
    rows = [
        dict(
            **s, executed=s["slot"] in models, **(measures(models[s["slot"]]) if s["slot"] in models else {})
        )
        for s in plan
    ]
    scripts = []
    for name, res in controls.items():
        case, label = name.rsplit("-", 1)
        src, kind = case.rsplit("-", 1)
        scripts.append(
            dict(slot=name, case=case, control=label, source=src, kind=kind, executed=True, **measures(res))
        )
    groups = {}
    for field in ("split", "source", "kind", "arm", "case"):
        groups[field] = {
            k: totals([r for r in rows if r[field] == k]) for k in sorted({r[field] for r in rows})
        }
    groups["scope"] = {
        k: totals([r for r in rows if (r["kind"] == "clean") == clean])
        for k, clean in [("clean", True), ("damaged", False)]
    }
    groups["control"] = {c: totals([r for r in scripts if r["control"] == c]) for c in CONTROLS}
    for field in ("split", "kind", "source"):
        groups[field + "_arm"] = {
            k + "-" + arm: totals([r for r in rows if r[field] == k and r["arm"] == arm])
            for k in groups[field]
            for arm in arms
        }
    groups["control_kind"] = {
        c + "-" + k: totals([r for r in scripts if r["control"] == c and r["kind"] == k])
        for c in CONTROLS
        for k in KINDS
    }
    if contrast:
        del groups["control"], groups["control_kind"]
        groups.update(observation_groups(rows, models, arms))
    return dict(
        version=bundle["protocol"]["version"],
        protocol=bundle["sha"],
        lock=digest(bundle["protocol"]["lock"]),
        totals=totals(rows),
        groups=groups,
        paired=compare(rows, arms),
        attempts=rows,
        controls=scripts,
    )


def messages(event):
    return [*event["request"], {"role": "assistant", "content": event["response"]}]


def targeted(event, score):
    """Only observed, location-bound inspect/edit actions participating in an ordered repair."""
    a = event["action"]
    if not event["reply"]["ok"] or a.get("tool") not in ("inspect", "edit"):
        return False
    pair = [a["order"], a["position"]]
    matching = [
        link
        for link in score["links"]
        if link["key"] == pair and link["ordered"] and link[a["tool"]] == event["seq"]
    ]
    if not matching:
        return False
    payload = loads(event["request"][1]["content"].split("\n", 1)[0])
    if a["tool"] == "inspect":
        locs = payload.get("mismatches", [])
        if isinstance(locs, dict):
            return locs["columns"] == ["order", "position"] and pair in locs["rows"]
        return any([r["order"], r["position"]] == pair for r in locs)
    fact = payload.get("inspection")
    return bool(fact and [fact["order"], fact["position"]] == pair and fact == matching[0]["fact"])


def dataset(bundle, summary):
    """Return serializable rows. Private inputs never enter any stream, even as failures."""
    require(not summary["totals"]["missing"], "partial export refused")
    sources = {}
    for name, src in bundle["protocol"]["sources"].items():
        audit = bundle["cases"][name + "-clean"]["data"]["audit"]
        require(
            source_policy(audit)["eligible_source"],
            "private or unlicensed source blocks the entire export",
            "materials",
        )
        sources[name] = dict(**src, attribution=audit["source"], sheets=audit["selected"])
    interactions, failures, training = [], [], {}
    artifacts, policies = defaultdict(list), defaultdict(list)
    heldout, reserved_requests = set(), set()
    qualified, qualified_requests = set(), set()
    eligible_turns = 0
    for slot in bundle["protocol"]["plan"]:
        name = slot["slot"]
        r = bundle["models"][name]
        score = r["score"]
        case = bundle["cases"][slot["case"]]
        require(
            r["gate"]["anchor"] and r["gate"]["verified"] and r["header"]["driver"]["kind"] == "model",
            "unverified sample",
        )
        prov = dict(
            slot=slot,
            case_id=score["case_id"],
            source=slot["source"],
            split=slot["split"],
            task_id=case["manifest"]["task"],
            family=case["manifest"]["family"],
            receipt=r["receipt"],
            gate=r["gate"],
            version=FORMAT,
        )
        sample = dict(
            **prov, header=r["header"], events=r["events"], score=score, final_rows=r["state"]["rows"]
        )
        interactions.append(sample)
        m = measures(r)
        artifacts[digest([score["case_id"], m["row_hash"]])].append(name)
        policies[m["action_hash"]].append(name)
        if not score["complete"]:
            failures.append(
                dict(
                    **prov,
                    training=False,
                    reason=score["reason"],
                    failures=score["failures"],
                    findings=score["business"]["evidence"],
                    hits=score["hit_keys"],
                    links=score["links"],
                    rejected=[
                        {"step": e["seq"], "raw": e["response"], "reply": e["reply"]}
                        for e in r["events"]
                        if not e["reply"]["ok"]
                    ],
                )
            )
        for e in r["events"]:
            body = messages(e)
            uid = digest(body)
            if slot["split"] == "heldout":
                heldout.add(uid)
                reserved_requests.add(digest(e["request"]))
            if not r["gate"]["eligible"]:
                continue
            require(
                slot["split"] == "development" and score["complete"] and e["reply"]["ok"],
                "invalid training gate",
            )
            eligible_turns += 1
            qualified.add(uid)
            ctx = digest(e["request"])
            qualified_requests.add(ctx)
            if not targeted(e, score):
                continue
            train = training.setdefault(
                uid,
                dict(
                    id=uid,
                    request_id=ctx,
                    version=FORMAT,
                    split="development",
                    messages=body,
                    label=e["action"],
                    members=[],
                ),
            )
            train["members"].append(
                dict(
                    slot=name,
                    source=slot["source"],
                    run_id=r["receipt"]["run_id"],
                    seal=r["receipt"]["seal"],
                    step=e["seq"],
                    event=e["hash"],
                    case_id=score["case_id"],
                    artifact=score["artifact_hash"],
                    before=e["before"],
                    after=e["after"],
                )
            )
    candidates = []
    contexts = defaultdict(list)
    blocked = []
    for uid, row in training.items():
        if uid in heldout or row["request_id"] in reserved_requests:
            blocked.append(dict(id=uid, request_id=row["request_id"], reason="heldout_exact_match"))
        else:
            candidates.append(row)
            contexts[row["request_id"]].append(uid)
    counts = dict(
        interactions=len(interactions),
        training_runs=summary["totals"]["eligible"],
        qualified_turns=eligible_turns,
        qualified_unique=len(qualified),
        qualified_message_overlap=len(qualified & heldout),
        qualified_request_overlap=len(qualified_requests & reserved_requests),
        targeted_turns=sum(len(x["members"]) for x in training.values()),
        targeted_unique=len(training),
        blocked_unique=len(blocked),
        targeted_request_overlap=len({x["request_id"] for x in training.values()} & reserved_requests),
        targeted_message_overlap=len(training.keys() & heldout),
        training_turns=sum(len(x["members"]) for x in candidates),
        training_unique=len(candidates),
        failures=len(failures),
        training_message_overlap=len({x["id"] for x in candidates} & heldout),
        training_request_overlap=len(contexts.keys() & reserved_requests),
        multiple_responses=sum(len(v) > 1 for v in contexts.values()),
        case_outputs=len(artifacts),
        actions=len(policies),
    )
    require(
        not counts["training_request_overlap"] and not counts["training_message_overlap"],
        "cross-split duplicate",
    )
    index = dict(
        version=FORMAT,
        counts=counts,
        sources=sources,
        protocol=summary["protocol"],
        by_case_output=dict(artifacts),
        by_actions=dict(policies),
        blocked=blocked,
        by_request=dict(contexts),
        slots={
            r["slot"]["slot"]: dict(
                run_id=r["receipt"]["run_id"],
                seal=r["receipt"]["seal"],
                eligible=r["gate"]["eligible"],
                exclusions=r["gate"]["exclusions"],
            )
            for r in interactions
        },
    )
    result = {
        "interactions.jsonl": interactions,
        "training.jsonl": candidates,
        "failures.jsonl": failures,
        "dataflow-input.jsonl": [{"id": r["id"]} for r in candidates],
        "index.json": index,
        "summary.json": summary,
    }
    for stream in result.values():
        for row in stream if isinstance(stream, list) else [stream]:
            require(
                safe_record(row), "potential private path or secret detected, refusing export", "materials"
            )
    return result


def encoded(streams):
    out = {
        name: (
            "".join(canonical(r) + "\n" for r in value)
            if name.endswith(".jsonl")
            else canonical(value) + "\n"
        ).encode()
        for name, value in streams.items()
    }
    out["manifest.json"] = (
        canonical({name: digest(content) for name, content in out.items()}) + "\n"
    ).encode()
    return out


def verify_dataset(path, streams):
    check_index(path, {name: digest(content) for name, content in encoded(streams).items()}, skip=(CATEGORIES_FILE,))
    extra = safe(path) / CATEGORIES_FILE
    if extra.exists():
        same(load(extra), official_categories(streams["summary.json"]), CATEGORIES_FILE)
    return streams["index.json"]["counts"]

OFFICIAL = ("材料缺失", "环境或评分故障", "Agent 执行错误")
AGENT_FAILURES = ("infeasible", "unrepaired", "missing_investigation", "no_clear_recheck", "round_limit", "wrong_edit")
CATEGORIES_FILE = "official-categories.json"


def official_category(row):
    """Map one executed attempt to the three official failure classes. Complete runs get None."""
    if row["complete"]:
        return None
    if row["reason"] == "environment":
        return OFFICIAL[1]
    return OFFICIAL[2]


def official_categories(summary):
    """Derived view over a summary: official classes per slot and per class, never stored in summary.json.

    Material faults (missing sheets, bad declarations, private sources) stop before any attempt exists,
    so they never appear among executed attempts; the export refuses the whole batch instead. Environment
    faults are sealed interruptions whose close reason is "environment". Everything else that is not a
    complete delivery is an agent execution error, which includes every reason in AGENT_FAILURES.
    """
    rows = [r for r in summary["attempts"] if r["executed"]]
    slots = {r["slot"]: official_category(r) for r in rows}
    counts = {name: sum(1 for v in slots.values() if v == name) for name in OFFICIAL}
    agent_reasons = Counter(f for r in rows if official_category(r) == OFFICIAL[2] for f in r["failures"])
    return dict(
        version=FORMAT,
        protocol=summary["protocol"],
        executed=len(rows),
        complete=sum(1 for r in rows if r["complete"]),
        counts=counts,
        slots={k: v for k, v in slots.items() if v is not None},
        agent_reasons=dict(agent_reasons),
        notes={
            OFFICIAL[0]: "材料缺失在建任务或导出前即被拒绝，不会形成实跑记录；实例见 tests/test_domain.py（B03）与 tests/test_field.py 的坏表、私有来源用例",
            OFFICIAL[1]: "环境故障以 interruption.json 封签、close reason 为 environment；实例见 tests/test_field.py 与 tests/test_interact.py 的中断、EOF 用例（B10）",
            OFFICIAL[2]: "未完整交付且非环境中断的实跑，细分原因见 agent_reasons",
        },
    )


def workflow(x):
    bundle = collect(x.root, x.anchor, partial=x.op == "summary")
    summary = summarize(bundle)
    if x.op == "summary":
        return dict(summary, official_categories=official_categories(summary))
    info = dict(
        version=FORMAT,
        protocol=bundle["sha"],
        verified=True,
        attempts=len(bundle["models"]),
        controls=len(bundle["controls"]),
        cases=len(bundle["cases"]),
        totals=summary["totals"],
    )
    if x.op == "report":
        from .field_report import render

        return render(x.html, bundle, summary, getattr(x, "example", None), getattr(x, "legacy", None))
    if x.op == "export":
        streams = dataset(bundle, summary)
        raw = encoded(streams)
        out = fresh(x.out)
        for name, content in raw.items():
            write(out / name, content)
        write(out / CATEGORIES_FILE, (canonical(official_categories(summary)) + "\n").encode())
        info["dataset"] = verify_dataset(out, streams)
        info["official_categories"] = official_categories(summary)["counts"]
    if x.op == "verify" and x.dataset:
        info["dataset"] = verify_dataset(x.dataset, dataset(bundle, summary))
    return info


def missing_choice(events):
    """At the first actual model request with an inspected absent row, what was returned?"""
    for e in events:
        payload = loads(e["request"][1]["content"].split("\n", 1)[0])
        fact = payload.get("inspection")
        if not fact or fact.get("current") is not None or "free_start" not in fact:
            continue
        a = e["action"] if isinstance(e["action"], dict) else {}
        mode = a.get("mode") if a.get("tool") == "edit" else a.get("tool")
        if not isinstance(mode, str):
            mode = "malformed"
        matched = (a.get("order"), a.get("position")) == (fact["order"], fact["position"])
        return dict(
            step=e["seq"],
            key=[fact["order"], fact["position"]],
            mode=mode,
            accepted=e["reply"]["ok"],
            matched=matched,
            action=e["action"],
            inserted=bool(mode == "insert" and matched and e["reply"]["ok"] and e["changes"]),
            observed=digest(fact),
            change=e["request"][1]["content"].removeprefix(e["original"][1]["content"]).strip(),
        )
    return dict(step=None, mode="not_observed", inserted=False)


def observation_groups(rows, models, arms):
    primary = [r for r in rows if r["kind"] in ("mixed", "missing")]
    groups = {}
    for name, scope in [
        ("contains_missing", primary),
        ("single_defect", [r for r in rows if r["kind"] in ("duration", "process")]),
        ("clean_arms", [r for r in rows if r["kind"] == "clean"]),
    ]:
        groups[name] = {arm: totals([r for r in scope if r["arm"] == arm]) for arm in arms}
    groups["contains_missing_pairs"] = compare(primary, arms)
    groups["one_seed"] = {
        str(seed): dict(
            pairs=compare([r for r in primary if r["seed"] == seed], arms),
            by_arm={
                arm: totals([r for r in primary if r["seed"] == seed and r["arm"] == arm]) for arm in arms
            },
        )
        for seed in sorted({r["seed"] for r in primary})
    }
    seen = {r["slot"]: missing_choice(models[r["slot"]]["events"]) for r in primary}
    groups["first_missing"] = seen
    groups["first_missing_arms"] = {}
    for arm in arms:
        choices = [seen[r["slot"]] for r in primary if r["arm"] == arm]
        groups["first_missing_arms"][arm] = dict(
            total=len(choices),
            inspected=sum(e["step"] is not None for e in choices),
            inserted=sum(e["inserted"] for e in choices),
            by_mode=dict(Counter(e["mode"] for e in choices)),
        )
    return groups
