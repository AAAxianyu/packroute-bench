"""A declared source is not permission to publish a different workbook."""

import re
from pathlib import Path

from .common import canonical, digest, load, require

SAMPLES = load(Path(__file__).with_name("sample-files.json"))


def source_policy(audit):
    source = audit["source"]
    fingerprint = digest(sorted(audit["files"].values()))
    known = [
        r
        for r in SAMPLES
        if r["family"] == source["family"]
        or (
            r["author"] == source["author"]
            and r["origin"] == source["origin"]
            and r["title"] == source["title"]
        )
    ]
    stale = bool(
        known and not any(r["files"] == fingerprint and r["family"] == source["family"] for r in known)
    )
    allowed = source["public"] is True and source["license"] == "CC BY 4.0" and not stale
    reason = (
        "declared"
        if allowed
        else ("changed_sample" if stale and source["public"] else "private_or_unknown_license")
    )
    return dict(eligible_source=allowed, reason=reason, family=source["family"], files=fingerprint)


def validate_source(audit):
    status = source_policy(audit)
    require(
        status["reason"] != "changed_sample",
        "原件与公开示例指纹不同，请移除继承的 source.json 或改为 public=false。新来源请填写独立声明。",
        "materials",
    )
    return status


def safe_record(record):
    signature = r"(?i)/(?:users|home|private|tmp|var)/|[a-z]:\\\\|(?:api[_-]?key|password|secret|bearer)\s*[=: ]|sk-[a-z0-9]{16,}"
    return not re.search(signature, canonical(record))
