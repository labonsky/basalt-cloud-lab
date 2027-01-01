import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import model_archive as archive


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.lab = root / "models"
        self.cold = root / "cold"
        self.receipts = root / "receipts"
        self.lab.mkdir()
        self.cold.mkdir()
        self.enterContext(patch.multiple(archive, MODELS=self.lab, COLD=self.cold,
                                         RECEIPTS=self.receipts))
        self.check = self.enterContext(patch.object(archive, "check_mount"))
        self.name = Path("family/pack.gguf")
        self.source = self.lab / self.name
        self.target = self.cold / self.name
        self.source.parent.mkdir()
        self.source.write_bytes(b"weights")

    def test_receipt_skips_cold_even_when_offline(self):
        archive.archive(self.name)
        self.assertEqual(self.target.read_bytes(), b"weights")
        self.check.assert_called()
        self.check.reset_mock()
        self.cold.rename(self.cold.with_name("offline"))
        archive.archive(str(self.name))
        self.check.assert_not_called()
        self.assertFalse(self.cold.exists())

    def test_changed_source_cannot_replace_archive(self):
        archive.archive(self.name)
        self.source.write_bytes(b"different weights")
        with self.assertRaises((ValueError, OSError)):
            archive.archive(self.name)
        self.assertEqual(self.target.read_bytes(), b"weights")
        self.assertEqual(self.source.read_bytes(), b"different weights")

    def test_new_copy_with_same_name_and_bytes_needs_fresh_verification(self):
        archive.archive(self.name)
        replacement = self.source.with_suffix(".part")
        replacement.write_bytes(self.source.read_bytes())
        replacement.replace(self.source)
        self.target.unlink()
        archive.archive(self.name)
        self.assertEqual(self.target.read_bytes(), b"weights")

    def test_unverified_pack_must_match_publisher_before_cold_access(self):
        with self.assertRaisesRegex(ValueError, "publisher"):
            archive.archive(self.name, publisher_digest=lambda: "wrong")
        self.check.assert_not_called()

    def test_matching_archive_is_reused_without_publication(self):
        self.target.parent.mkdir()
        self.target.write_bytes(b"weights")
        before = self.target.stat()
        with patch("model_archive.os.link") as publish:
            archive.archive(self.name)
            publish.assert_not_called()
        self.assertEqual(before.st_ino, self.target.stat().st_ino)
        self.check.reset_mock()
        archive.archive(self.name)
        self.check.assert_not_called()

    def test_unsafe_or_incomplete_sources(self):
        (self.lab / "alias.gguf").symlink_to(self.source)
        (self.lab / "pack.gguf.part").write_bytes(b"partial")
        for name in (self.source, "../models/family/pack.gguf", "alias.gguf", "pack.gguf.part"):
            with self.subTest(name=name), self.assertRaises((ValueError, OSError)):
                archive.archive(name)
        self.assertEqual(list(self.cold.iterdir()), [])

    def test_wrong_mount_stops_before_writing(self):
        self.check.side_effect = OSError("wrong export")
        with self.assertRaises(OSError):
            archive.archive(self.name)
        self.assertEqual(list(self.cold.iterdir()), [])
        self.check.side_effect = None
        archive.archive(self.name)
        self.assertEqual(self.target.read_bytes(), b"weights")

    def test_failed_publication_leaves_no_file_and_can_retry(self):
        with patch("model_archive.os.link", side_effect=OSError("publication failed")):
            with self.assertRaises(OSError):
                archive.archive(self.name)
        self.assertFalse(any(p.is_file() for p in self.cold.rglob("*")))
        archive.archive(self.name)
        self.assertEqual(self.target.read_bytes(), b"weights")

    def test_bad_readback_cannot_publish_or_record_success(self):
        with patch("model_archive.shutil.copyfileobj", side_effect=lambda src, out, n: out.write(b"bad")):
            with self.assertRaisesRegex(ValueError, "checksum"):
                archive.archive(self.name)
        self.assertFalse(self.target.exists())
        self.assertFalse(self.receipts.exists())

    def test_destination_link_cannot_escape_cold(self):
        (self.cold / "family").symlink_to(self.lab)
        with self.assertRaises(OSError):
            archive.archive(self.name)
        self.assertFalse(self.receipts.exists())

    def test_racing_writer_wins_without_overwrite(self):
        link = archive.os.link

        def publish(*args, **kwargs):
            self.target.write_bytes(b"other model")
            return link(*args, **kwargs)

        with patch("model_archive.os.link", side_effect=publish), self.assertRaises(FileExistsError):
            archive.archive(self.name)
        self.assertEqual(self.target.read_bytes(), b"other model")
        self.assertFalse(self.receipts.exists())


class MountTest(unittest.TestCase):
    def test_exact_export_and_open_mount_required(self):
        root = str(archive.COLD)
        fstab = f"nas:/mnt/user/models {root} nfs rw,vers=4.2 0 0"
        for mount, kind, source, valid in (
                (42, "nfs4", "nas:/mnt/user/models", True),
                (43, "nfs4", "nas:/mnt/user/models", False),
                (42, "autofs", "systemd-1", False),
                (42, "nfs4", "other:/mnt/user/models", False),
                (42, "nfs4", "nas:/mnt/user/models-warm", False)):
            info = f"{mount} 2 0:1 / {root} rw - {kind} {source} rw"
            with self.subTest(info=info), patch.object(Path, "read_text",
                    side_effect=[fstab, "mnt_id: 42", info]):
                if valid:
                    archive.check_mount(5)
                else:
                    with self.assertRaises(OSError):
                        archive.check_mount(5)


class InstallerTest(unittest.TestCase):
    def test_failure_retains_pack_and_retry_uses_the_receipt(self):
        import hashlib
        import json
        from types import SimpleNamespace
        import basalt

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        models, cold = root / "models", root / "cold"
        cold.mkdir()
        (root / "tools/bin").mkdir(parents=True)
        (root / "tools/bin/uv").touch()
        pack = models / "demo.basalt"
        data = b"demo"
        metadata = {"sha": "rev", "siblings": [{"rfilename": pack.name, "size": len(data),
                    "lfs": {"sha256": hashlib.sha256(data).hexdigest()}}]}

        def mock_run(*args, **kwargs):
            if args[0] == "curl":
                args[-2].write_bytes(data)

        with (patch.multiple(basalt, ROOT=root, APP=root, KEY=root / "key",
                             MODELS={"demo": ("repo", pack)}),
              patch.multiple(archive, MODELS=models, COLD=cold, RECEIPTS=root / "receipts"),
              patch.object(basalt, "active", return_value=False),
              patch.object(basalt.shutil, "disk_usage", return_value=SimpleNamespace(free=10 * 2**30)),
              patch.object(basalt, "output", return_value=json.dumps(metadata)) as metadata_fetch,
              patch.object(basalt, "run", side_effect=mock_run),
              patch.object(archive, "check_mount", side_effect=[OSError("offline"), None]) as mount,
              patch("builtins.print") as log):
            with self.assertRaisesRegex(SystemExit, "Cold archive incomplete"):
                basalt.install("demo")
            self.assertFalse(any("Installed." in str(c) for c in log.call_args_list))
            self.assertEqual(pack.read_bytes(), data)
            basalt.install("demo")
            basalt.install("demo")
            self.assertEqual(metadata_fetch.call_count, 2)
            self.assertEqual(sum(call.args[0] == "curl" for call in basalt.run.call_args_list), 1)
            self.assertEqual(mount.call_count, 2)
            self.assertEqual((cold / pack.name).read_bytes(), data)
