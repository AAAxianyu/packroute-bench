"""Independent business checks from audited source rows. No optimizer or compiled durations."""

from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from fractions import Fraction

from .common import digest, integer
from .materials import GROUPS

RULES = (
    "identity",
    "format",
    "coverage",
    "unique",
    "extra",
    "process",
    "machine",
    "capacity",
    "duration",
    "release",
    "predecessor",
    "overlap",
    "frozen",
    "cut",
    "outage",
    "rush",
)
FIELDS = {"order", "position", "process", "machine", "start", "end"}


def oracle(audit, event):
    tables, cells = audit["tables"], audit["points"]
    groups = audit["source"].get("groups", GROUPS)
    orders = dict(tables["order"])
    epoch = min(date.fromisoformat(x["InDate"]).toordinal() for x in orders.values())
    if event and event["kind"] == "rush":
        orders[str(event["insert"]["No"])] = event["insert"]
    expected, deadlines, last = {}, {}, {}
    for k, order in orders.items():
        j = int(k)
        product = str(order["Tipe Produk"])
        p = tables["product"][product]
        route = str(p["Routing"])
        chain = [c.strip() for c in tables["route"][route]["Routing"].split("-")]
        if "InDate" in order:
            release = 1728000 * (date.fromisoformat(order["InDate"]).toordinal() - epoch)
            deadlines[j] = release + order["Due Dates"] * 1200
        else:
            release, deadlines[j] = event["cut"], event["due"]
        last[j] = len(chain)
        for i, process in enumerate(chain, 1):
            source = dict(
                order=cells["order"][k]["Tipe Produk"] if k in cells["order"] else "event.insert",
                product_id=int(product),
                product=cells["product"][product]["Routing"],
                route_id=int(route),
                route=cells["route"][route]["Routing"],
                color=cells["product"][product]["Jumlah Warna"],
                length=cells["order"][k]["Running Meter"] if k in cells["order"] else "event.insert",
                step=i,
                process=process,
            )
            expected[j, i] = (
                process,
                release,
                p["Jumlah Warna"],
                order["Running Meter"],
                groups[process],
                source,
            )
    return expected, deadlines, last


def ticks(m, meters):
    # Compute the quotient exactly, then apply ties-to-even explicitly.
    speed = Fraction(Decimal(str(m["MinSpeed"]))) * Fraction(Decimal(str(m["Ratio Speed"])))
    work = Fraction(Decimal(str(meters))) * 1200 / speed + 1200 * Fraction(Decimal(str(m["SetupTime"])))
    a, b = divmod(work.numerator, work.denominator)
    return a + int(2 * b > work.denominator or (2 * b == work.denominator and a % 2 == 1))


