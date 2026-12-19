import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from core.knowledge import ensure_index, index_status, knowledge_paths, rebuild, retrieve

class RefreshTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.folder, self.index = knowledge_paths(self.root, "documents")

    def write(self, name, content):
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder/name).write_text(content, encoding="utf-8")

    def test_fresh_empty_library(self):
        self.assertEqual(index_status(self.root, "documents")["index_state"], "missing")
        self.assertFalse(self.folder.exists())
        self.assertEqual(retrieve(self.root, "documents", "RCP"), [])
        self.assertTrue(self.index.exists())
        self.assertEqual(index_status(self.root, "documents")["index_state"], "current")

    def test_new_file_auto_index(self):
        self.write("example.txt", "RCP sintética")
        self.assertEqual(retrieve(self.root, "documents", "RCP")[0].source, "example.txt")
        self.write("other.md", "cardiopulmonar")
        self.assertEqual(index_status(self.root, "documents")["index_state"], "outdated")
        self.assertEqual(retrieve(self.root, "documents", "cardiopulmonar")[0].source, "other.md")

    def test_unchanged_does_not_rebuild(self):
        self.write("example.txt", "RCP")
        self.assertEqual(ensure_index(self.root, "documents")["index_state"], "rebuilt")
        with patch("core.knowledge._write_snapshot", side_effect=AssertionError("rebuild inesperado")):
            self.assertEqual(ensure_index(self.root, "documents")["index_state"], "current")
            self.assertTrue(retrieve(self.root, "documents", "RCP"))

    def test_same_size_and_timestamp_edit(self):
        self.write("example.txt", "AAA")
        retrieve(self.root, "documents", "AAA")
        file = self.folder/"example.txt"
        before = file.stat()
        file.write_text("BBB", encoding="utf-8")
        os.utime(file, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.assertEqual(index_status(self.root, "documents")["index_state"], "outdated")
        self.assertEqual(retrieve(self.root, "documents", "AAA"), [])
        self.assertTrue(retrieve(self.root, "documents", "BBB"))

    def test_rename(self):
        self.write("old.txt", "RCP")
        retrieve(self.root, "documents", "RCP")
        (self.folder/"old.txt").rename(self.folder/"new.txt")
        self.assertEqual(retrieve(self.root, "documents", "RCP")[0].source, "new.txt")

    def test_deletion(self):
        self.write("example.txt", "RCP")
        retrieve(self.root, "documents", "RCP")
        (self.folder/"example.txt").unlink()
        self.assertEqual(retrieve(self.root, "documents", "RCP"), [])

    def test_legacy_version_is_upgraded(self):
        self.write("example.txt", "RCP")
        self.index.parent.mkdir(parents=True)
        with sqlite3.connect(self.index) as db:
            db.execute("PRAGMA user_version=1")
        self.assertEqual(index_status(self.root, "documents")["index_state"], "needs_rebuild")
        self.assertTrue(retrieve(self.root, "documents", "RCP"))
        self.assertEqual(index_status(self.root, "documents")["index_state"], "current")

    def test_future_version_not_overwritten(self):
        self.index.parent.mkdir(parents=True)
        with sqlite3.connect(self.index) as db:
            db.execute("PRAGMA user_version=999")
        with self.assertRaises(ValueError):
            ensure_index(self.root, "documents")
        with sqlite3.connect(self.index) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 999)

    def test_failed_scan_does_not_use_old_index(self):
        self.write("old.txt", "RCP")
        rebuild(self.root, "documents")
        old = self.index.read_bytes()
        (self.folder/"invalid.txt").write_bytes(b"\xff")
        with self.assertRaises(ValueError):
            retrieve(self.root, "documents", "RCP")
        self.assertEqual(self.index.read_bytes(), old)

    def test_corrupt_index_rebuilt(self):
        self.write("example.txt", "RCP")
        self.index.parent.mkdir(parents=True)
        self.index.write_bytes(b"corrupt")
        self.assertTrue(retrieve(self.root, "documents", "RCP"))

if __name__ == "__main__":
    unittest.main()
