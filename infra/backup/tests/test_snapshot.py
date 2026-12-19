from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import gzip
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest

BASE = Path(__file__).resolve().parents[1]


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.out = self.data / "out"
        self.out.mkdir()
        self.gps = self.data / "gps.sqlite3"
        for path in (self.gps, self.data / "eta-shadow.sqlite3"):
            with closing(sqlite3.connect(path)) as db:
                db.execute("CREATE TABLE points(id INTEGER PRIMARY KEY)")
        (self.data / "eta-evaluation.json").write_text("{}")
        self.command = [sys.executable, BASE / "snapshot.py", "--data", self.data,
                        "--output", self.out]

    def test_online(self):
        ready = threading.Event()
        stop = threading.Event()

        def writer():
            with closing(sqlite3.connect(self.gps)) as db:
                db.execute("PRAGMA journal_mode=WAL")
                db.executemany("INSERT INTO points VALUES (?)", ((i,) for i in range(100)))
                db.commit()
                ready.set()
                while not stop.wait(.002):
                    db.execute("INSERT INTO points DEFAULT VALUES")
                    db.commit()

        with ThreadPoolExecutor(1) as pool:
            task = pool.submit(writer)
            try:
                self.assertTrue(ready.wait(5))
                subprocess.run(self.command, check=True)
            finally:
                stop.set()
            task.result()
        self.assertEqual(len(list(self.out.iterdir())), 3)
        for file in self.out.iterdir():
            self.assertEqual(file.stat().st_mode & 0o777, 0o600)
            if file.suffix == ".json":
                self.assertEqual(file.read_text(), "{}")
                continue
            restored = self.data / file.stem
            restored.write_bytes(gzip.decompress(file.read_bytes()))
            with closing(sqlite3.connect(restored)) as db:
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
                if file.name.startswith("gps"):
                    rows = db.execute("SELECT id FROM points ORDER BY id").fetchall()
                    self.assertGreaterEqual(len(rows), 100)
                    self.assertEqual(rows, [(i,) for i in range(len(rows))])

    def test_corrupt_second_database(self):
        (self.data / "eta-shadow.sqlite3").write_bytes(b"broken database")
        result = subprocess.run(self.command, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(list(self.out.iterdir()))

    def test_rotation_and_local_pull(self):
        for day in range(1, 15):
            for template in ("gps-{}.sqlite3.gz", "eta-shadow-{}.sqlite3.gz", "eta-evaluation-{}.json"):
                (self.out / template.format(f"200001{day:02}T0000Z")).touch()
        subprocess.run(self.command, check=True)
        self.assertFalse(list(self.out.glob("*20000101*")))
        for prefix in ("gps", "eta-shadow", "eta-evaluation"):
            self.assertEqual(len(list(self.out.glob(prefix + "-*"))), 14)

        root = self.data / "CCNY Shuttle Backups"
        root.mkdir()
        for day in range(1, 18):
            (root / f"199901{day:02}T0000Z").mkdir()
        for _ in range(2):
            subprocess.run(["/bin/bash", BASE / "pull_backups.sh", "--local", self.out],
                           env=dict(os.environ, HOME=str(self.data)), check=True)
        self.assertEqual(len(list(root.glob("*Z"))), 30)
        self.assertFalse((root / "19990101T0000Z").exists())
        self.assertEqual(len(list(root.glob("*Z/*"))), 42)
        self.assertEqual((root / "pull.log").read_text().count(": OK"), 42)

    def test_remote_pull_all_pending_files(self):
        self.check_remote_pull(False)

    def test_remote_pull_with_sudo(self):
        self.check_remote_pull(True)

    def check_remote_pull(self, sudo):
        config = self.data / ".config"
        config.mkdir()
        (config / "ccny-shuttle-backup.env").write_text(
            f"REMOTE_DIR='{self.out}'\nREMOTE_USER=stub\nHOST=stub\nKEY=stub\n"
            + ("REMOTE_SUDO=1\n" if sudo else "")
        )
        ssh = self.data / "ssh"
        ssh.write_text("""#!/bin/bash
set -eu
# Emulate SSH buffering stdin even when the remote command ignores it.
cat >> "$HOME/forwarded"
sha256sum() { shasum -a 256 "$@"; }
echo "${!#}" >> "$HOME/commands"
sudo() {
    [[ $1 == -n ]]
    shift
    if [[ $1 == sh && $2 == -c ]]; then
        (eval "$3")
    else
        "$@"
    fi
}
eval "${!#}" < "$HOME/forwarded"
""")
        ssh.chmod(0o700)
        env = dict(os.environ, HOME=str(self.data), PATH=f"{self.data}:{os.environ['PATH']}")
        root = self.data / "CCNY Shuttle Backups"
        env.pop("REMOTE_SUDO", None)
        for days in ((1,), (2, 3)):
            expected = {}
            for day in days:
                stamp = f"200001{day:02}T0000Z"
                for name in (f"gps-{stamp}.sqlite3.gz", f"eta-shadow-{stamp}.sqlite3.gz",
                             f"eta-evaluation-{stamp}.json"):
                    (self.out / name).write_text(name)
                    expected[root / stamp / name] = name
            result = subprocess.run(["/bin/bash", BASE / "pull_backups.sh"],
                                    env=env, input=b"caller input")
            log = (root / "pull.log").read_text()
            self.assertEqual(result.returncode, 0, log)
            self.assertEqual([p.name for p in expected if not p.exists()], [])
            self.assertEqual((self.data / "forwarded").read_bytes(), b"")
            commands = (self.data / "commands").read_text().splitlines()
            if sudo:
                self.assertTrue(commands[0].startswith("sudo -n sh -c 'cd "))
                self.assertTrue(all(cmd.startswith("sudo -n ") for cmd in commands))
            else:
                self.assertFalse(any("sudo" in cmd for cmd in commands))
            for path, name in expected.items():
                self.assertEqual(path.read_text(), name)
                self.assertIn(f"{name}: OK", log)
