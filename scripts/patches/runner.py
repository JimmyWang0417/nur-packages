"""Validate from the index and publish at most one reviewed patch to the work tree."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from .engine import previous, repair
from .inputs import CC, DSH, IDE, ROOT, RULES, TRAY, nix_build, patch_path, run, source
from .syntax import require


def snapshot(path):
    path.mkdir()
    run("git", "checkout-index", "--all", "--prefix=" + str(path) + "/")


def candidate(pkg, root, diff, files):
    (root / patch_path(pkg)).write_text(diff)
    if pkg == IDE:
        # No archive acquisition. Validate the public packaging input in Nix.
        nix_build(root, "--impure", "--file", "scripts/patches/ide-check.nix")
        return
    nix_build(root, ".#" + pkg)
    if pkg == CC:
        nix_build(root, "--impure", "--file", "scripts/patches/cc-tests.nix")
    if pkg == DSH:
        out = nix_build(root, ".#" + pkg)
        env = {"PATH": os.defpath, "HOME": str(root)}
        binary = out / "bin/dsh-gtk"
        for option in ("--version", "--help"):
            subprocess.run([binary, option], env=env, cwd=root, check=True, timeout=10)
        result = subprocess.run([binary], env=env, cwd=root, timeout=10, capture_output=True)
        require(result.returncode != 0 and b"cannot open display" in result.stderr,
                "unexpected headless startup")


def migrate(pkg, base, target, *, publish=False, build=True, history=None):
    path = patch_path(pkg)
    patch = (base/path).read_text()
    original = source(pkg, base)
    upstream = source(pkg, target) if base != target else original

    def check(diff, files):
        if not build:
            return
        with TemporaryDirectory() as tmp:
            tree = Path(tmp) / "project"
            shutil.copytree(target, tree, symlinks=True, ignore=shutil.ignore_patterns(".git"))
            candidate(pkg, tree, diff, files)

    require(not publish or build, "cannot publish a dry run")
    label, diff = repair(pkg, original, upstream, patch, check,
                         previous(pkg) if history is None else history)
    print(f"{pkg} validated via {label}", flush=True)
    if publish:
        require(pkg != IDE, "licensed IDE build required")
        require((ROOT/path).read_text() == patch, "patch changed concurrently")
        if patch != diff:
            (ROOT/path).write_text(diff)
    return label, diff


def update(pkg):
    with TemporaryDirectory() as tmp:
        base, target = Path(tmp)/"old", Path(tmp)/"target"
        snapshot(base)
        snapshot(target)
        # Only take the new recipe and lock file from the uncommitted update.
        for name in ("default.nix", "Cargo.lock", "linux.nix"):
            path = Path("pkgs", pkg, name)
            if (ROOT/path).exists():
                shutil.copyfile(ROOT/path, target/path)
        migrate(pkg, base, target, publish=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", choices=RULES)
    args = parser.parse_args()
    update(args.package)
