"""Keep Bolo's data across Render redeploys (the free plan wipes the disk) with backup and restore.

BACKUP_URL picks where the archive goes:
- s3://bucket/prefix  Cloudflare R2 or any S3-compatible store (BACKUP_ENDPOINT, BACKUP_KEY_ID, BACKUP_SECRET)
- file:///some/folder (tests, or a mounted drive)
Unset = off.

One archive, bolo-backup.tar.gz, holds a consistent SQLite snapshot (calls, accounts, access log),
the forms folder (forms, phone codes, line settings, knowledge, webhook targets) and the SMS counter.
It is uploaded every BACKUP_INTERVAL_S seconds (default 120) when something changed, and on shutdown.
On boot it is restored only when the database is missing or holds nothing but demo data, so a
restore never overwrites newer real data.
"""

from __future__ import annotations

import io
import logging
import os
import sqlite3
import tarfile
import tempfile
import time
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlparse

log = logging.getLogger("bolo.backup")

KEY = "bolo-backup.tar.gz"
DEFAULT_INTERVAL_S = 120


class _FileStore:
    def __init__(self, folder: str) -> None:
        self.folder = Path(folder)

    def put(self, data: bytes) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = self.folder / (KEY + ".part")
        tmp.write_bytes(data)
        tmp.replace(self.folder / KEY)

    def get(self) -> bytes | None:
        p = self.folder / KEY
        return p.read_bytes() if p.exists() else None


class _S3Store:
    def __init__(self, bucket: str, prefix: str) -> None:
        import boto3  # only needed when backups go to S3 / R2

        self.bucket, self.key = bucket, f"{prefix.strip('/')}/{KEY}".lstrip("/")
        self.s3 = boto3.client("s3", endpoint_url=os.getenv("BACKUP_ENDPOINT") or None,
                               aws_access_key_id=os.getenv("BACKUP_KEY_ID") or None,
                               aws_secret_access_key=os.getenv("BACKUP_SECRET") or None,
                               region_name=os.getenv("BACKUP_REGION") or "auto")

    def put(self, data: bytes) -> None:
        self.s3.put_object(Bucket=self.bucket, Key=self.key, Body=data, ContentType="application/gzip")

    def get(self) -> bytes | None:
        try:
            return self.s3.get_object(Bucket=self.bucket, Key=self.key)["Body"].read()
        except self.s3.exceptions.NoSuchKey:
            return None


def _store_for(url: str):
    u = urlparse(url)
    if u.scheme == "file":
        from urllib.request import url2pathname

        if u.netloc and u.netloc not in ("localhost",):  # file://C:/x: the drive ended up as the host
            raise ValueError("Write a file BACKUP_URL with three slashes: file:///C:/folder or file:///srv/folder")
        return _FileStore(url2pathname(u.path))
    if u.scheme == "s3" and u.netloc:
        return _S3Store(u.netloc, u.path)
    raise ValueError("BACKUP_URL must be s3://bucket/prefix or file:///folder")


