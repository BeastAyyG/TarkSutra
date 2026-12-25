#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Validate the historical cat recheck record against a deliberately narrow policy.

This is a byte/evidence integrity check, NOT an AnTT proof checker, signature
verifier, theorem-equivalence test, or assurance about new source. The policy
and record are trusted reviewable code; changing both requires independent
review of the original evidence. No network access is performed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
import subprocess
import sys

SOURCE = '249675a02b25415ae6456af04810283c08f3bc27'
RECORD_LIMIT = 64 * 1024
MAX_JSON_DEPTH = 32
ARTIFACT_LIMIT = 512 * 1024 * 1024
CLAIM_LIMIT = 1024 * 1024
# This stage owns exactly one trusted historical record. A selector is not
# a local filesystem path; the CLI never opens arbitrary caller-chosen JSON.
MANIFEST_SELECTOR = 'evidence/cat-independent-recheck-v1.json'

# Exact bytes at the published source commit. The first and fourth digests
# also appear in the original successful job's terminal sha256sum output;
# the other three were independently hashed from that pinned source tree.
SOURCE_FILES = {
    'rattle/bootstrap/recheck/claims/cat.antt': 'fea7cdbf1c84fc667b3755ffd350bbc08651c9536ad0b3711352b8705a28ca69',
    'rattle/bootstrap/recheck/claims/cat.same': '2c187f2819594372582fa09955ff00523ab406a298fe20e8eb93f63fde51d4b5',
    'rattle/bootstrap/recheck/claims/cat.crates': '3e34e25f417a47ad1a6e8f709c33da75fcef9c786b3e5c2c69b3ab92de64319d',
    'rattle/tests/programs/cat/specs/Lib.antt': '5b0b9724007138906aff7671d93ba10f59c68e980eba481f3b1faed7fedc6d8e',
    'rattle/bootstrap/recheck/recheck.sh': 'ea9e1a8a5917ee57cc99303ef5791de90db65f76b24df0cc39ddb3e10fdce83f',
}
# Fixed local filenames for OPTIONAL actual-byte validation. The historical
# run printed these digests; the job's generated proof/listing/ELF files were
# not retained as downloadable release assets. Never imply bytes were seen by
# this validator merely because a digest appears in the manifest.
ARTIFACTS = {
    'tarksutra-linux-x86_64.tar.gz': 'bfd387657ce367ef78f5fecd183ecd35eee676e57f8359dd960c8613d72195ee',
    'rattle': 'f4d876899f2d9836f8f09e56bfcf66f4159ca0611248b1d97a76530cc70f2a75',
    'producer-cat': 'ba81ad48646e243bb6ae3655d46ead153eefb3381e969db2b43f7eed4635f84f',
    'antt': '29684b6d6f71b1d287dc106effeb9253d537441d5547bb7184c321e026815132',
    'antt-core': '2b36b01c8db0363faada31270b86bfc33b77700fd3fb68cbe3d74eca398b2d0a',
    'final.core.antt': 'a315a59f5912f49e74919684255454094dabc86d1c43d8c24b9b0c461804a3ff',
    'final.listing': 'f3f425077242021509baaa6448073ffb06866101d0f92f4acb5103ff48976a3c',
    'cat-rechecked': '0080694689a2e473c71d97c4c2d52a2aa159cec38bc2785989688911513be679',
}
EXPECTED = {
    'schema_version': 1,
    'record_kind': 'historical_cat_independent_recheck',
    'release': {'tag': 'v0.1.0-preview.1', 'source_commit': SOURCE,
                'archive_sha256': ARTIFACTS['tarksutra-linux-x86_64.tar.gz'],
                'compiler_sha256': ARTIFACTS['rattle']},
    'run': {'id': 51552451077, 'job_id': 159327559405,
            'url': 'https://github.com/BeastAyyG/TarkSutra/actions/runs/51552451077/job/159327559405',
            'producer_source_commit': SOURCE, 'verifier_source_commit': SOURCE,
            'observed_date_utc': '2026-12-24', 'conclusion': 'success'},
    'scope': {'program': 'original upstream cat example',
              'target_model': 'x86_64 Linux',
              'claim_type': 'Inputs -> Claim {0,0}',
              'kernel_mode': 'both',
              'native_extensions': ['nat', 'char', 'string'],
              'allowed_axioms': ['Prim.Axiom.lem', 'Prim.Axiom.ac'],
              'used_axioms': [], 'no_axiom_listings': 2,
              'source_claim_comparison': 'passed',
              'always': 'AlwaysOfCalls Copying',
              'ensures': 'EndsOfCalls Copying and Exits status calls',
              'may_panic': False, 'total': None, 'detaches': True, 'limit': None,
              'termination_proved': False,
              'compiler_executable_verified': False,
              'source_to_mir_verified': False,
              'hostile_compiler_sandbox_established': False,
              'original_decoder_independently_rechecked': False},
    'oracle': {'embedded_nul': 'passed', 'empty_input': 'passed'},
    'source_file_sha256': SOURCE_FILES,
    'artifact_sha256': ARTIFACTS,
}


