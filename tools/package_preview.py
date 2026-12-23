#!/usr/bin/env python3
"""Package a freshly bootstrapped TarkSutra Linux preview, including attribution."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tomllib

BASENAME = "tarksutra-linux-x86_64"


def legal(path):
    name = path.name.upper()
    return name.startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE",
                            "COPYRIGHT", "CREDITS", "AUTHORS", "PATENTS"))


def copy_inside(source, root, destination):
    # Never follow a license symlink outside its intended source directory.
    if not source.is_file() or not source.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"Missing or outside source: {source}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sysroot", required=True, type=Path)
    parser.add_argument("--musl-notice", required=True, type=Path)
    parser.add_argument("--output", default=Path("dist"), type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    bundle = output / BASENAME
    bundle.mkdir()  # Refuse to overwrite an existing bundle.
    compiler = root / "rattle/build/rattle"
    if compiler.is_symlink() or not compiler.is_file() or not os.access(compiler, os.X_OK):
        raise ValueError("No freshly bootstrapped compiler executable")
    shutil.copy2(compiler, bundle / "rattle")
    (bundle / "rattle").chmod(0o755)
    shutil.copy2(bundle / "rattle", bundle / "tarksutra-compiler")
    (bundle / "tarksutra-compiler").chmod(0o755)
    for name in ("LICENSE", "NOTICE"):
        copy_inside(root / name, root, bundle / name)
    files = subprocess.check_output(["git", "ls-files", "-z"], cwd=root).split(b"\0")
    for raw in files:
        if not raw:
            continue
        rel = Path(os.fsdecode(raw))
        if legal(rel):
            copy_inside(root / rel, root, bundle / "notices/source" / rel)

    # Rust distributions publish comprehensive standard-library attributions.
    sysroot = args.sysroot.resolve()
    rust_notices = [p for p in sysroot.rglob("*") if p.is_file() and legal(p)]
    if not any(p.name == "COPYRIGHT-library.html" for p in rust_notices):
        raise ValueError("Rust standard-library COPYRIGHT-library.html missing")
    for path in rust_notices:
        copy_inside(path, sysroot, bundle / "notices/rust" / path.relative_to(sysroot))
    copy_inside(args.musl_notice.resolve(), args.musl_notice.resolve().parent,
                bundle / "notices/musl/COPYRIGHT")

    # Record the image lockfile and include notices from the exact downloaded
    # crates in the lock (not arbitrary crates previously cached on the runner).
    lock = root / "rattle/build/cargo/image/Cargo.lock"
    packages = tomllib.loads(lock.read_text())["package"]
    shutil.copyfile(lock, bundle / "notices/Cargo.lock")
    registry = Path(os.environ.get("CARGO_HOME", Path.home() / ".cargo")) / "registry/src"
    included, unavailable = [], []
    for package in packages:
        if not package.get("source", "").startswith("registry+"):
            continue
        name = f"{package['name']}-{package['version']}"
        candidates = sorted(registry.glob(f"*/{name}"))
        if not candidates:
            unavailable.append(name)  # May be target-specific or unused.
            continue
        crate = candidates[0]
        dest = bundle / "notices/cargo" / name
        texts = [p for p in crate.rglob("*") if p.is_file() and legal(p)]
        for path in texts:
            copy_inside(path, crate, dest / path.relative_to(crate))
        for path in crate.iterdir():
            if path.is_file() and (path.name.lower().startswith("readme") or path.name == "Cargo.toml"):
                copy_inside(path, crate, dest / path.name)
        if not texts:
            # License can be declared in the manifest and/or README. Flag for
            # review rather than pretend every registry crate has a license file.
            print(f"Notice: {name} has no separate license file")
        included.append(name)
    if not included:
        raise ValueError("No Cargo registry packages located")
    (bundle / "notices/cargo-inventory.txt").write_text(
        "Copied licenses/manifest/README where present for:\n" + "\n".join(included)
        + "\n\nLockfile packages without downloaded source (e.g. other targets):\n"
        + "\n".join(unavailable) + "\n", encoding="utf-8"
    )
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    (bundle / "BUILD-INFO.txt").write_text(
        f"Source commit: {commit}\nCompiler SHA-256: {digest(compiler)}\n"
        "Target: x86-64 Linux with AVX2; research preview, not a verified executable.\n",
        encoding="utf-8"
    )
    shutil.copyfile(root / "docs/PREVIEW-RELEASE.md", bundle / "README.md")
    archive = output / f"{BASENAME}.tar.gz"
    with tarfile.open(archive, "x:gz") as tar:
        tar.add(bundle, arcname=BASENAME)
    (output / "SHA256SUMS").write_text(f"{digest(archive)}  {archive.name}\n")
    print(f"Packaged {archive.name}, {archive.stat().st_size} bytes")


if __name__ == "__main__":
    main()
