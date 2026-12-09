"""회원 분석과 관리자 재분석의 로컬 SQLite 입장 잠금. 단일 작업자가 분석한다."""
from contextlib import closing, contextmanager
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat

from lines import write_json
from review_contract import UUID4

LOCK = ".queue-admission.sqlite"
MAX_QUEUED = 20
LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}")
ACTIVE = ("queued", "running")


class Busy(Exception):
    """다른 입장 심사가 진행 중이므로 이후 고리에서 다시 시도한다."""


def sync_directory(folder):
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def profile_key(namespace, subject_id):
    return digest(f"{namespace}:{subject_id}")[:32]


def read(path):
    """원장이 없는 경우와 깨진 경우를 구분한다. FIFO·링크·디렉터리를 따라가지 않는다."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, encoding="utf-8") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("regular file required")
        return json.load(stream)


def directory(root, *parts, create=False):
    """서비스가 만든 이름만 받는다. 기존 상위 경로가 링크이면 쓰기·읽기를 중단한다."""
    path = Path(root)
    for name in parts:
        path /= name
        if create:
            path.mkdir(mode=0o700, exist_ok=True)
        try:
            mode = path.lstat().st_mode
        except FileNotFoundError:
            return None
        if not stat.S_ISDIR(mode):
            raise ValueError("directory required")
    return path


def timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = dt.datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
        return parsed.replace(tzinfo=dt.timezone.utc) if parsed.tzinfo is None else parsed
    except ValueError:
        return None


def inventory(dirs):
    """같은 이름·상태·소유자를 확인한 웹 형식 요청 목록."""
    jobs = []
    folder = directory(dirs.root, "jobs")
    for path in folder.iterdir() if folder else ():
        if path.suffix != ".json" or not UUID4.fullmatch(path.stem) or path.is_symlink() or not path.is_file():
            continue
        try:
            job = read(path)
        except (ValueError, UnicodeError):
            continue
        if (isinstance(job, dict) and job.get("id") == path.stem and job.get("status") in (*ACTIVE, "done", "failed")
                and all(isinstance(job.get(k), str) and job[k] for k in ("namespace", "subjectId", "login"))
                and isinstance(job.get("input"), str) and timestamp(job.get("createdAt")) is not None):
            jobs.append(job)
    return jobs


def job_order(job):
    return timestamp(job["createdAt"]), job["id"]


def owned(job, namespace_key, member):
    return digest(job["namespace"]) == namespace_key and profile_key(job["namespace"], job["subjectId"]) == member


def member_jobs(dirs, jobs, namespace_key, member):
    group = [job for job in jobs if owned(job, namespace_key, member)]
    deleted = directory(dirs.root, "deleted")
    removal = read(deleted / f"{member}.json") if deleted else None
    if removal is None:
        return group
    through = removal.get("through") if isinstance(removal, dict) else None
    if type(through) is not int or through < 0:
        raise ValueError("invalid LV analysis deletion record")
    epoch = dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)
    millisecond = dt.timedelta(milliseconds=1)
    return [job for job in group if (job_order(job)[0] - epoch) // millisecond > through]


def queued_count(dirs, jobs):
    count = 0
    for job in jobs:
        if job["status"] != "queued":
            continue
        namespace = job["namespace"]
        try:
            count += len(member_jobs(dirs, [job], digest(namespace), profile_key(namespace, job["subjectId"])))
        except (ValueError, OSError):
            count += 1
    return count


@contextmanager
def admission(root, *, timeout=0):
    path = Path(root) / LOCK
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        if not stat.S_ISREG(path.lstat().st_mode):
            raise ValueError("invalid queue lock")
    else:
        os.close(fd)
    with closing(sqlite3.connect(path, timeout=timeout, isolation_level=None)) as db:
        try:
            db.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as error:
            # Python 3.10에서 sqlite_errorcode를 지원하지 않는다.
            if str(error) == "database is locked":
                raise Busy() from error
            raise
        try:
            yield
        finally:
            db.rollback()  # SQLite 자료는 쓰지 않는다. 연결이 끊겨도 잠금은 해제된다.


def admit(dirs, namespace_key, receipt, source, rule_revision):
    """고정 후속 ID를 발행하거나 같은 판의 작업과 공유한다. 돌려준 필드만 다음 원장에 반영한다."""
    try:
        with admission(dirs.root):
            jobs = inventory(dirs)
            group = member_jobs(dirs, jobs, namespace_key, receipt["memberId"])
            if not any(job["id"] == source["id"] for job in group):
                return dict(state="conflict", code="job_changed")
            latest = max(group, key=job_order)
            if latest["login"].lower() != source["login"].lower():
                return dict(state="conflict", code="account_changed")
            # 원장과 파일 사이에서 죽은 경우 이미 발행한 작업을 다시 찾는다.
            if any(j["id"] == receipt["targetJobId"] for j in group):
                return dict(state="queued", code=None)
            active = [j for j in group if j["status"] in ACTIVE]
            if active:
                job = max(active, key=job_order)
                if job["login"].lower() != source["login"].lower():
                    return dict(state="conflict", code="account_changed")
                if job["status"] == "running":
                    home = directory(dirs.work, job["id"])
                    snap = read(home / "review-snapshot.json") if home else None
                    if (not isinstance(snap, dict) or snap.get("ruleRevision") != rule_revision
                            or snap.get("jobId") != job["id"] or snap.get("memberId") != receipt["memberId"]
                            or snap.get("accountKey") != digest(source["login"].lower())):
                        return dict(state="saved", code=None)
                return dict(state="queued", code=None, targetJobId=job["id"])
            if queued_count(dirs, jobs) >= MAX_QUEUED:
                return dict(state="saved", code="queue_full")
            job = {k: source[k] for k in ("namespace", "subjectId", "login", "input")}
            # Node의 Date.parse가 읽는 밀리초보다 낮은 단위로 순서를 구별하지 않는다.
            now = dt.datetime.now(dt.timezone.utc)
            created = max(now, job_order(latest)[0] + dt.timedelta(milliseconds=1))
            job.update(id=receipt["targetJobId"], status="queued",
                       createdAt=created.astimezone(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"))
            path = Path(dirs.jobs) / (job["id"] + ".json")
            if os.path.lexists(path):
                return dict(state="conflict", code="job_changed")
            write_json(path, job)
            sync_directory(path.parent)
            return dict(state="queued", code=None)
    except Busy:
        return dict(state="saved", code=None)