class EvidenceError(ValueError):
    """A malformed, changed, or unsupported record or local byte source."""


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise EvidenceError('duplicate JSON field')
        result[key] = value
    return result


def _nonfinite(_value):
    raise EvidenceError('nonfinite JSON number')


def _bounded_int(value):
    # The schema contains only small integer identifiers. Avoid Python's
    # version-dependent huge-integer conversion behavior.
    if len(value) > 20:
        raise EvidenceError('JSON integer exceeds schema size limit')
    return int(value)


def _no_float(_value):
    raise EvidenceError('JSON floating-point values are unsupported')


def _ordinary_path(root: Path, name: str) -> Path:
    """Reject traversal, special files and symlinked roster-relative components."""
    p = PurePosixPath(name)
    if (not name or p.is_absolute() or '\\' in name or name != p.as_posix()
            or any(part in {'', '.', '..'} for part in p.parts)):
        raise EvidenceError('unsupported relative path')
    if root.is_symlink() or not root.is_dir():
        raise EvidenceError('root must be an ordinary directory')
    parent = root.resolve(strict=True)
    for i, part in enumerate(p.parts):
        parent /= part
        kind = parent.lstat().st_mode
        wanted = stat.S_ISREG if i == len(p.parts) - 1 else stat.S_ISDIR
        if not wanted(kind):
            raise EvidenceError('nonordinary source or artifact path')
    return parent


def _open_regular(path: Path):
    # Never block on an accidental FIFO or follow a final symlink. This is
    # still not a sandbox against concurrent malicious filesystem mutation.
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode):
        raise EvidenceError('expected ordinary file')
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    fd = os.open(path, flags)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise EvidenceError('expected ordinary file')
        result = os.fdopen(fd, 'rb')
    except BaseException:
        os.close(fd)
        raise
    return result


def _bound_json_depth(raw: bytes):
    # Bound parser stack consumption before parsing nested untrusted JSON.
    # Quotes and escapes inside strings are opaque to this structural check;
    # full syntax validation still belongs to json.loads.
    depth = 0
    in_string = escaped = False
    for byte in raw:
        if in_string:
            if escaped:
                escaped = False
            elif byte == 92:  # backslash
                escaped = True
            elif byte == 34:  # quote
                in_string = False
        elif byte == 34:
            in_string = True
        elif byte in (91, 123):  # [ {
            depth += 1
            if depth > MAX_JSON_DEPTH:
                raise EvidenceError('manifest exceeds nesting limit')
        elif byte in (93, 125):  # ] }
            depth -= 1
            if depth < 0:
                raise EvidenceError('invalid JSON structure')
    if depth or in_string:
        raise EvidenceError('invalid JSON structure')


def load_record(path: Path):
    with _open_regular(path) as stream:
        raw = stream.read(RECORD_LIMIT + 1)
    if len(raw) > RECORD_LIMIT:
        raise EvidenceError('manifest exceeds size limit')
    _bound_json_depth(raw)
    try:
        return json.loads(raw.decode('utf-8', 'strict'), object_pairs_hook=_unique_object,
                          parse_constant=_nonfinite, parse_int=_bounded_int, parse_float=_no_float)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise EvidenceError('invalid JSON manifest') from exc


def _exact(actual, expected, path='$'):
    # bool is a subclass of int in Python; ordinary dict equality would accept
    # true in place of schema_version=1, and 1 in place of a boolean.
    if type(actual) is not type(expected):
        raise EvidenceError(f'{path}: incorrect field type')
    if type(expected) is dict:
        if actual.keys() != expected.keys():
            raise EvidenceError(f'{path}: missing or unknown field')
        for key, value in expected.items():
            _exact(actual[key], value, path + '.' + key)
    elif type(expected) is list:
        if len(actual) != len(expected):
            raise EvidenceError(f'{path}: unexpected list length')
        for i, value in enumerate(expected):
            _exact(actual[i], value, f'{path}[{i}]')
    elif actual != expected:
        raise EvidenceError(f'{path}: unsupported or changed value')


