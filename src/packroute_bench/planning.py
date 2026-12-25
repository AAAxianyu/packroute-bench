"""Public compilation and deterministic scheduling primitives. The judge never imports this module."""

from datetime import date
from fractions import Fraction

from .materials import GROUPS, check

DAY = 1440 * 1200


def key(row):
    return row["order"], row["position"]


def expand(audit, event=None):
    t, loc = audit["tables"], audit["points"]
    groups = audit["source"].get("groups", GROUPS)
    epoch = min(date.fromisoformat(o["InDate"]) for o in t["order"].values())
    jobs = []
    orders = list(t["order"].values())
    if event and event["kind"] == "rush":
        orders.append(event["insert"])
    for o in sorted(orders, key=lambda o: o["No"]):
        n, prod = o["No"], str(o["Tipe Produk"])
        product = t["product"][prod]
        route = str(product["Routing"])
        origin = loc["order"].get(str(n))
        source = dict(
            order=origin["Tipe Produk"] if origin else "event.insert",
            product=loc["product"][prod]["Routing"],
            colors=loc["product"][prod]["Jumlah Warna"],
            route=loc["route"][route]["Routing"],
            length=origin["Running Meter"] if origin else "event.insert",
        )
        steps = []
        for pos, name in enumerate(t["route"][route]["Routing"].split("-"), 1):
            process = name.strip()
            durations = {}
            for code in groups[process]:
                machine = t["machine"].get(code)
                if not machine or (process == "P1" and machine["Color"] < product["Jumlah Warna"]):
                    continue
                speed = Fraction(str(machine["MinSpeed"])) * Fraction(str(machine["Ratio Speed"]))
                duration = round(
                    1200 * (Fraction(str(o["Running Meter"])) / speed + Fraction(str(machine["SetupTime"])))
                )
                check(
                    0 < duration <= 10**12,
                    f"{source['length']} × {loc['machine'][code]['MinSpeed']}: duration out of range",
                )
                durations[code] = duration
            check(durations, f"{source['order']} → {source['colors']}: no eligible {process} machine")
            steps.append(
                dict(
                    position=pos,
                    predecessor=pos - 1 if pos > 1 else None,
                    process=process,
                    durations=durations,
                    definition=loc["process"][process]["Code"],
                )
            )
        release = (date.fromisoformat(o["InDate"]) - epoch).days * DAY if origin else event["cut"]
        due = (date.fromisoformat(o["Deadline"]) - epoch).days * DAY if origin else event["due"]
        jobs.append(
            dict(
                order=n,
                product=int(prod),
                route=int(route),
                colors=product["Jumlah Warna"],
                source=source,
                release=release,
                due=due,
                length=o["Running Meter"],
                priority=o["Prioritas"],
                steps=steps,
            )
        )
    check(sum(len(j["steps"]) for j in jobs) <= 3000, "more than 3000 operations")
    return dict(
        version=1,
        epoch=epoch.isoformat(),
        ticks_per_minute=1200,
        machines=t["machine"],
        cells=loc["machine"],
        orders=jobs,
        event=event,
        old=[],
    )


def change(base, old, kind):
    history = sorted(old, key=lambda r: (r["start"], *key(r)))
    target = history[len(history) // 3]
    cut = target["start"]
    check(cut > 0, "event needs a positive cut with a started operation")
    if kind == "outage":
        return dict(
            kind=kind,
            synthetic=True,
            cut=cut,
            machine=target["machine"],
            start=cut,
            end=cut + 480 * 1200,
            target=list(key(target)),
        )
    if kind == "rush":
        first = base["orders"][0]
        return dict(
            kind=kind,
            synthetic=True,
            cut=cut,
            due=cut + DAY,
            insert={
                "No": base["orders"][-1]["order"] + 1,
                "Tipe Produk": first["product"],
                "Running Meter": 24000,
                "Prioritas": 1,
            },
        )
    raise ValueError("unknown scenario")


def grouped(problem):
    jobs = sorted(problem["orders"], key=lambda j: (j["due"], j["order"]))
    count = min(3, len(jobs))
    return {
        i + 1: [j["order"] for k, j in enumerate(jobs) if k * count // len(jobs) == i] for i in range(count)
    }


def gap(calendar, earliest, duration):
    for start, end in sorted(calendar):
        if earliest + duration <= start:
            break
        earliest = max(earliest, end)
    return earliest


def arrange(problem, draft, selection, sort="due", choose="finish", delay=0):
    """Remove only selected movable rows, keep all others, insert whole chains into calendar gaps."""
    event = problem["event"] or {}
    cut = event.get("cut", 0)
    rows = [r for r in draft if r["order"] not in selection or r["start"] < cut]
    calendar = {m: [] for m in problem["machines"]}
    if event.get("kind") == "outage":
        calendar[event["machine"]].append((cut, event["end"]))
    done = {}
    for r in rows:
        calendar[r["machine"]].append((r["start"], r["end"]))
        done[key(r)] = r["end"]
    jobs = [j for j in problem["orders"] if j["order"] in selection]
    for job in sorted(jobs, key=lambda j: (j[sort], j["order"])):
        n = job["order"]
        start = max(cut, job["release"]) + delay
        for step in job["steps"]:
            pos = step["position"]
            if (n, pos) in done:
                start = max(start, done[n, pos] + delay)
                continue
            options = []
            for m, d in step["durations"].items():
                s = gap(calendar[m], start, d)
                rank = {"finish": (s + d, m), "start": (s, s + d, m), "speed": (d, s, m)}[choose]
                options.append((rank, s, s + d, m))
            _, s, end, machine = min(options)
            rows.append(
                dict(order=n, position=pos, process=step["process"], machine=machine, start=s, end=end)
            )
            calendar[machine].append((s, end))
            start = end
    return sorted(rows, key=key)
