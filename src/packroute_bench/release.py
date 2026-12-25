"""Index only distributable product files. Generated Python caches and developer outputs stay local."""

from .common import checksum, load, require, safe, same

INDEX = "SHA256.json"
ROOT_FILES = {
    "LICENSE",
    "NOTICE",
    "CITATION.cff",
    "README.md",
    "pyproject.toml",
    "requirements.lock",
    "requirements-mlx.lock",
    ".gitignore",
}
DIRECTORIES = {"legacy", "field-data", "src", "tests", "scripts", "docs", "examples", "evidence", "configs", "diagnostics"}
ALLOWED = {".json", ".jsonl", ".xlsx", ".html", ".txt", ".py", ".md", ".sh", ".csv", ".toml"}


def files(root):
    root = safe(root)
    items = {}
    for name in sorted(ROOT_FILES):
        path = safe(root / name)
        require(path.is_file(), f"release file missing: {name}")
        items[name] = path

    def descend(directory):
        for path in sorted(directory.iterdir()):
            if path.name in {
                "__pycache__",
                ".DS_Store",
                ".pytest_cache",
                ".ruff_cache",
            } or path.name.endswith(".egg-info"):
                continue
            safe(path)
            if path.is_dir():
                descend(path)
            else:
                key = path.relative_to(root).as_posix()
                require(
                    path.is_file() and path.suffix in ALLOWED and not path.name.startswith("."),
                    f"unexpected release member: {key}",
                )
                items[key] = path

    for name in sorted(DIRECTORIES):
        descend(safe(root / name))
    return items


def manifest(root):
    return dict(
        version=1,
        package="packroute-bench",
        release="1.1.0",
        files={name: checksum(p) for name, p in files(root).items()},
    )


def check(root, anchor=None):
    root = safe(root)
    path = root / INDEX
    index = load(path)
    sha = checksum(path)
    if anchor is not None:
        same(sha, anchor, INDEX)
    generated = manifest(root)
    for member in sorted(index["files"].keys() | generated["files"].keys()):
        require(index["files"].get(member) == generated["files"].get(member), f"{member}: SHA-256 mismatch")
    same(generated, index, INDEX)
    return dict(version=1, checked=len(index["files"]), sha256=sha, anchored=anchor is not None)
