from sqlalchemy import text

from botpricecheck.database import create_database_engine


async def test_sqlite_engine_enables_wal_and_foreign_keys(tmp_path) -> None:
    database_file = tmp_path / "tracker-test.db"
    engine = create_database_engine(f"sqlite+aiosqlite:///{database_file}")
    try:
        async with engine.connect() as connection:
            foreign_keys = await connection.scalar(text("PRAGMA foreign_keys"))
            journal_mode = await connection.scalar(text("PRAGMA journal_mode"))
        assert foreign_keys == 1
        assert journal_mode.lower() == "wal"
    finally:
        await engine.dispose()
