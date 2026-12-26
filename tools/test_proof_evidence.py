# SPDX-License-Identifier: Apache-2.0
"""Offline validation, semantic-scope overclaim, and local byte-path regressions."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import proof_evidence as e

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'evidence/cat-independent-recheck-v1.json'


def leaves(value, path=()):
    if isinstance(value, dict):
        for key, child in value.items():
            yield from leaves(child, path + (key,))
    elif isinstance(value, list) and value:
        for i, child in enumerate(value):
            yield from leaves(child, path + (i,))
    else:
        yield path, value


def mutate(value, path, replaced):
    clone = copy.deepcopy(value)
    item = clone
    for key in path[:-1]:
        item = item[key]
    item[path[-1]] = replaced
    return clone


class RecordTests(unittest.TestCase):
    def test_shipped_manifest_matches_pinned_policy(self):
        record = e.load_record(MANIFEST)
        e.validate_record(record)
        self.assertEqual(record['scope']['kernel_mode'], 'both')
        self.assertIsNone(record['scope']['total'])

    def test_every_scalar_or_empty_list_leaf_mutation_is_refused(self):
        record = e.load_record(MANIFEST)
        roster = list(leaves(record))
        self.assertGreaterEqual(len(roster), 40)
        for path, value in roster:
            if type(value) is bool:
                replace = not value
            elif type(value) is int:
                replace = value + 1
            elif type(value) is str:
                replace = value + '-changed'
            elif value is None:
                replace = True
            else:
                replace = ['unexpected']
            with self.subTest(path=path), self.assertRaises(e.EvidenceError):
                e.validate_record(mutate(record, path, replace))

    def test_explicit_scope_overclaims_rejected(self):
        record = e.load_record(MANIFEST)
        for field, value in {
            'kernel_mode': 'judge', 'used_axioms': ['Prim.Axiom.lem'],
            'native_extensions': [], 'termination_proved': True,
            'total': 'proved', 'compiler_executable_verified': True,
            'source_to_mir_verified': True, 'hostile_compiler_sandbox_established': True,
            'original_decoder_independently_rechecked': True,
            'may_panic': 0, 'no_axiom_listings': 2.0,
        }.items():
            with self.subTest(field=field), self.assertRaises(e.EvidenceError):
                e.validate_record(mutate(record, ('scope', field), value))

    def test_missing_and_extra_fields_at_every_object_level(self):
        record = e.load_record(MANIFEST)
        objects = [((), record)] + [((key,), v) for key, v in record.items() if isinstance(v, dict)]
        for prefix, value in objects:
            for field in value:
                altered = copy.deepcopy(record)
                target = altered if not prefix else altered[prefix[0]]
                del target[field]
                with self.subTest(path=prefix + (field,)), self.assertRaises(e.EvidenceError):
                    e.validate_record(altered)
            altered = copy.deepcopy(record)
            target = altered if not prefix else altered[prefix[0]]
            target['unknown'] = 'unexpected'
            with self.subTest(unknown=prefix), self.assertRaises(e.EvidenceError):
                e.validate_record(altered)

    def test_schema_wrong_types_and_stale_source(self):
        record = e.load_record(MANIFEST)
        for version in (True, 1.0, '1', None):
            with self.subTest(version=version), self.assertRaises(e.EvidenceError):
                e.validate_record(mutate(record, ('schema_version',), version))
        with self.assertRaises(e.EvidenceError):
            e.validate_record(mutate(record, ('release','source_commit'), 'a1721a0bf18be08a250ab8b7156da6667a13b030'))
        with self.assertRaises(e.EvidenceError):
            e.validate_record(mutate(record, ('run','job_id'), '159327559405'))

    def test_duplicate_nonfinite_non_utf8_and_oversize_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'bad.json'
            examples = [b'{"schema_version":1,"schema_version":1}',
                        b'{"nested":{"x":true,"x":true}}',
                        b'{"\\u0078":1,"x":1}',
                        b'{"x":NaN}', b'{"x":Infinity}', b'{"x":-Infinity}',
                        b'{"x":' + b'9' * 5000 + b'}', b'{"x":1.0}',
                        b'\xff', b'\xef\xbb\xbf{}', b'{} trailing',
                        b'[' * 5000 + b']' * 5000,
                        b' ' * (e.RECORD_LIMIT + 1)]
            for i, payload in enumerate(examples):
                path.write_bytes(payload)
                with self.subTest(case=i), self.assertRaises(e.EvidenceError):
                    e.load_record(path)

    def test_json_reordering_does_not_change_record(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'record.json'
            path.write_text(json.dumps(e.load_record(MANIFEST), sort_keys=True), encoding='utf-8')
            e.validate_record(e.load_record(path))


class ByteTests(unittest.TestCase):
    def test_exact_file_roster_and_changed_missing_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'sub' / 'claim'
            path.parent.mkdir()
            raw = b'claim\x00\n'
            path.write_bytes(raw)
            mapping = {'sub/claim': hashlib.sha256(raw).hexdigest()}
            e.verify_files(root, mapping, 128)
            path.write_bytes(raw + b'x')
            with self.assertRaisesRegex(e.EvidenceError, 'SHA-256 mismatch'):
                e.verify_files(root, mapping, 128)
            path.unlink()
            with self.assertRaises(FileNotFoundError):
                e.verify_files(root, mapping, 128)

    def test_roster_does_not_read_traversal_or_symlinks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            direct = root / 'data'
            direct.write_bytes(b'x')
            mapping = {'data': hashlib.sha256(b'x').hexdigest()}
            e.verify_files(root, mapping, 1)
            for bad in ('/etc/passwd', '../outside', 'sub//x', 'sub/../x', 'sub\\x'):
                with self.subTest(path=bad), self.assertRaises(e.EvidenceError):
                    e.verify_files(root, {bad: mapping['data']}, 1)
            linked = root / 'linked'
            linked.symlink_to(direct)
            with self.assertRaises(e.EvidenceError):
                e.verify_files(root, {'linked': mapping['data']}, 1)
            sub = root / 'sub'
            sub.mkdir()
            (sub / 'data').write_bytes(b'x')
            (root / 'linked_dir').symlink_to(sub, target_is_directory=True)
            with self.assertRaises(e.EvidenceError):
                e.verify_files(root, {'linked_dir/data': mapping['data']}, 1)
            with self.assertRaises(e.EvidenceError):
                e.load_record(linked)

    def test_byte_cap_and_special_file_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'data'
            path.write_bytes(b'xx')
            with self.assertRaisesRegex(e.EvidenceError, 'exceeds'):
                e.verify_files(root, {'data': hashlib.sha256(b'xx').hexdigest()}, 1)
            with self.assertRaises(e.EvidenceError):
                e.load_record(root)
            if hasattr(__import__('os'), 'mkfifo'):
                __import__('os').mkfifo(root / 'pipe')
                with self.assertRaises(e.EvidenceError):
                    e.load_record(root / 'pipe')

    def test_real_local_git_checkout_pin_and_dirty_rejection(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            def git(*args):
                return subprocess.check_output(['git','-C',str(repo),*args], stderr=subprocess.DEVNULL).decode('ascii').strip()
            git('init')
            git('config', 'user.name', 'Evidence fixture')
            git('config', 'user.email', 'evidence-fixture@example.invalid')
            raw = b'example'; (repo/'claim').write_bytes(raw); (repo/'other').write_bytes(b'old')
            git('add','claim','other'); git('commit','-m','fixture')
            commit = git('rev-parse','HEAD')
            mapping = {'claim': hashlib.sha256(raw).hexdigest()}
            e.verify_checkout(repo, commit, mapping)
            with self.assertRaisesRegex(e.EvidenceError, 'not the pinned'):
                e.verify_checkout(repo, '0' * 40, mapping)
            # A tracked change outside the roster is still not a clean checkout.
            (repo/'other').write_bytes(b'dirty')
            with self.assertRaises(e.EvidenceError):
                e.verify_checkout(repo, commit, mapping)
            # Git diff alone can hide this dirty tracked path. Reject index
            # flags before trusting even Git's reported tracked cleanliness.
            for flag, clear in (('--assume-unchanged', '--no-assume-unchanged'),
                                ('--skip-worktree', '--no-skip-worktree')):
                git('update-index', flag, 'other')
                with self.subTest(index_flag=flag), self.assertRaisesRegex(e.EvidenceError, 'index flags'):
                    e.verify_checkout(repo, commit, mapping)
                git('update-index', clear, 'other')


class CliTests(unittest.TestCase):
    def invoke(self, *args, selector=e.MANIFEST_SELECTOR, cwd=None, tool=None):
        tool = tool or ROOT/'tools/proof_evidence.py'
        return subprocess.run([sys.executable, str(tool), selector, *args],
                              capture_output=True, text=True, timeout=10, cwd=cwd)

    def test_record_only_output_disclaims_fresh_proof_and_byte_validation(self):
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report['status'], 'historical-record-integrity-matched')
        self.assertEqual(report['artifact_bytes'], 'not-checked')
        self.assertEqual(report['source_roster_bytes'], 'not-checked')
        self.assertEqual(report['source_tracked_diff'], 'not-checked')
        self.assertIs(report['proof_rechecked_now'], False)
        self.assertIs(report['semantic_equivalence_checked_now'], False)
        self.assertIs(report['remote_ci_attestation_verified_now'], False)

    def test_cli_refuses_paths_instead_of_the_fixed_selector(self):
        with tempfile.TemporaryDirectory() as directory:
            alternate = Path(directory) / 'record.json'
            alternate.write_bytes(MANIFEST.read_bytes())  # Valid bytes, wrong path.
            for selector in (str(alternate), str(MANIFEST), '../record.json',
                             'evidence/../evidence/cat-independent-recheck-v1.json',
                             'evidence/other.json'):
                with self.subTest(selector=selector):
                    result = self.invoke(selector=selector)
                    self.assertEqual(result.returncode, 2)
                    self.assertEqual(result.stdout, '')
                    self.assertIn('invalid choice', result.stderr)

    def test_cli_uses_its_own_worktree_not_current_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            other = Path(directory)
            conflicting = other / e.MANIFEST_SELECTOR
            conflicting.parent.mkdir()
            conflicting.write_text('not the real manifest', encoding='utf-8')
            result = self.invoke(cwd=other)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)['status'],
                             'historical-record-integrity-matched')

    def test_cli_refuses_symlinked_record_and_roster_directory(self):
        # Exercise the actual executable in a fresh ordinary trusted fixture.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / 'trusted'
            tool = root / 'tools/proof_evidence.py'
            tool.parent.mkdir(parents=True)
            tool.write_bytes((ROOT/'tools/proof_evidence.py').read_bytes())
            manifest = root / e.MANIFEST_SELECTOR
            manifest.parent.mkdir()
            external = Path(directory) / 'external'
            external.mkdir()
            target = external / manifest.name
            target.write_bytes(MANIFEST.read_bytes())
            manifest.write_bytes(target.read_bytes())
            self.assertEqual(self.invoke(tool=tool).returncode, 0)
            manifest.unlink()
            manifest.symlink_to(target)
            file_result = self.invoke(tool=tool)
            self.assertEqual(file_result.returncode, 1)
            self.assertEqual(file_result.stdout, '')
            self.assertIn('nonordinary source or artifact path', file_result.stderr)
            manifest.unlink()
            manifest.parent.rmdir()
            manifest.parent.symlink_to(external, target_is_directory=True)
            dir_result = self.invoke(tool=tool)
            self.assertEqual(dir_result.returncode, 1)
            self.assertEqual(dir_result.stdout, '')
            self.assertIn('nonordinary source or artifact path', dir_result.stderr)

    def test_requested_artifact_or_source_bytes_must_be_present(self):
        with tempfile.TemporaryDirectory() as directory:
            for flag in ('--artifact-root', '--source-root'):
                result = self.invoke(flag, directory)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, '')
                self.assertIn('failed', result.stderr)


if __name__ == '__main__':
    unittest.main()
