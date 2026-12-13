"""Ordered schema sources for a new, empty database."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def steps():
    names = (ROOT / "deploy/schema-order.txt").read_text().splitlines()
    if not names or len(set(names)) != len(names):
        raise ValueError("Invalid migration sequence")
    for name in names:
        if not re.fullmatch(r"(deploy|importer)/[a-z0-9_-]+\.sql", name):
            raise ValueError("Invalid migration path")
        path = ROOT / name
        if not path.is_file():
            raise FileNotFoundError(name)
        yield path


def apply_empty(client, database, query, run):
    plan = list(steps())
    if query(database, "SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE()") != "0":
        raise RuntimeError("Fresh schema initializer requires an empty database")
    for path in plan:
        run([*client, database], input=path.read_bytes(), check=True)
