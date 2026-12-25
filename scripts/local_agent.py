"""Minimal JSONL client. The policy sees only the latest two public messages. No task file reads."""

import argparse
import json
import subprocess
import sys


def rows(data):
    return (
        data
        if isinstance(data, list)
        else [dict(zip(data["columns"], row, strict=True)) for row in data["rows"]]
    )


def choose(messages):
    view = json.loads(messages[-1]["content"].split("\n", 1)[0])
    if "inspection" in view:
        info = view["inspection"]
        action = dict(tool="edit", order=info["order"], position=info["position"])
        for entry in rows(info["mismatches"]):
            if entry["field"] == "row":
                gaps = [(tick, m) for m, tick in info.get("free_start", {}).items() if tick is not None]
                if gaps:
                    return dict(action, mode="insert", machine=min(gaps)[1])
            if entry["field"] == "process":
                return dict(action, mode="label")
            if entry["field"] == "end":
                return dict(action, mode="end")
        return {"tool": "check"}
    if "mismatches" in view:
        findings = rows(view["mismatches"])
        return dict(tool="inspect", **findings[0]) if findings else {"tool": "submit"}
    return {"tool": "check"}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("case")
    p.add_argument("out")
    p.add_argument("--arm", choices=["A", "B"], default="B")
    p.add_argument(
        "--bad-first", action="store_true", help="deliberately send malformed JSON for the first turn"
    )
    x = p.parse_args()
    cmd = [sys.executable, "-u", "-m", "packroute_bench", "field", "interact", x.case, x.out, "--arm", x.arm]
    with subprocess.Popen(
        cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8"
    ) as proc:
        last = None
        for line in proc.stdout:
            event = json.loads(line)
            if event["type"] == "terminal":
                last = event
                break
            action = choose(event["messages"])
            raw = (
                "not-json" if x.bad_first and event["seq"] == 1 else json.dumps(action, separators=(",", ":"))
            )
            print(raw, file=proc.stdin, flush=True)
        if proc.wait() != 0 or last is None:
            raise SystemExit("External session did not close cleanly. Keep the partial records.")
        print(json.dumps(last, sort_keys=True))


if __name__ == "__main__":
    main()
