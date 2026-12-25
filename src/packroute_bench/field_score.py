"""Evaluate the immutable interaction and the actual artifact separately. Never trust a claimed repair."""

from .bundle import candidate
from .common import digest
from .field_case import FORMAT, MODES
from .field_policy import source_policy
from .judge import evaluate
from .planning import key
from .workspace import mapping


def findings(reply):
    observed = reply["result"]["findings"]
    if type(observed) is list:
        return observed
    return [dict(zip(observed["columns"], row, strict=True)) for row in observed["rows"]]


def assess(case, state, events, reason):
    data = case["data"]
    original = mapping(case["clean"]["rows"])
    initial = mapping(case["draft"])
    final = mapping(state["rows"])
    target = {key(e): e["kind"] for e in case["event"]["edits"]}
    changed = {k for k in final.keys() | initial.keys() if final.get(k) != initial.get(k)}
    writes, inspected, first_seen, links, last_touch = {}, {}, {}, [], {}
    checked, edits, wrong, no_progress, invalid = [], [], [], [], []
    wrong_values = []
    for e in events:
        seq = e["seq"]
        if not e["reply"]["ok"]:
            invalid.append(seq)
            continue
        a = e["action"]
        tool = a["tool"]
        if tool in ("check", "inspect") and e["before"] == e["after"]:
            no_progress.append(seq)
        if tool == "check":
            found = findings(e["reply"])
            checked.append((seq, e["reply"]["result"]["count"]))
            for item in found:
                first_seen[key(item)] = (seq, item)
        if tool == "inspect":
            inspected[key(a)] = (seq, e["reply"]["result"])
        if tool == "edit":
            k = key(a)
            edits.append(seq)
            writes.setdefault(k, []).append(seq)
            last_touch[k] = seq
            if k not in target or (
                a["mode"] != MODES[target[k]] and not (target[k] == "missing" and a["mode"] == "move")
            ):
                wrong.append(seq)
            if a["mode"] in ("label", "end") and k in original:
                field = "process" if a["mode"] == "label" else "end"
                if e["changes"][0]["after"][field] != original[k][field]:
                    wrong_values.append(seq)
            seen, fact = first_seen.get(k, (None, None))
            read, observed = inspected.get(k, (None, None))
            links.append(
                dict(
                    key=list(k),
                    revision=len(edits) - 1,
                    check=seen,
                    location=fact,
                    inspect=read,
                    fact=observed,
                    edit=seq,
                    mode=a["mode"],
                    explicit_value=(a["mode"] in a if a["mode"] in ("end", "label") else "start" in a),
                    ordered=bool(seen and read and seen < read < seq),
                    recheck=None,
                )
            )
            first_seen.clear()
            inspected.clear()
        if tool == "submit":
            last_touch["submit"] = seq
    for link in links:
        link["recheck"] = next((n for n, count in checked if n > link["edit"]), None)
    artifact = candidate(data["task"], state["rows"])
    business = evaluate(data["task"], data["audit"], artifact, state["submitted"], last_touch)
    related = set()
    for err in business["evidence"]:
        for field in ("key", "other"):
            if field in err:
                related.add(tuple(err[field]))
        if err["rule"] == "predecessor":
            related.add((err["key"][0], err["key"][1] - 1))
    hits = []
    for k, kind in target.items():
        row_ok = k in final and k not in related and (kind == "missing" or original[k] == final[k])
        if row_ok and k in writes and not business["omitted"]:
            hits.append(list(k))
    collateral = (changed | set(writes)) - set(target)
    initial_check = bool(checked and checked[0][0] < (edits[0] if edits else len(events) + 1))
    rechecked = bool(checked and checked[-1][1] == 0 and (not edits or checked[-1][0] > edits[-1]))
    investigated = all(x["ordered"] for x in links) and set(writes) == set(target)
    complete = bool(
        state["submitted"]
        and business["feasible"]
        and not collateral
        and initial_check
        and rechecked
        and investigated
        and len(hits) == len(target)
        and not wrong
        and reason == "submitted"
    )
    reasons = []
    for problem, label in [
        (reason == "environment", "environment"),
        (not state["submitted"], reason),
        (not business["feasible"], "infeasible"),
        (collateral, "collateral"),
        (len(hits) != len(target), "unrepaired"),
        (not initial_check, "no_initial_check"),
        (not investigated, "missing_investigation"),
        (wrong, "wrong_edit"),
        (not rechecked, "no_clear_recheck"),
    ]:
        if problem and label not in reasons:
            reasons.append(label)
    return dict(
        version=FORMAT,
        case_id=case["manifest"]["id"],
        artifact_hash=digest(artifact),
        business=business,
        submitted=state["submitted"],
        feasible=business["feasible"],
        complete=complete,
        reason=reason,
        failures=reasons,
        initial_check=initial_check,
        investigated=investigated,
        rechecked=rechecked,
        checked=[n for n, _ in checked],
        hit_keys=sorted(hits),
        hits=len(hits),
        targets=len(target),
        changed=[list(k) for k in sorted(changed)],
        collateral=[list(k) for k in sorted(collateral)],
        untouched=not collateral,
        edits=edits,
        wrong_edits=wrong,
        wrong_values=wrong_values,
        invalid=invalid,
        repeat_reads=no_progress,
        links=links,
    )


def decision(case, verdict, header, anchored):
    status = source_policy(case["data"]["audit"])
    reasons = []
    if not anchored:
        reasons.append("no_external_anchor")
    if not status["eligible_source"]:
        reasons.append(status["reason"])
    if header["driver"]["kind"] != "model":
        reasons.append("non_model")
    if not verdict["complete"]:
        reasons.append("incomplete")
    if header["split"] != "development":
        reasons.append("reserved_or_unassigned")
    if verdict["invalid"] or verdict["repeat_reads"] or verdict["wrong_values"]:
        reasons.append("noisy_trace")
    return dict(
        verified=True,
        anchor=anchored,
        eligible=not reasons,
        exclusions=reasons,
        split=header["split"],
        source=status,
    )
