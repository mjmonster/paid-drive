"""The backup made before every update: complete, restorable with plain tar, and quick while the site is in use."""

from pathlib import Path
import os
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest

from scripts.backup import create_backup


class BackupTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.database, self.content = self.root / "site.sqlite3", self.root / "content"
        self.content.mkdir()
        (self.content / "page.json").write_text("page", "utf-8")
        self.con = sqlite3.connect(self.database)
        self.addCleanup(self.con.close)
        self.con.execute("PRAGMA journal_mode=WAL")   # as the site runs
        self.con.execute("CREATE TABLE photos (data BLOB)")
        self.con.execute("CREATE TABLE visits (n INTEGER)")
        self.con.commit()

    def add_photos(self, count, data):
        self.con.executemany("INSERT INTO photos VALUES (?)", [(data,)] * count)
        self.con.commit()

    def restored(self, archive):
        with tarfile.open(archive, "r:gz") as tar:
            self.assertEqual(tar.extractfile("content/page.json").read(), b"page")
            tar.extract("data/paiddrive.sqlite3", self.root / "restored", filter="data")
        con = sqlite3.connect(self.root / "restored/data/paiddrive.sqlite3")
        self.addCleanup(con.close)
        return con

    def test_photos_are_stored_without_compressing_them_again(self):
        """Compressing photos took minutes of every deploy and saved almost nothing."""
        self.add_photos(4, bytes(500_000))   # would shrink to almost nothing if it were compressed
        archive = create_backup(self.database, self.content, self.root / "backup.tar.gz")
        self.assertGreater(archive.stat().st_size, 2_000_000)
        rows = self.restored(archive).execute("SELECT count(*), sum(length(data)) FROM photos").fetchone()
        self.assertEqual(rows, (4, 2_000_000))

    def test_visitors_writing_meanwhile_do_not_start_the_copy_again(self):
        self.add_photos(60, os.urandom(1_000_000))
        finished, stop = threading.Event(), threading.Event()

        def visit():
            con = sqlite3.connect(self.database, timeout=30)
            while not stop.is_set():
                con.execute("INSERT INTO visits VALUES (1)")
                con.commit()
            con.close()

        def back_up():
            create_backup(self.database, self.content, self.root / "backup.tar.gz")
            finished.set()

        visitor, backup = threading.Thread(target=visit), threading.Thread(target=back_up)
        visitor.start()
        backup.start()
        in_time = finished.wait(10)
        stop.set()   # without writes even a copy that kept starting over can end
        visitor.join()
        backup.join()
        self.assertTrue(in_time, "the copy kept starting over")
        self.assertEqual(self.restored(self.root / "backup.tar.gz").execute("SELECT count(*) FROM photos").fetchone(), (60,))

    def test_the_command_reports_size_and_time(self):
        self.add_photos(4, bytes(500_000))
        result = subprocess.run([sys.executable, "-m", "scripts.backup", "--database", self.database, "--content", self.content,
                                 "--output", self.root / "backup.tar.gz"], capture_output=True, text=True, timeout=60,
                                cwd=Path(__file__).resolve().parents[1])
        self.assertRegex(result.stdout, r"Backup created: \S+backup\.tar\.gz \(2\.\d MB in \d+\.\ds\)", result.stderr)


if __name__ == "__main__":
    unittest.main()
