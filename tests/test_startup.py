from botpricecheck.main import upgrade_database_schema


def test_startup_applies_latest_alembic_migrations(monkeypatch) -> None:
    calls = []

    def fake_upgrade(config, revision: str) -> None:
        calls.append((config.config_file_name, revision))

    monkeypatch.setattr("botpricecheck.main.command.upgrade", fake_upgrade)
    upgrade_database_schema()

    assert len(calls) == 1
    assert calls[0][0].endswith("alembic.ini")
    assert calls[0][1] == "head"