def validate_record(record):
    _exact(record, EXPECTED)


def _sha256(path: Path, cap: int):
    h = hashlib.sha256()
    count = 0
    with _open_regular(path) as stream:
        if os.fstat(stream.fileno()).st_size > cap:
            raise EvidenceError('file exceeds validation limit')
        while chunk := stream.read(1024 * 1024):
            count += len(chunk)
            if count > cap:
                raise EvidenceError('file exceeds validation limit')
            h.update(chunk)
    return h.hexdigest()


def verify_files(root: Path, mapping: dict[str, str], cap: int):
    """Byte checks of only the fixed roster; never execute any artifact."""
    for name, expected in mapping.items():
        path = _ordinary_path(root, name)
        if _sha256(path, cap) != expected:
            raise EvidenceError(f'{name}: SHA-256 mismatch')


def _git(repo: Path, *args: str):
    # Ignore ambient Git redirection and user configuration, use no shell,
    # and never lazily fetch from partial clones. Trusted local checkout only.
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
               GIT_NO_LAZY_FETCH='1', GIT_NO_REPLACE_OBJECTS='1', GIT_TERMINAL_PROMPT='0',
               GIT_OPTIONAL_LOCKS='0')
    try:
        result = subprocess.run(['git', '-c', 'core.fsmonitor=false', '-C', str(repo), *args], env=env,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=60, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise EvidenceError('Git checkout check failed (wrong or dirty source)') from exc
    return result.stdout.decode('utf-8', 'strict').rstrip('\n')


def verify_checkout(repo: Path, commit: str, mapping: dict[str, str]):
    if repo.is_symlink() or not repo.is_dir():
        raise EvidenceError('source must be an ordinary local checkout')
    root = repo.resolve(strict=True)
    if Path(_git(root, 'rev-parse', '--show-toplevel')).resolve() != root:
        raise EvidenceError('source must be the Git checkout root')
    if _git(root, 'rev-parse', '--verify', 'HEAD') != commit:
        raise EvidenceError('source checkout is not the pinned release commit')
    # No claim about untracked or ignored data is made. The tracked checkout
    # and the explicit roster must match; actual proofs are NOT run here.
    entries = _git(root, 'ls-files', '-v', '-z').split('\x00')
    if any(not entry.startswith('H ') for entry in entries if entry):
        raise EvidenceError('unsupported Git index flags (hidden/skip-worktree or conflicted paths)')
    _git(root, 'diff', '--quiet', '--no-ext-diff', '--no-textconv', 'HEAD', '--')
    verify_files(root, mapping, CLAIM_LIMIT)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', choices=(MANIFEST_SELECTOR,),
                        help='fixed checked-in historical record selector')
    parser.add_argument('--source-root', type=Path, help='optional exact released, clean tracked Git checkout')
    parser.add_argument('--artifact-root', type=Path, help='optional complete fixed artifact roster (actual byte check)')
    args = parser.parse_args(argv)
    try:
        # The fixed selector above preserves the documented syntax; do not
        # derive a filesystem path from CLI text or the working directory.
        root = Path(__file__).resolve(strict=True).parents[1]
        manifest = _ordinary_path(root, MANIFEST_SELECTOR)
        validate_record(load_record(manifest))
        if args.source_root is not None:
            verify_checkout(args.source_root, SOURCE, SOURCE_FILES)
        if args.artifact_root is not None:
            verify_files(args.artifact_root, ARTIFACTS, ARTIFACT_LIMIT)
    except (EvidenceError, OSError, UnicodeError) as exc:
        print(f'evidence integrity check failed: {exc}', file=sys.stderr)
        return 1
    print(json.dumps({
        'status': 'historical-record-integrity-matched',
        'record_kind': EXPECTED['record_kind'],
        'source_commit': SOURCE,
        'source_roster_bytes': 'matched' if args.source_root is not None else 'not-checked',
        'source_tracked_diff': 'clean-as-reported-by-git' if args.source_root is not None else 'not-checked',
        'artifact_bytes': 'matched' if args.artifact_root is not None else 'not-checked',
        'proof_rechecked_now': False, 'semantic_equivalence_checked_now': False,
        'remote_ci_attestation_verified_now': False,
    }, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
