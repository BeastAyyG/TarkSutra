#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Recognize the physical file of a simple, explicitly named Rust module.

The devloop orphan check already recognizes ordinary mod declarations and
include! lines. This fallback covers a narrowly scoped layout introduced by
the Windows CON filename rename: a same-directory root file contains an
adjacent top-level #[path = "file.rs"] and external mod alias; declaration.

This is a source-layout check, not a Rust compiler or cfg reachability check.
Unsupported layouts remain subject to the existing orphan check.
"""

from pathlib import Path
import re
import runpy
import sys
import tempfile

# Reuse the gate's lexical comment/string masking; it also checks paired
# brackets. Do not accept an apparent module inside a comment or string.
LEXER = runpy.run_path(str(Path(__file__).resolve().parents[1] / "debug-only-places/places.py"))
PATH_ATTR = re.compile(r'^#\[path = "([A-Za-z_][A-Za-z0-9_]*\.rs)"\]$')
MODULE = re.compile(r'^(?:pub(?:\([^)]*\))?[ \t]+)?mod[ \t]+[A-Za-z_][A-Za-z0-9_]*[ \t]*;[ \t]*$')


def path_names(source):
    try:
        code = LEXER["blanked"](source)
    except LEXER["Unreadable"]:
        return set()
    original = source.split("\n")
    masked = code.split("\n")
    result = set()
    depth = 0
    for i, line in enumerate(original[:-1]):
        if depth == 0:
            match = PATH_ATTR.fullmatch(line)
            if match:
                # The real attribute's quoted path is masked by blanked().
                # The delimiters and path = tokens must still be code.
                left, right = match.start(1) - 1, match.end(1) + 1
                shape = line[:left] + " " * (right - left) + line[right:]
                if masked[i] == shape and MODULE.fullmatch(masked[i + 1]):
                    result.add(match[1])
        depth += sum(c in "([{" for c in masked[i]) - sum(c in ")]}" for c in masked[i])
    return result


def declared(file):
    # In these root module files, a simple #[path] basename resolves in the
    # same directory. Do not guess the path rules of nested/non-root modules.
    if (
        file.is_symlink()
        or not file.is_file()
        or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*\.rs", file.name)
    ):
        return False
    for name in ("lib.rs", "main.rs", "mod.rs"):
        parent = file.parent / name
        if parent != file and parent.is_file() and not parent.is_symlink():
            try:
                if file.name in path_names(parent.read_text(encoding="utf-8")):
                    return True
            except (OSError, UnicodeError):
                pass  # Cannot establish a declaration from unreadable source.
    return False


def cases():
    valid = '#[path = "constructors.rs"]\nmod con;\n'
    examples = [
        (valid, {"constructors.rs"}),
        ('#[path = "other.rs"]\npub(crate) mod alias;\n', {"other.rs"}),
        ('mod constructors;\n', set()),  # Existing check handles this.
        ('include!("constructors.rs");\n', set()),  # Existing check handles this.
        ('#[path = "constructors.rs"]\n', set()),
        ('#[path = "constructors.rs"]\n\nmod con;\n', set()),
        ('#[path = "../constructors.rs"]\nmod con;\n', set()),
        ('#[path = "other/constructors.rs"]\nmod con;\n', set()),
        ('#[path = "constructors.rs"]\nmod con {}\n', set()),
        ('#[path = "constructors.rs"]\nconst X: u8 = 0;\nmod con;\n', set()),
        ('#[path = "constructors.rs"]\n// mod con;\n', set()),
        ('/*\n' + valid + '*/\n', set()),
        ('const RAW: &str = r#"\n' + valid + '"#;\n', set()),
        ('mod outer {\n' + valid + '}\n', set()),
        ('mod outer {\n' + valid, set()),  # Unreadable, fail closed.
    ]
    for index, (source, want) in enumerate(examples):
        got = path_names(source)
        if got != want:
            raise AssertionError((index, got, want))
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        target = root / "constructors.rs"
        target.write_text("", encoding="utf-8")
        (root / "elsewhere.rs").write_text(valid, encoding="utf-8")
        assert not declared(target)  # Not a root parent.
        (root / "lib.rs").write_text('#[path = "other.rs"]\nmod con;\n', encoding="utf-8")
        assert not declared(target)  # Wrong physical path.
        (root / "lib.rs").write_text(valid, encoding="utf-8")
        assert declared(target)
        (root / "orphan.rs").write_text("", encoding="utf-8")
        assert not declared(root / "orphan.rs")
        assert not declared(root / "not_present.rs")
        linked = root / "linked.rs"
        linked.symlink_to(target)
        (root / "lib.rs").write_text('#[path = "linked.rs"]\nmod alias;\n', encoding="utf-8")
        assert not declared(linked)
    print("   ok: 15 path syntax cases and 6 same-directory parent/target cases")


def main():
    if sys.argv[1:] == ["--cases"]:
        cases()
        return 0
    if len(sys.argv) == 2:
        return 0 if declared(Path(sys.argv[1])) else 1
    print("usage: paths.py --cases | path/to/file.rs", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
