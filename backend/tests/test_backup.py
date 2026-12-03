"""Backups survive Render's wiped disk: snapshot the data to object storage, restore it on boot."""

import json
import sqlite3

import pytest

from bolo import backup
from bolo.schema import load_form
from bolo.session import CallSession
from bolo.store import Store


@pytest.fixture
def paths(tmp_path, monkeypatch):
    forms = tmp_path / "forms"
    (forms / "kb").mkdir(parents=True)
    (forms / "my_form_v1.json").write_text('{"form_id": "my_form_v1"}')
    (forms / ".codes.json").write_text('{"my_form_v1": "9501"}')
    (forms / "kb" / "my_form_v1.json").write_text("[]")
    sms = tmp_path / "sms_count.json"
    sms.write_text('{"day": "2026-12-03", "count": 4}')
    bucket = tmp_path / "bucket"
    monkeypatch.setenv("BACKUP_URL", bucket.as_uri())
    return {"db": tmp_path / "bolo.db", "forms": forms, "sms": sms, "bucket": bucket}


def _target(p):
    return backup.Backup(p["db"], p["forms"], p["sms"])


def _real_call(db) -> str:
    store = Store(db)
    s = CallSession(load_form("scholarship_v1"), caller="9876543210")
    s.status, s.reference = "submitted", "BOLO-REAL-0001"
    store.add(s)
    store.close(s.id)
    store.db.close()
    return s.id


def test_round_trip_restores_calls_and_forms(paths):
    call_id = _real_call(paths["db"])
    b = _target(paths)
    assert b.run_once() is True
    # Render redeploy: the disk is wiped
    paths["db"].unlink()
    for f in sorted(paths["forms"].rglob("*"), reverse=True):
        f.unlink() if f.is_file() else f.rmdir()
    paths["sms"].unlink()
    assert _target(paths).restore_on_boot() is True
    assert Store(paths["db"]).load_snapshot(call_id)["reference"] == "BOLO-REAL-0001"
    assert json.loads((paths["forms"] / ".codes.json").read_text()) == {"my_form_v1": "9501"}
    assert (paths["forms"] / "kb" / "my_form_v1.json").exists()
    assert json.loads(paths["sms"].read_text())["count"] == 4


def test_nothing_uploaded_when_nothing_changed(paths):
    _real_call(paths["db"])
    b = _target(paths)
    assert b.run_once() is True
    assert b.run_once() is False
    (paths["forms"] / ".codes.json").write_text('{"my_form_v1": "9502"}')
    assert b.run_once() is True


def test_database_changes_are_noticed(paths):
    _real_call(paths["db"])
    b = _target(paths)
    b.run_once()
    _real_call(paths["db"])
    assert b.run_once() is True


def test_restore_never_overwrites_real_data(paths):
    _real_call(paths["db"])
    _target(paths).run_once()
    newer = _real_call(paths["db"])  # data written after the backup
    assert _target(paths).restore_on_boot() is False
    assert Store(paths["db"]).load_snapshot(newer) is not None


def test_restore_replaces_a_demo_only_database(paths):
    call_id = _real_call(paths["db"])
    _target(paths).run_once()
    paths["db"].unlink()
    store = Store(paths["db"])  # fresh boot seeded demo data only
    from bolo.demo import seed_demo_calls

    seed_demo_calls(store)
    store.db.close()
    assert _target(paths).restore_on_boot() is True
    assert Store(paths["db"]).load_snapshot(call_id) is not None


def test_backups_land_in_the_folder_named(paths):
    _real_call(paths["db"])
    _target(paths).run_once()
    assert (paths["bucket"] / backup.KEY).exists()


def test_two_slash_file_url_is_refused(paths, monkeypatch):
    monkeypatch.setenv("BACKUP_URL", "file://C:/somewhere")
    with pytest.raises(ValueError):
        _target(paths)


def test_no_backup_url_means_off(paths, monkeypatch):
    monkeypatch.delenv("BACKUP_URL")
    b = _target(paths)
    assert b.enabled is False and b.run_once() is False and b.restore_on_boot() is False


def test_empty_bucket_restore_is_a_no_op(paths):
    assert _target(paths).restore_on_boot() is False


def test_archive_cannot_write_outside_its_folders(paths, tmp_path):
    import io
    import tarfile

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        data = b"owned"
        info = tarfile.TarInfo("forms/../../evil.txt")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    paths["bucket"].mkdir()
    (paths["bucket"] / backup.KEY).write_bytes(buf.getvalue())
    with pytest.raises(ValueError):
        _target(paths).restore_on_boot()
    assert not (tmp_path.parent / "evil.txt").exists()


def test_status_reports_last_backup(paths):
    _real_call(paths["db"])
    b = _target(paths)
    b.run_once()
    st = b.status()
    assert st["enabled"] and st["last_at"] and st["last_size"] > 0 and st["target"].startswith("file://")


def test_snapshot_is_consistent_while_the_db_is_open(paths):
    _real_call(paths["db"])
    conn = sqlite3.connect(paths["db"])
    conn.execute("BEGIN")  # a writer holding a transaction must not break the backup
    assert _target(paths).run_once() is True
    conn.rollback()


def test_server_backs_up_on_shutdown_and_reports_status(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from bolo import api, store as store_mod

    from .fakes import fake_router

    db = tmp_path / "server.db"
    bucket = tmp_path / "server-bucket"
    monkeypatch.setenv("BACKUP_URL", bucket.as_uri())
    monkeypatch.setattr(store_mod, "DB_PATH", db)
    monkeypatch.setattr(api, "Store", lambda: Store(db))
    api.state.router = api.state.translate_router = fake_router()
    try:
        with TestClient(api.app) as c:
            c.post("/api/calls", json={"form_id": "scholarship_v1"})
            st = c.get("/api/backup").json()
            assert st["enabled"] is True and st["target"].startswith("file://")
    finally:
        api.state.router = api.state.translate_router = None
    assert (bucket / backup.KEY).stat().st_size > 0
