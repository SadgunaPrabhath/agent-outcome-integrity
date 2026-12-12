import sqlite3
from contextlib import closing

import pytest

from engine.inspect_sqlite import verify_update


async def test_external_claim(tmp_path):
    path = tmp_path / "orders #1.db"
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE orders(id INTEGER, status TEXT)")
        db.executemany("INSERT INTO orders VALUES(?, ?)", [(1, "sent"), (2, "new"), (2, "sent")])
        db.commit()
    original = path.read_bytes()
    for key, expected in [("1", "VERIFIED"), ("2", "UNKNOWN"), ("3", "UNKNOWN")]:
        result = await verify_update(path, "orders", "id", key, "status", "sent")
        assert result.final_outcome.outcome.value == expected
    result = await verify_update(path, "orders", "id", "1", "status", "new")
    assert result.false_completion and result.final_outcome.outcome.value == "FAILED"
    assert path.read_bytes() == original
    with pytest.raises(ValueError):
        await verify_update(path, "orders;", "id", "1", "status", "new")
