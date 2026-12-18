"""Build app.zip for Azure from the working tree (tracked + required untracked runtime).

Unlike `git archive`, this includes untracked runtime files under packages/services/gateway
so a half-finished local change cannot ship a broken import (e.g. missing recapture_check).
Never packs .env, debug/, __pycache__, or secrets.

Traceable by default: it refuses to build while runtime files (packages/, services/, gateway/, deploy/,
requirements*.txt) have uncommitted or untracked changes, so the zip is exactly a commit. --allow-dirty builds
anyway and marks the build dirty. Either way BUILD_INFO.json (commit, branch, dirty, built_at) goes into the
zip, and the gateway's GET /api/health reports it as "build", so anyone can see which code is live.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Hard fail if these are missing from the zip — startup depends on them.
REQUIRED = (
    "gateway/launcher.py",
    "packages/additional_asset/services/pipeline.py",
    "packages/additional_asset/services/recapture_check.py",
    "packages/additional_asset/utils/db_safe.py",
    "packages/additional_asset/prompts/md/recapture_strict.md",
    "packages/additional_asset/integration.py",
)


def _tracked() -> list[str]:
    raw = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
    return [p.decode("utf-8", "replace") for p in raw.split(b"\0") if p]


def _extra_runtime() -> list[str]:
    extra: list[str] = []
    for base in ("packages", "services", "gateway", "deploy"):
        folder = ROOT / base
        if not folder.exists():
            continue
        for fp in folder.rglob("*"):
            if not fp.is_file():
                continue
            if "__pycache__" in fp.parts or fp.suffix in {".pyc", ".jsonl"}:
                continue
            if fp.name in {".env", ".env.local"} or "debug" in fp.parts:
                continue
            rel = fp.relative_to(ROOT).as_posix()
            extra.append(rel)
    return extra


RUNTIME_PREFIXES = ("packages/", "services/", "gateway/", "deploy/", "requirements")


def _git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT).decode("utf-8", "replace").strip()


def dirty_runtime_files() -> list[str]:
    """Runtime paths whose working copy differs from HEAD (modified, added, deleted or untracked)."""
    lines = _git("status", "--porcelain", "--untracked-files=all").splitlines()
    paths = [line[3:].strip().strip('"') for line in lines if len(line) > 3]
    return sorted(p for p in paths if p.startswith(RUNTIME_PREFIXES) and not p.endswith(".env") and "debug/" not in p)


def build_info(dirty: list[str]) -> dict:
    return {
        "commit": _git("rev-parse", "HEAD"),
        "branch": _git("rev-parse", "--abbrev-ref", "HEAD"),
        "dirty": bool(dirty),
        "dirty_files": dirty[:50],
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def build(out: Path, info: dict | None = None) -> list[str]:
    tracked = set(_tracked())
    paths: list[str] = []
    seen: set[str] = set()
    for rel in list(tracked) + _extra_runtime():
        if rel in seen:
            continue
        if rel.endswith(".env") or "/debug/" in rel:
            continue
        fp = ROOT / rel
        if not fp.is_file():
            continue
        # Prefer working-tree content for every path (modified tracked files included).
        seen.add(rel)
        paths.append(rel)

    if out.exists():
        out.unlink()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel in paths:
            zf.write(ROOT / rel, rel)
        if info is not None:
            zf.writestr("BUILD_INFO.json", json.dumps(info, indent=1))

    names = set(zipfile.ZipFile(out).namelist())
    missing = [r for r in REQUIRED if r not in names]
    if missing:
        raise SystemExit(f"deploy zip incomplete, missing: {missing}")
    bad = [n for n in names if n.endswith(".env") or "/debug/" in n]
    if bad:
        raise SystemExit(f"deploy zip contains forbidden paths: {bad}")
    return paths


def build_from_commit(out: Path, info: dict) -> list[str]:
    """The zip of HEAD exactly as committed (no working-tree line-ending changes), plus BUILD_INFO.json."""
    if out.exists():
        out.unlink()
    archive = out.with_suffix(".git-archive.zip")
    subprocess.check_call(["git", "archive", "--format=zip", "-o", str(archive), "HEAD"], cwd=ROOT)
    try:
        with zipfile.ZipFile(archive) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
            for item in src.infolist():
                # Same exclusions as the working-tree build: no *.env (even committed, settings-only ones such as
                # deploy/dev-overrides.env) and no debug/ output.
                if item.filename.endswith(".env") or "/debug/" in item.filename:
                    continue
                zf.writestr(item, src.read(item))
            zf.writestr("BUILD_INFO.json", json.dumps(info, indent=1))
    finally:
        archive.unlink(missing_ok=True)
    names = zipfile.ZipFile(out).namelist()
    missing = [r for r in REQUIRED if r not in names]
    if missing:
        raise SystemExit(f"deploy zip incomplete, missing: {missing}")
    bad = [n for n in names if n.endswith(".env") or "/debug/" in n]
    if bad:
        raise SystemExit(f"deploy zip contains forbidden paths: {bad}")
    return [n for n in names if not n.endswith("/")]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("-o", "--output", default="app.zip")
    parser.add_argument("--allow-dirty", action="store_true",
                        help="build even with uncommitted runtime changes (the build is marked dirty)")
    args = parser.parse_args()
    out = Path(args.output)
    if not out.is_absolute():
        out = ROOT / out
    dirty = dirty_runtime_files()
    if dirty and not args.allow_dirty:
        print("refusing to build: commit these runtime changes first (or pass --allow-dirty):", file=sys.stderr)
        for path in dirty[:30]:
            print(f"  {path}", file=sys.stderr)
        return 2
    info = build_info(dirty)
    if dirty:
        paths = build(out, info)  # working-tree files, marked dirty
    else:
        paths = build_from_commit(out, info)  # exactly the committed bytes (git archive) + BUILD_INFO.json
    print(f"wrote {out} files={len(paths)} mb={out.stat().st_size / 1e6:.2f} "
          f"commit={info['commit'][:12]} dirty={info['dirty']}")
    for req in REQUIRED:
        print(f"  ok {req}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
