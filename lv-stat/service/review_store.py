"""단일 작업자가 namespace별 판정·영수증·고정 후속 작업을 같은 원장으로 저장한다."""
import functools
import json
import logging
import os
from pathlib import Path
import re
import uuid

from lines import now_iso, write_json
import review_queue as queue
from review_contract import DIGEST, ID, LINK_KEYS, UUID4, ReviewError, catalog, validate_link
from review_evidence import make_matcher, same_common_scope

log = logging.getLogger("worker.review")
MEMBER = re.compile("[a-f0-9]{32}")
BASE = {"action", "memberId", "jobId", "requestId"}
REQUEST_KEYS = {"schema", "requestId", "command", "actor", "submittedAt", "namespaceKey"}
PENDING = ("saved", "queued")
CATALOG = functools.lru_cache(maxsize=1)(catalog)


def _id(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _check(value, code):
    if not value:
        raise ReviewError(code)


def _store(dirs, key):
    return queue.directory(dirs.root, "review", key, create=True)


def _write(path, value):
    write_json(path, value)
    queue.sync_directory(path.parent)


def _ledger(folder):
    doc = queue.read(folder / "ledger.json")
    if doc is None and not (folder / "ledger.json").exists():
        return dict(schema="lv-review-ledger/1", revision=0, decisions=[], receipts={})
    if not (isinstance(doc, dict) and doc.get("schema") == "lv-review-ledger/1"
            and type(doc.get("revision")) is int and doc["revision"] >= 0
            and isinstance(doc.get("decisions"), list) and isinstance(doc.get("receipts"), dict)):
        raise ValueError("invalid ledger")
    return doc


def _active(ledger):
    superseded = {d["supersedes"] for d in ledger["decisions"] if d.get("supersedes")}
    return [d for d in ledger["decisions"] if d["active"] and d["decisionId"] not in superseded]


def _publish_catalog(folder):
    published = queue.read(folder / "catalog.json")
    if published != CATALOG():
        _write(folder / "catalog.json", CATALOG())


def snapshot(dirs, job):
    """analyze가 작업 폴더를 만든 직후 이 사본을 review-snapshot.json에 보관한다."""
    key = queue.digest(job["namespace"])
    folder = _store(dirs, key)
    _publish_catalog(folder)
    ledger = _ledger(folder)
    member = queue.profile_key(job["namespace"], job["subjectId"])
    account = queue.digest(job["login"].lower())
    return dict(schema="lv-review-snapshot/1", namespaceKey=key, memberId=member, jobId=job["id"], accountKey=account,
                catalogRevision=CATALOG()["catalogRevision"], ruleRevision=ledger["revision"],
                decisions=[d for d in _active(ledger) if d["scope"] == "common" or
                           (d["memberId"] == member and (d.get("matcher") or {}).get("accountKey") == account)])


def publish_observation(dirs, job, ob, snap):
    """실행·회원·판이 고정 사본과 같을 때만 관측을 원자적으로 게시한다."""
    key = queue.digest(job["namespace"])
    member = queue.profile_key(job["namespace"], job["subjectId"])
    if not (_id(UUID4, job["id"]) and snap.get("namespaceKey") == key and snap.get("memberId") == member
            and snap.get("jobId") == job["id"] and isinstance(ob, dict) and ob.get("schema") == "lv-review-observation/1"
            and ob.get("memberId") == member and ob.get("jobId") == job["id"]
            and ob.get("catalogRevision") == snap["catalogRevision"] and type(ob.get("ruleRevision")) is int
            and ob["ruleRevision"] == snap["ruleRevision"] and isinstance(ob.get("items"), list)
            and isinstance(ob.get("applications"), list)):
        raise ValueError("observation does not match job")
    folder = queue.directory(_store(dirs, key), "members", member, create=True)
    _write(folder / (job["id"] + ".json"), ob)


def _observation(folder, member, job_id):
    parent = queue.directory(folder, "members", member)
    ob = queue.read(parent / (job_id + ".json")) if parent else None
    if (isinstance(ob, dict) and ob.get("schema") == "lv-review-observation/1" and ob.get("memberId") == member
            and ob.get("jobId") == job_id and type(ob.get("ruleRevision")) is int
            and isinstance(ob.get("items"), list) and isinstance(ob.get("applications"), list)):
        return ob
    return None


def _profile(dirs, member):
    folder = queue.directory(dirs.root, "profiles")
    profile = queue.read(folder / (member + ".json")) if folder else None
    if (isinstance(profile, dict) and profile.get("schema") in ("lv-stat-profile/1", "lv-stat-profile/2")
            and _id(UUID4, profile.get("jobId"))):
        return profile
    return None


def _matches_job(profile, job):
    return (profile is not None and profile["jobId"] == job["id"] and profile.get("namespace") == job["namespace"]
            and profile.get("subjectId") == job["subjectId"] and isinstance(profile.get("login"), str)
            and profile["login"].lower() == job["login"].lower())


def _published(dirs, job, member):
    profile = _profile(dirs, member)
    return profile if _matches_job(profile, job) else None


def _same_publication(profile, ob):
    return (ob is not None and profile is not None and type(profile.get("ruleRevision")) is int
            and profile["ruleRevision"] == ob["ruleRevision"] and ob["ruleRevision"] >= 0
            and queue.timestamp(profile.get("analyzedAt")) is not None
            and profile["analyzedAt"] == ob.get("analyzedAt"))


def complete_account_publication(profile, ob):
    """계정 작업의 마지막 관측과 완료 프로필이 같은 게시 건인지 확인한다."""
    return (isinstance(profile, dict) and profile.get("schema") == "lv-stat-profile/2" and profile.get("phase2") == "done"
            and isinstance(ob, dict) and ob.get("schema") == "lv-review-observation/1" and ob.get("phase2") == "done"
            and ob.get("jobId") == profile.get("jobId") and type(ob.get("ruleRevision")) is int
            and _same_publication(profile, ob))


def published_before_crash(dirs, job):
    """worker가 프로필 교체 직후 중단되면 작업의 done 기록을 복원할 수 있다."""
    if not all(isinstance(job.get(k), str) for k in ("id", "namespace", "subjectId", "login")):
        return False
    member = queue.profile_key(job["namespace"], job["subjectId"])
    profile = _published(dirs, job, member)
    if not job.get("fullAccount"):
        return profile is not None
    if profile is None or profile["schema"] != "lv-stat-profile/2" or profile.get("phase2") != "done":
        return False
    folder = queue.directory(dirs.root, "review", queue.digest(job["namespace"]))
    ob = _observation(folder, member, job["id"]) if folder else None
    return complete_account_publication(profile, ob)


def newer_profile(dirs, job):
    """늦게 끝난 실행이 더 최근에 게시한 같은 회원의 프로필을 덮지 않게 한다."""
    member = queue.profile_key(job["namespace"], job["subjectId"])
    profile = queue.read(Path(dirs.profiles) / (member + ".json"))
    if not isinstance(profile, dict) or not _id(UUID4, profile.get("jobId")) or profile["jobId"] == job["id"]:
        return False
    previous = queue.read(Path(dirs.jobs) / (profile["jobId"] + ".json"))
    if (not isinstance(previous, dict) or previous.get("id") != profile["jobId"]
            or previous.get("namespace") != job["namespace"] or previous.get("subjectId") != job["subjectId"]
            or previous.get("status") != "done" or previous.get("profileKey") != member
            or queue.timestamp(previous.get("createdAt")) is None or queue.timestamp(job.get("createdAt")) is None):
        return False
    # 구판 요청 시각은 초 단위일 수 있다. 같은 시각의 UUID는 실제 실행 순서를 증명하지 못한다.
    return queue.timestamp(previous["createdAt"]) > queue.timestamp(job["createdAt"])


def _digest(record):
    payload = {k: record[k] for k in ("actor", "namespaceKey", "command")}
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return queue.digest(body)


def _initial(record):
    cmd = record["command"]
    return dict(memberId=cmd["memberId"], jobId=cmd["jobId"], requestId=cmd["requestId"], state="saved",
                code=None, decisionId=None, revision=None, targetJobId=None, observedJobId=None,
                commandDigest=_digest(record))


def _identity(record, rid, key):
    return (isinstance(record, dict) and record.keys() == REQUEST_KEYS and record.get("schema") == "lv-review-request/1"
            and record.get("namespaceKey") == key and record.get("requestId") == rid
            and isinstance(record.get("actor"), str) and bool(record["actor"])
            and queue.timestamp(record.get("submittedAt")) is not None and isinstance(record.get("command"), dict)
            and record["command"].get("requestId") == rid and _id(MEMBER, record["command"].get("memberId"))
            and _id(UUID4, record["command"].get("jobId")))


def _command_shape(cmd):
    action = cmd.get("action")
    wanted = {"link": LINK_KEYS, "revoke": BASE | {"decisionId", "expectedRuleRevision"}, "reanalyse": BASE}
    _check(isinstance(action, str) and action in wanted and cmd.keys() == wanted[action], "invalid_command")
    if action != "reanalyse":
        _check(type(cmd["expectedRuleRevision"]) is int and cmd["expectedRuleRevision"] >= 0, "invalid_command")
    if action == "revoke":
        _check(_id(ID, cmd["decisionId"]), "invalid_command")


def _authorized_revoke(decision, member, group, folder):
    if decision["memberId"] == member:
        return True
    if decision["scope"] != "common":
        return False
    # 다른 회원의 공통 규칙은 이 회원의 게시된 실행에서 실제로 연결된 경우에만 취소할 수 있다.
    for job in group:
        if job["status"] != "done" or job.get("profileKey") != member:
            continue
        ob = _observation(folder, member, job["id"])
        if ob and _application(ob, decision, source="auto"):
            return True
    return False


def _application(ob, decision, source=None):
    items = {i["itemId"] for i in ob["items"] if isinstance(i, dict) and _id(ID, i.get("itemId"))
             and i.get("observedVariable") == decision["variableId"] and i.get("optionId") == decision["optionId"]}
    return next((app for app in ob["applications"] if isinstance(app, dict) and app.get("itemId") in items
                 and app.get("decisionId") == decision["decisionId"] and app.get("revision") == decision["revision"]
                 and app.get("source") in ("admin", "auto") and (source is None or app["source"] == source)
                 and app.get("effect") in ("applied", "needsEvidence")), None)


def _decide(folder, cmd, record, ledger, group, source, ob):
    member = cmd["memberId"]
    action = cmd["action"]
    if action == "reanalyse":
        return None
    _check(cmd["expectedRuleRevision"] == ledger["revision"], "stale_rule_revision")
    active = _active(ledger)
    if action == "revoke":
        previous = next((d for d in active if d["decisionId"] == cmd["decisionId"]), None)
        _check(previous and _authorized_revoke(previous, member, group, folder), "decision_inactive")
        decision = dict(previous, active=False, supersedes=previous["decisionId"])
    else:
        _check(ob.get("catalogRevision") == cmd["catalogRevision"] == CATALOG()["catalogRevision"], "stale_catalog")
        items = [i for i in ob["items"] if isinstance(i, dict) and i.get("itemId") == cmd["itemId"]]
        _check(len(items) == 1, "stale_observation")
        item = items[0]
        account = queue.digest(source["login"].lower())
        _check(item.get("memberId", member) == member and item.get("jobId", cmd["jobId"]) == cmd["jobId"]
               and item.get("accountKey", account) == account, "invalid_evidence")
        semantic = validate_link(item, cmd, CATALOG())
        try:
            matcher = make_matcher(item, cmd["selectedFactIds"], semantic) if cmd["verdict"] != "needs_evidence" else None
        except (KeyError, TypeError, ValueError):
            raise ReviewError("invalid_evidence") from None
        _check(matcher or cmd["verdict"] == "needs_evidence", "insufficient_evidence")
        if matcher and item["scope"] == "common":
            # 같은 대상에 두 판정이 결속되면 어느 것도 적용되지 않는다. 기존 결정을 이력에서 취소할 수 있다.
            _check(not any(d["memberId"] != member and same_common_scope(item, d) for d in active),
                   "common_rule_conflict")
        previous = next((d for d in active if d["memberId"] == member and (
            (d["jobId"] == cmd["jobId"] and d["itemId"] == cmd["itemId"])
            or any(a.get("itemId") == cmd["itemId"] and a.get("decisionId") == d["decisionId"]
                   and a.get("revision") == d["revision"] for a in ob["applications"] if isinstance(a, dict)))), None)
        decision = {k: cmd[k] for k in ("itemId", "variableId", "optionId", "verdict", "selectedFactIds")}
        decision.update(active=True, supersedes=previous["decisionId"] if previous else None, scope=item["scope"],
                        matcher=matcher, semantic=semantic)
    decision.update(memberId=member, jobId=cmd["jobId"], requestId=cmd["requestId"], actor=record["actor"],
                    at=now_iso(), revision=ledger["revision"] + 1, decisionId=str(uuid.uuid4()))
    return decision


def _receive(dirs, folder, key, record, ledger, jobs):
    cmd = record["command"]
    member = cmd["memberId"]
    receipt = _initial(record)
    try:
        _command_shape(cmd)
        group = queue.member_jobs(dirs, jobs, key, member)
        source = next((j for j in group if j["id"] == cmd["jobId"]), None)
        _check(source and source["status"] == "done" and source.get("profileKey") == member, "job_changed")
        profile = _published(dirs, source, member)
        _check(profile, "job_changed")
        _check(queue.LOGIN.fullmatch(source["login"]), "invalid_command")
        _check(max(group, key=queue.job_order)["login"].lower() == source["login"].lower(), "account_changed")
        ob = None
        if cmd["action"] == "link":
            ob = _observation(folder, member, cmd["jobId"])
            _check(_same_publication(profile, ob), "stale_observation")
        decision = _decide(folder, cmd, record, ledger, group, source, ob)
        # 근거 판독 중 회원이 새 계정을 선택하면 해당 공통 규칙 자체도 발행하지 않는다.
        # 잠금 안에서는 최신 요청 재확인과 준비된 판의 저장만 한다.
        with queue.admission(dirs.root):
            current = queue.member_jobs(dirs, queue.inventory(dirs), key, member)
            profile = _published(dirs, source, member)
            _check(profile and any(job["id"] == source["id"] for job in current), "job_changed")
            if ob is not None:
                _check(_same_publication(profile, ob), "stale_observation")
            _check(max(current, key=queue.job_order)["login"].lower() == source["login"].lower(), "account_changed")
            if decision:
                ledger["decisions"].append(decision)
                ledger["revision"] = decision["revision"]
                receipt.update(decisionId=decision["decisionId"], revision=decision["revision"])
            receipt["targetJobId"] = str(uuid.uuid4())
            ledger["receipts"][cmd["requestId"]] = receipt
            _write(folder / "ledger.json", ledger)
            return
    except ReviewError as error:
        conflict = error.code in ("common_rule_conflict", "job_changed", "account_changed", "decision_inactive",
                                  "stale_catalog", "stale_observation", "stale_rule_revision")
        receipt.update(state="conflict" if conflict else "failed", code=error.code)
    ledger["receipts"][cmd["requestId"]] = receipt
    _write(folder / "ledger.json", ledger)


def _result(receipt, job, profile, ob, ledger):
    observed = dict(observedJobId=job["id"])
    revision = receipt["revision"] or 0
    if not _same_publication(profile, ob) or ob["ruleRevision"] < revision:
        return dict(observed, state="needsReanalysis", code="stale_observation")
    if profile.get("phase2") == "running":
        return dict(state="queued", code=None)
    if profile.get("phase2") in ("cut", "skipped"):
        return dict(observed, state="needsReanalysis", code="evidence_changed")
    if receipt["decisionId"] is None:
        return dict(observed, state="applied", code=None)
    decision = next(d for d in ledger["decisions"] if d["decisionId"] == receipt["decisionId"])
    if not decision["active"]:
        if any(isinstance(a, dict) and a.get("decisionId") == decision["supersedes"] for a in ob["applications"]):
            return dict(observed, state="needsEvidence", code="decision_inactive")
        return dict(observed, state="applied", code=None)
    app = _application(ob, decision, source="admin")
    if app and app["effect"] == "applied" and decision["verdict"] != "needs_evidence":
        return dict(observed, state="applied", code=None)
    return dict(observed, state="needsEvidence", code="evidence_changed")


def _advance(dirs, folder, key, ledger, receipt, jobs):
    member = receipt["memberId"]
    group = queue.member_jobs(dirs, jobs, key, member)
    by_id = {j["id"]: j for j in group}
    source = by_id.get(receipt["jobId"])
    if not source:
        return dict(state="conflict", code="job_changed")
    if max(group, key=queue.job_order)["login"].lower() != source["login"].lower():
        return dict(state="conflict", code="account_changed")
    target = by_id.get(receipt["targetJobId"])
    if target:
        if target["login"].lower() != source["login"].lower():
            return dict(state="conflict", code="account_changed")
        if target["status"] == "failed":
            return dict(state="failed", code="job_failed", observedJobId=target["id"])
        if target["status"] != "done":
            return dict(state="queued", code=None)
        if target.get("profileKey") != member:
            return dict(state="conflict", code="job_changed")
    elif receipt["state"] == "queued":
        return dict(state="failed", code="job_failed")

    # 실제 게시 파일이 가리키는 실행만 채택한다. 최신 요청과 현재 게시 계정은 서로 다를 수 있다.
    profile = _profile(dirs, member)
    published = by_id.get(profile["jobId"]) if profile else None
    if (published and published["status"] == "done" and published.get("profileKey") == member
            and published["login"].lower() == source["login"].lower() and _matches_job(profile, published)):
        ob = _observation(folder, member, published["id"])
        if published["id"] == receipt["targetJobId"]:
            return _result(receipt, published, profile, ob, ledger)
        minimum = receipt["revision"] if receipt["revision"] is not None else ledger["revision"]
        if (queue.job_order(published) > queue.job_order(target or source) and _same_publication(profile, ob)
                and minimum <= ob["ruleRevision"] <= ledger["revision"]):
            return dict(_result(receipt, published, profile, ob, ledger), targetJobId=published["id"])
    if target:
        return dict(state="conflict", code="job_changed")
    return queue.admit(dirs, key, receipt, source, ledger["revision"])


def _namespace(dirs, key, jobs):
    folder = _store(dirs, key)
    _publish_catalog(folder)
    ledger = _ledger(folder)
    inbox = queue.directory(folder, "requests")
    for path in sorted(inbox.iterdir()) if inbox else ():
        if path.suffix != ".json" or not _id(UUID4, path.stem) or path.is_symlink() or not path.is_file():
            continue
        try:
            record = queue.read(path)
            if not _identity(record, path.stem, key):
                continue
            existing = ledger["receipts"].get(path.stem)
            if existing is None:
                _receive(dirs, folder, key, record, ledger, jobs)
            elif existing["commandDigest"] != _digest(record):
                log.warning("기존 영수증과 다른 보정 명령을 무시함")
            path.unlink(missing_ok=True)
        except queue.Busy:
            continue  # 원래 요청 파일을 유지하고 다음 고리에서 다시 검사한다.
        except (OSError, ValueError, TypeError) as e:
            log.error("보정 접수 파일 처리 실패: %s", type(e).__name__)
            # 원장 쓰기 실패 뒤 바뀐 메모리를 다른 영수증과 같이 게시하지 않는다.
            ledger = _ledger(folder)
    for receipt in ledger["receipts"].values():
        if receipt["state"] not in PENDING:
            continue
        fields = _advance(dirs, folder, key, ledger, receipt, jobs)
        if any(receipt.get(k) != v for k, v in fields.items()):
            receipt.update(fields)
            _write(folder / "ledger.json", ledger)


def drain_requests(dirs):
    """기존 단일 worker 잠금 안에서 호출. 유효한 namespaces만 각각 진행한다."""
    jobs = queue.inventory(dirs)
    keys = {queue.digest(j["namespace"]) for j in jobs}
    keys.add(queue.digest(os.environ.get("CAREER_PROFILE_NAMESPACE") or "local-review"))
    root = queue.directory(dirs.root, "review")
    if root:
        keys.update(p.name for p in root.iterdir() if _id(DIGEST, p.name) and not p.is_symlink() and p.is_dir())
    for key in sorted(keys):
        try:
            _namespace(dirs, key, jobs)
        except (OSError, ValueError, KeyError, TypeError) as e:
            log.error("보정 원장 처리 실패: %s", type(e).__name__)
