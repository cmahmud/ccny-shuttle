"""Create verified online snapshots without checkpointing live databases."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import gzip
from pathlib import Path
import re
import shutil
import sqlite3
from tempfile import TemporaryDirectory


def snapshot(data: Path, output: Path) -> None:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%MZ")
    formats = {"gps": ".sqlite3.gz", "eta-shadow": ".sqlite3.gz", "eta-evaluation": ".json"}
    with TemporaryDirectory(dir=output) as directory:
        stage = Path(directory)
        for name, suffix in formats.items():
            target = stage / f"{name}-{stamp}{suffix}"
            if suffix == ".json":
                shutil.copyfile(data / "eta-evaluation.json", target)
            else:
                uri = (data / f"{name}.sqlite3").resolve().as_uri() + "?mode=ro"
                raw = stage / name
                with closing(sqlite3.connect(raw)) as dest:
                    with closing(sqlite3.connect(uri, uri=True)) as source:
                        source.backup(dest, pages=256)
                    if dest.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                        raise ValueError(f"Integrity check failed for {name}")
                with raw.open("rb") as src, gzip.open(target, "wb") as compressed:
                    shutil.copyfileobj(src, compressed)
                raw.unlink()
            target.chmod(0o600)

        for name, suffix in formats.items():
            target = stage / f"{name}-{stamp}{suffix}"
            target.replace(output / target.name)
        for name, suffix in formats.items():
            pattern = re.compile(rf"{name}-[0-9]{{8}}T[0-9]{{4}}Z{re.escape(suffix)}")
            files = sorted(p for p in output.iterdir() if pattern.fullmatch(p.name))
            for old in files[:-14]:
                old.unlink()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default="/var/lib/ccny-shuttle")
    parser.add_argument("--output", type=Path, default="/var/backups/ccny-shuttle")
    args = parser.parse_args()
    snapshot(args.data, args.output)
