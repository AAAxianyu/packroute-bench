"""Create a portable ZIP and code wheel in a NEW directory. No network and no shell commands."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from packroute_bench.common import checksum, fresh, require, save, write
from packroute_bench.release import INDEX, check, files, manifest

ROOT = Path(__file__).resolve().parents[1]
NAME = "packroute-bench-1.1.0"


def package(out):
    out = fresh(out)
    release = files(ROOT)
    index = manifest(ROOT)
    if (ROOT / INDEX).exists():
        check(ROOT)
    else:
        save(ROOT / INDEX, index)
    release[INDEX] = ROOT / INDEX
    reject = re.compile(rb"(?i)/(users|home|private|tmp|var)/|BEGIN [A-Z ]*PRIVATE KEY|sk-[a-z0-9]{24,}")
    archive = out / (NAME + ".zip")
    with ZipFile(archive, "x") as z:
        for rel, src in sorted(release.items()):
            raw = src.read_bytes()
            if src.suffix != ".xlsx" and src.name != "package_release.py":
                # The macOS path guard documents the standard /private/tmp system alias.
                scan = raw.replace(b"/private/tmp.", b"system alias.") if rel.endswith("common.py") else raw
                require(not reject.search(scan), f"private path or secret pattern in {rel}")
            entry = ZipInfo(NAME + "/" + rel, (2026, 12, 12, 0, 0, 0))
            entry.external_attr = (0o100755 if rel.endswith(".sh") else 0o100644) << 16
            z.writestr(entry, raw, ZIP_DEFLATED)
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        for filename in ("pyproject.toml", "LICENSE", "NOTICE", "README.md"):
            shutil.copyfile(ROOT / filename, work / filename)
        shutil.copytree(
            ROOT / "src", work / "src", ignore=shutil.ignore_patterns("__pycache__", "*.egg-info")
        )
        env = dict(
            os.environ, PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1", SOURCE_DATE_EPOCH="1797033600"
        )
        env.pop("PYTHONPATH", None)
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "wheel",
                "--no-deps",
                "--no-build-isolation",
                "--wheel-dir",
                str(out),
                ".",
            ],
            check=True,
            cwd=work,
            env=env,
        )
    write(out / "SHA256SUMS", "".join(f"{checksum(p)}  {p.name}\n" for p in sorted(out.iterdir())))
    print(f"{len(index['files'])} files, {INDEX} sha256 {checksum(ROOT / INDEX)}")


if __name__ == "__main__":
    package(Path(sys.argv[1]))