class Backup:
    def __init__(self, db_path: Path | str, forms_dir: Path | str, sms_file: Path | str) -> None:
        self.db_path, self.forms_dir, self.sms_file = Path(db_path), Path(forms_dir), Path(sms_file)
        self.url = (os.getenv("BACKUP_URL") or "").strip()
        self.enabled = bool(self.url)
        self._store = _store_for(self.url) if self.enabled else None
        self._last_print: tuple | None = None
        self.last_at: float | None = None
        self.last_size: int | None = None
        self.last_error: str | None = None
        self.restored_at: float | None = None

    # ---------- what changed ----------
    def _fingerprint(self) -> tuple:
        def stat(p: Path) -> tuple:
            try:
                st = p.stat()
                return (str(p), st.st_mtime_ns, st.st_size)
            except OSError:
                return (str(p), None, None)

        files = [stat(self.db_path), stat(self.sms_file)]
        if self.forms_dir.exists():
            files += [stat(p) for p in sorted(self.forms_dir.rglob("*")) if p.is_file()]
        return tuple(files)

    # ---------- archive ----------
    def _archive(self) -> bytes:
        buf = io.BytesIO()
        with tempfile.TemporaryDirectory() as tmp, tarfile.open(fileobj=buf, mode="w:gz") as tar:
            if self.db_path.exists():
                snap = Path(tmp) / "bolo.db"
                src, dst = sqlite3.connect(self.db_path), sqlite3.connect(snap)
                try:
                    src.backup(dst)  # consistent copy even while the server is writing
                finally:
                    dst.close()
                    src.close()
                tar.add(snap, arcname="bolo.db")
            if self.forms_dir.exists():
                for p in sorted(self.forms_dir.rglob("*")):
                    if p.is_file() and not p.name.endswith(".part"):
                        tar.add(p, arcname=f"forms/{p.relative_to(self.forms_dir).as_posix()}")
            if self.sms_file.exists():
                tar.add(self.sms_file, arcname="sms_count.json")
        return buf.getvalue()

    def run_once(self) -> bool:
        """Upload if anything changed since the last upload. True when uploaded."""
        if not self.enabled:
            return False
        fp = self._fingerprint()
        if fp == self._last_print:
            return False
        try:
            data = self._archive()
            self._store.put(data)
        except Exception as exc:  # noqa: BLE001 - try again next round
            self.last_error = f"{type(exc).__name__}: {exc}"
            log.warning("backup failed: %s", self.last_error)
            return False
        self._last_print, self.last_at, self.last_size, self.last_error = fp, time.time(), len(data), None
        return True

    # ---------- restore ----------
    def _has_real_data(self) -> bool:
        if not self.db_path.exists():
            return False
        db = sqlite3.connect(self.db_path)
        try:
            row = db.execute("SELECT COUNT(*) FROM calls WHERE reference IS NULL OR "
                             "reference NOT LIKE 'BOLO-DEMO-%'").fetchone()
            return bool(row and row[0])
        except sqlite3.Error:
            return False  # no calls table yet
        finally:
            db.close()

    def _target_for(self, name: str) -> Path:
        p = PurePosixPath(name)
        if p.is_absolute() or ".." in p.parts:
            raise ValueError(f"unsafe path in backup: {name}")
        if name == "bolo.db":
            return self.db_path
        if name == "sms_count.json":
            return self.sms_file
        if p.parts and p.parts[0] == "forms" and len(p.parts) > 1:
            return self.forms_dir.joinpath(*p.parts[1:])
        raise ValueError(f"unexpected file in backup: {name}")

    def restore_on_boot(self) -> bool:
        """Restore the latest archive when this disk has no real data. True when restored."""
        if not self.enabled or self._has_real_data():
            return False
        data = self._store.get()
        if not data:
            return False
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            members = tar.getmembers()
            plan = []
            for m in members:  # check every entry before writing anything
                if not m.isfile():
                    raise ValueError(f"unexpected entry in backup: {m.name}")
                plan.append((m, self._target_for(m.name)))
            for m, target in plan:
                target.parent.mkdir(parents=True, exist_ok=True)
                tmp = target.with_name(target.name + ".part")
                tmp.write_bytes(tar.extractfile(m).read())
                tmp.replace(target)
        self.restored_at = time.time()
        self._last_print = self._fingerprint()  # what was just restored needs no upload
        log.info("restored Bolo data from %s (%d bytes)", self.url, len(data))
        return True

    def status(self) -> dict[str, Any]:
        u = urlparse(self.url) if self.url else None
        return {"enabled": self.enabled, "target": f"{u.scheme}://{u.netloc}{u.path}" if u else None,
                "last_at": self.last_at, "last_size": self.last_size, "last_error": self.last_error,
                "restored_at": self.restored_at,
                "interval_s": interval_s()}


def interval_s() -> float:
    try:
        return max(30.0, float(os.getenv("BACKUP_INTERVAL_S", DEFAULT_INTERVAL_S)))
    except ValueError:
        return float(DEFAULT_INTERVAL_S)