def evaluate(task, audit, candidate, submitted=None, actions=None):
    event, old = task["event"], task["old"]
    expected, deadlines, last = oracle(audit, event)
    machines, coords = audit["tables"]["machine"], audit["points"]["machine"]
    cut = event["cut"] if event else 0
    historical = {(r["order"], r["position"]): r for r in old}
    counts = {r: dict(total=0, applicable=0, passed=0, violations=0) for r in RULES}
    errors = []
    actions = actions or {}

    def test(rule, ok, k=None, **detail):
        stat = counts[rule]
        stat["total"] += 1
        if ok is None:
            return
        stat["applicable"] += 1
        stat["passed" if ok else "violations"] += 1
        if ok or len(errors) >= 256:
            return
        item = dict(rule=rule, **detail)
        if k:
            item["key"] = list(k)
            if k in expected:
                item["source"] = expected[k][-1]
            action = actions.get(k)
            if action:
                item["action"] = action
            elif actions.get("submit"):
                item["observation_at_submit"] = actions["submit"]
        errors.append(item)

    obj = candidate if type(candidate) is dict else {}
    identity = type(obj.get("version")) is int and obj["version"] == 1 and obj.get("task_id") == task["id"]
    test("identity", identity, expected=[1, task["id"]], actual=[obj.get("version"), obj.get("task_id")])
    is_table = type(obj.get("rows")) is list and len(obj["rows"]) <= 6000
    test("format", is_table, field="rows", expected="array of up to 6000 entries")
    rows = obj["rows"] if is_table else []
    seen = Counter()
    valid, by_machine = {}, defaultdict(list)
    for index, r in enumerate(rows):
        if type(r) is not dict:
            test("format", False, index=index, expected="object", actual=str(r)[:120])
            continue
        order, pos = r.get("order"), r.get("position")
        has_key = integer(order, 1) and integer(pos, 1)
        k = (order, pos) if has_key else None
        if has_key:
            seen[k] += 1
        bad = sorted(set(r) ^ FIELDS)
        for f in FIELDS & set(r):
            if f in {"machine", "process"}:
                ok = type(r[f]) is str and 1 <= len(r[f]) <= 32
            else:
                ok = integer(r[f], int(f in ("order", "position")))
            if not ok:
                bad.append(f)
        test(
            "format",
            not bad,
            k,
            index=index,
            fields=sorted(bad),
            actual=r,
            expected="six typed fields, nonnegative integer ticks",
        )
        if has_key:
            test("extra", k in expected, k, index=index, actual=r)
            test("unique", seen[k] == 1, k, index=index, count=seen[k])
        if bad or k not in expected:
            continue
        process, release, colors, length, group, _ = expected[k]
        code, start, end = r["machine"], r["start"], r["end"]
        m = machines.get(code)
        valid[k] = r
        test("process", r["process"] == process, k, expected=process, actual=r["process"])
        test(
            "machine",
            m is not None and code in group,
            k,
            actual=code,
            expected=sorted(set(group) & set(machines)),
            cell=coords.get(code, {}).get("Code"),
        )
        capacity = m.get("Color") if m else None
        test(
            "capacity",
            (capacity is not None and capacity >= colors) if process == "P1" else None,
            k,
            required=colors,
            actual=capacity,
            machine=code,
            cell=coords.get(code, {}).get("Color"),
        )
        if m:
            d = ticks(m, length)
            test(
                "duration",
                end - start == d,
                k,
                expected=d,
                actual=end - start,
                delta=end - start - d,
                machine=code,
                cells=coords[code],
                interval=[start, end],
            )
            if end > start:
                by_machine[code].append((start, end, k, index))
        else:
            test("duration", None)
        test("release", start >= release, k, expected=release, actual=start, delta=start - release)
        if event:
            current = historical.get(k)
            frozen = current is not None and current["start"] < cut
            test("cut", start >= cut if not frozen else None, k, cut=cut, actual=start)
            applicable = event["kind"] == "outage" and code == event.get("machine")
            test(
                "outage",
                (start >= event.get("end", 0) or end <= cut) if applicable else None,
                k,
                machine=code,
                interval=[start, end],
                blocked=[cut, event.get("end")],
                intersection=[max(cut, start), min(end, event.get("end", end))],
            )
    covered = 0
    for k in sorted(expected):
        row = valid.get(k)
        present = row is not None and seen[k] == 1
        test("coverage", present, k, expected=1, count=seen[k], missing_observation=seen[k] == 0)
        covered += int(present and row["process"] == expected[k][0])
        former = historical.get(k)
        if former and former["start"] < cut:
            test("frozen", present and row == former, k, old=former, actual=row, cut=cut)
        if event and event["kind"] == "rush" and k[0] == event["insert"]["No"]:
            test("rush", present, k, expected=event["insert"]["No"])
        if k[1] > 1:
            pred = valid.get((k[0], k[1] - 1))
            if row and pred:
                test(
                    "predecessor",
                    row["start"] >= pred["end"],
                    k,
                    predecessor=pred,
                    actual=row,
                    delta=row["start"] - pred["end"],
                )
            else:
                test("predecessor", None)
    overlap = dict(total=0, applicable=0, passed=0, violations=0)
    for code, intervals in sorted(by_machine.items()):
        # Count all unordered pairs. Retain all active spans, including long enclosing ones.
        intervals.sort()
        active = []
        pairs = len(intervals) * (len(intervals) - 1) // 2
        violations = 0
        for start, end, k, index in intervals:
            active = [x for x in active if x[1] > start]
            violations += len(active)
            for other_start, other_end, other, other_idx in active[: max(0, 256 - len(errors))]:
                test(
                    "overlap",
                    False,
                    k,
                    machine=code,
                    other=list(other),
                    indices=[other_idx, index],
                    intervals=[[other_start, other_end], [start, end]],
                    intersection=[start, min(end, other_end)],
                    other_action=actions.get(other),
                )
            active.append((start, end, k, index))
        for field, count in (
            ("total", pairs),
            ("applicable", pairs),
            ("passed", pairs - violations),
            ("violations", violations),
        ):
            overlap[field] += count
    counts["overlap"] = overlap
    hard = sum(c["violations"] for c in counts.values())
    feasible = hard == 0
    quality = impact = None
    if feasible:
        completion = {str(j): valid[j, n]["end"] for j, n in last.items()}
        tardy = {str(j): completion[str(j)] - d for j, d in deadlines.items() if completion[str(j)] > d}
        quality = dict(
            late=len(tardy),
            tardiness=sum(tardy.values()),
            makespan=max(completion.values()),
            completion=completion,
            late_ticks=tardy,
        )
        if event:
            before = {
                j for j, n in last.items() if (j, n) in historical and historical[j, n]["end"] > deadlines[j]
            }
            after = {int(j) for j in tardy if (int(j), 1) in historical}
            urgent = event.get("insert", {}).get("No")
            changed = [list(k) for k in sorted(historical) if historical[k] != valid[k]]
            impact = dict(
                changed=len(changed),
                changed_keys=changed,
                added=len(valid) - len(historical),
                late_delta=len(after) - len(before),
                now_late=sorted(after - before),
                recovered=sorted(before - after),
                rush_on_time=(str(urgent) not in tardy) if urgent else None,
            )
    passed = feasible and submitted is not False
    level = (
        ("complete" if submitted else "feasible")
        if passed
        else ("partial" if identity and valid else "failed")
    )
    return dict(
        version=1,
        task_id=task["id"],
        contract=task["contract"],
        candidate_hash=digest(candidate),
        submitted=submitted,
        feasible=feasible,
        passed=int(passed),
        level=level,
        coverage=dict(correct=covered, expected=len(expected)),
        violations=hard,
        checks=counts,
        evidence=errors,
        omitted=hard - len(errors),
        quality=quality,
        impact=impact,
        cause=None if passed else ("no_submission" if submitted is False else errors[0]["rule"]),
        trajectory_verified=False,
        export_eligible=False,
    )
