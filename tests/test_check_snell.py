"""Exercise the real installer layout with in-memory Linux ZIP fixtures."""

import hashlib
from io import BytesIO
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from scripts import check_snell as snell


def package(arch, version="6.0.10", name="snell-server"):
    elf_class, machine = {"i386": (1, 3), "amd64": (2, 62), "aarch64": (2, 183)}[arch]
    header = bytearray(64)
    header[:6] = b"\x7fELF" + bytes([elf_class, 1])
    header[18:20] = machine.to_bytes(2, "little")
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(name, header + version.encode() + b"\0")
    return buf.getvalue()


def notes(version):
    return "\n".join(f"https://dl.nssurge.com/snell/snell-server-{version}-linux-{arch}.zip"
                     for arch in ("i386", "amd64", "aarch64"))


class SnellTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.script = Path(work.name) / "install-snell.sh"
        original = snell.INSTALLER.read_text(encoding="utf-8")
        self.original = re.sub(r"^SNELL_VERSION=.*$", "SNELL_VERSION=v6.0.9", original, flags=re.M)
        self.script.write_text(self.original, encoding="utf-8")
        self.script.chmod(0o755)
        self.url = snell.NOTES + ".md"
        self.remote = {self.url: (notes("v6.0.9") + "\n" + notes("v6.0.10")).encode()}
        for arch in snell.BUILDS:
            self.remote[snell.archive("v6.0.10", arch)] = package(arch)
        mock = patch.object(snell, "fetch", side_effect=self.remote.__getitem__)
        self.fetch = mock.start()
        self.addCleanup(mock.stop)

    def test_numeric_order_and_official_linux_only(self):
        extra = "\n".join([
            "### v6.1.0-beta.1",
            "### v6.1.0.2",
            "https://dl.nssurge.com/snell/snell-server-v9.0.0-macOS-arm64.zip",
            notes("v7.0.0").replace("dl.nssurge.com", "other.example"),
            notes("v8.0.0").replace(".zip", ".zip.exe"),
        ])
        self.assertEqual(snell.latest(notes("v6.0.10") + "\n" + notes("v6.0.9") + "\n" + extra), "v6.0.10")

    def test_dry_run_then_only_four_lines_change_and_repeat_is_clean(self):
        current, version, hashes = snell.check(self.script)
        self.assertEqual(self.script.read_text(), self.original)
        self.assertEqual((current, version), ("v6.0.9", "v6.0.10"))
        snell.check(self.script, apply=True)
        updated = self.script.read_text()
        self.assertTrue(self.script.stat().st_mode & 0o100)
        expected = self.original.replace("SNELL_VERSION=v6.0.9", "SNELL_VERSION=v6.0.10")
        for arch in ("amd64", "aarch64", "i386"):
            sha = hashlib.sha256(self.remote[snell.archive(version, arch)]).hexdigest()
            self.assertEqual(hashes[arch], sha)
            expected = re.sub(rf"(arch={arch}\n +sha=)[a-f0-9]+", rf"\g<1>{sha}", expected)
        self.assertEqual(updated, expected)
        self.assertEqual(snell.check(self.script, apply=True), (version, version, hashes))
        self.assertEqual(self.script.read_text(), updated)
        self.assertIn("跨主版本", snell.report("v5.0.1", version, hashes))

    def test_missing_incomplete_or_older_release_stops_before_download(self):
        for body in ("no release", notes("v5.0.1"), notes("v6.0.9") + "\n### v6.1.0",
                     notes("v6.0.9") + "\n" + notes("v6.0.10").splitlines()[0]):
            with self.subTest(body=body):
                self.remote[self.url] = body.encode()
                self.fetch.reset_mock()
                with self.assertRaises(ValueError):
                    snell.check(self.script, apply=True)
                self.fetch.assert_called_once_with(self.url)
                self.assertEqual(self.script.read_text(), self.original)

    def test_corrupt_or_mismatched_last_archive_leaves_installer_intact(self):
        for bad in (b"error", package("amd64"), package("i386", "6.0.9"), package("i386", name="../snell-server")):
            self.remote[snell.archive("v6.0.10", "i386")] = bad
            with self.assertRaises((ValueError, zipfile.BadZipFile)):
                snell.check(self.script, apply=True)
            self.assertEqual(self.script.read_text(), self.original)

    def test_repacked_version_requires_review(self):
        snell.check(self.script, apply=True)
        pinned = self.script.read_bytes()
        self.remote[snell.archive("v6.0.10", "i386")] += b"changed"
        with self.assertRaisesRegex(ValueError, "同版本"):
            snell.check(self.script, apply=True)
        self.assertEqual(self.script.read_bytes(), pinned)

    def test_unexpected_installer_structure_is_rejected(self):
        for changed in (self.original.replace("arch=i386", "arch=amd64"),
                        self.original.replace("sha=", "sha=oops", 1),
                        self.original + "\nSNELL_VERSION=v6.0.8\n"):
            self.script.write_text(changed)
            with self.assertRaises(ValueError):
                snell.check(self.script, apply=True)
            self.fetch.assert_not_called()
            self.assertEqual(self.script.read_text(), changed)


if __name__ == "__main__":
    unittest.main()
