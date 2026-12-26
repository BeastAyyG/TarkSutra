# SPDX-License-Identifier: Apache-2.0
import unittest
from unittest.mock import patch, Mock
from pathlib import Path
import tempfile
import compare


class RosterTests(unittest.TestCase):
    def setUp(self):
        self.data = compare.roster_expected()

    def test_valid_reference_and_boundaries(self):
        self.assertEqual(len(self.data.splitlines()), 256)
        self.assertEqual(len(compare.validate_roster(self.data)), 64)
        self.assertEqual([compare.expected(i) for i in (0,47,48,57,58,255)], [255,255,0,9,255,255])

    def test_missing_duplicate_and_reordered(self):
        rows = self.data.splitlines(keepends=True)
        for modified in (b"".join(rows[:-1]), b"".join(rows+[rows[0]]), b"".join([rows[1], rows[0], *rows[2:]])):
            with self.subTest(modified=modified[:20]), self.assertRaises(ValueError):
                compare.validate_roster(modified)

    def test_wrong_value_and_trailing_bytes(self):
        for modified in (self.data.replace(b"48,0\n", b"48,1\n"), self.data+b"\n", self.data[:-1]):
            with self.assertRaises(ValueError):
                compare.validate_roster(modified)

    def test_wrong_elf_rejected_before_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"fake"
            path.write_bytes(b"not an ELF")
            path.chmod(0o700)
            with self.assertRaises(ValueError):
                compare.compare_elf(path,self.data)

    def test_elf_mismatch_no_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"fake"
            header=bytearray(64)
            header[:7]=b"\x7fELF\x02\x01\x01"
            header[16:18]=(2).to_bytes(2,"little")
            header[18:20]=(62).to_bytes(2,"little")
            path.write_bytes(header)
            path.chmod(0o700)
            with patch("compare.subprocess.run", return_value=Mock(returncode=0, stdout=b"", stderr=b"")) as run:
                with self.assertRaisesRegex(ValueError,"byte 0"):
                    compare.compare_elf(path,self.data)
                self.assertEqual(run.call_count,1)
                self.assertEqual(run.call_args.args[0][1],b"")


if __name__ == "__main__":
    unittest.main()
