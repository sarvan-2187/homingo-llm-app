import pytest


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    """Auth and consent are off for the older tests; new tests turn them on. Line settings never touch forms/."""
    from bolo import notify, schema

    monkeypatch.setenv("BOLO_AUTH", "0")
    monkeypatch.setenv("BOLO_REQUIRE_CONSENT", "0")
    monkeypatch.setenv("BOLO_DEMO_DATA", "0")
    monkeypatch.setattr(schema, "_ACTIVE_FILE", tmp_path / ".active")
    monkeypatch.setattr(schema, "_LANGUAGE_FILE", tmp_path / ".language")
    monkeypatch.setattr(schema, "_CODES_FILE", tmp_path / ".codes.json")
    # Never count test messages against the real daily SMS limit, whatever backend/.env says.
    monkeypatch.delenv("SMS_DAILY_LIMIT", raising=False)
    monkeypatch.delenv("BACKUP_URL", raising=False)  # tests never touch a real backup bucket
    monkeypatch.setattr(notify, "_COUNT_FILE", tmp_path / "sms_count.json")
