"""현재 작업의 고정 판과 S5 근거를 연결한다. 작업 폴더의 자료는 회원 응답에 싣지 않는다."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from github_llm_verdict import VERDICTS, bind_models
from lines import write_json
from review_evidence import CATEGORIES, _digest, bind, bind_subset, observe

SNAPSHOT = "review-snapshot.json"
OBSERVATION = "review-observation.json"
FINAL_OBSERVATION = "review-observation-final.json"


def load(path):
    try:
        with Path(path).open(encoding="utf8") as stream:
            return json.load(stream)
    except FileNotFoundError:
        return None


class Finalizer:
    """실제 추출 통과마다 현재 사람의 원자료를 다시 읽고 적용 전 근거를 보관한다."""

    def __init__(self, home, person, snapshot, resolve=None):
        self.person = person
        self.snapshot = snapshot
        self.resolve = resolve
        self.records = {}
        self.supplement = None
        if resolve is None:
            try:
                verdicts = load(Path(home) / VERDICTS)
            except (ValueError, OSError):
                verdicts = None
            if (isinstance(verdicts, dict) and verdicts.get("snapshotDigest") == _digest(snapshot)
                    and isinstance(verdicts.get("records"), dict)):
                self.supplement = verdicts.get("summary")
                self.records = verdicts["records"]
        people = load(Path(home) / "people.json")
        metadata = next(row for row in people if row["pid"] == "P01")
        self.index = {k: snapshot[k] for k in ("jobId", "memberId", "accountKey")}
        self.index["repos"] = {r["key"]: {"repoId": r["repoId"], "public": True}
                               for r in metadata["repos"] if type(r.get("repoId")) is int and r["repoId"] > 0}
        self.full_items = None
        if person.pid == "P01":
            self.index["analysisScope"] = "full"
        else:
            scope_key = hashlib.sha256(json.dumps(person.meta["reviewScopeUnits"]).encode()).hexdigest()
            self.index.update(analysisScope="subset", scopeKey=scope_key)
            original = load(Path(home) / OBSERVATION)
            if not original or any(original[k] != snapshot[k] for k in ("jobId", "memberId", "ruleRevision", "catalogRevision")):
                raise ValueError("고정한 전체 관측이 없음")
            self.full_items = [i for i in original["items"] if "context" in i]
        self.backend_a = None

    def _bind(self, key, data, *, gates_only=False):
        items = observe(self.person, key, data, self.index)
        decisions = self.snapshot["decisions"]
        accepted = (bind(items, decisions) if self.full_items is None else
                    bind_subset(items, self.full_items, decisions))
        pending = [i for i in items if i["targetId"] not in accepted
                   and (not gates_only or i["observedVariable"] == "backend.gate")]
        if self.resolve is not None:
            accepted.update(self.resolve(key, data, pending, accepted))
        elif self.records:
            accepted.update(bind_models(pending, self.records, self.full_items))
        return items, accepted

    def finalize(self, key, module, data):
        if key == "backend_b" and self.backend_a is not None:
            data = module.prepare_review_gate(self.person, data, self.backend_a)
        scanning_gate = key == "backend_a" and self.resolve is not None
        items, accepted = self._bind(key, data, gates_only=scanning_gate)
        if key == "backend_a" and (scanning_gate or accepted):
            if accepted:
                data = module.prepare_review_gate(self.person, data, accepted)
            items, accepted = self._bind(key, data)
        final = module.apply_reviews(self.person, data, accepted)
        if key == "backend_a":
            self.backend_a = final
        # 각 모듈이 마무리한 적용만 사용한다. 같은 실행에서도 targetId의 이름공간은 모듈별이다.
        by_target = {i["targetId"]: i for i in items}
        satisfied = set(final.pop("reviewSatisfiedTargets", ()))
        items = [i for i in items if i["targetId"] not in satisfied]
        remaining = {t["target_id"] for t in final.get("s5_targets", [])}
        applications = []
        for app in final.get("reviewApplications", []):
            tid = app["targetId"]
            if tid not in by_target or tid not in accepted:
                raise ValueError("관측과 결속하지 않은 판정 결과")
            item = by_target[tid]
            if app["effect"] == "applied" and tid in remaining:
                item["hasRemainingCandidates"] = True
            row = dict(itemId=item["itemId"], **{k: app[k] for k in ("decisionId", "revision", "source", "effect")})
            if app["source"] == "llm":
                row.update(variableId=item["observedVariable"], optionId=item["optionId"])
            if self.full_items is not None and "fullItemId" in accepted[tid]:
                row["fullItemId"] = accepted[tid]["fullItemId"]
            applications.append(row)
        final["reviewObservation"] = dict(items=items, applications=applications)
        return final


def diagnostic(job_id, category, reason, *unit, variable=None):
    # 실제 실패한 단계나 생략 정보를 식별한다. 모름 개수를 개별 단위로 변환하지 않는다.
    key = json.dumps([job_id, category, reason, *unit], ensure_ascii=False).encode()
    return dict(itemId=hashlib.sha256(key).hexdigest(), itemRevision=1, category=category,
                observedVariable=variable, optionId=None, reason=reason, scope="unavailable", facts=[], sourceRefs=[])


def _omissions(job_id, key, record):
    category = CATEGORIES[key]
    stats = record.get("stats") or {}
    for field, reason in (("reviewOmittedByRepo", "candidate_omitted"), ("reviewMissingByRepo", "source_missing"),
                          ("reviewDependentByRepo", "context_incomplete")):
        for vid, by_repo in (stats.get(field) or {}).items():
            for repo, count in by_repo.items():
                if count > 0:
                    yield diagnostic(job_id, category, reason, key, vid, repo, variable=vid)
    for vid, count in (stats.get("reviewOmitted") or {}).items():
        if count > 0:
            yield diagnostic(job_id, category, "candidate_omitted", key, vid, variable=vid)
    for vid in stats.get("reviewNeedsRecollection", []):
        yield diagnostic(job_id, category, "source_missing", key, vid, variable=vid)
    for vid, v in (record.get("variables") or {}).items():
        if not isinstance(v, dict):
            continue
        if v.get("omitted", 0) > 0:
            yield diagnostic(job_id, category, "candidate_omitted", key, vid, variable=vid)
        for repo, count in (v.get("omittedByRepo") or {}).items():
            if count > 0:
                yield diagnostic(job_id, category, "candidate_omitted", key, vid, repo, variable=vid)
        for repo, cause in (v.get("reviewReasons") or {}).items():
            reason = {"candidate_coverage_unknown": "context_incomplete", "insufficient_material": "source_missing",
                      "unsupported_stack": "unsupported_meter", "extraction_failed": "extract_failed"}.get(cause, "context_incomplete")
            yield diagnostic(job_id, category, reason, key, vid, repo, variable=vid)


def collect(home, profile, snapshot, failed_extractors):
    items, applications = [], []
    job_id = profile["jobId"]
    out = Path(home) / "out" / "P01"
    for key, category in CATEGORIES.items():
        rec = load(out / ("final-" + key + ".json"))
        if not rec or rec.get("finalize_error"):
            reason = "finalize_failed" if (out / ("vars-" + key + ".json")).is_file() else "extract_failed"
            items.append(diagnostic(job_id, category, reason, key))
            continue
        if key in failed_extractors:
            items.append(diagnostic(job_id, category, "extract_failed", key))
        batch = rec["reviewObservation"]
        items.extend(batch["items"])
        applications.extend(batch["applications"])
        items.extend(_omissions(job_id, key, rec))
    observation = {k: snapshot[k] for k in ("jobId", "memberId", "catalogRevision", "ruleRevision")}
    observation.update(schema="lv-review-observation/1", analyzedAt=profile["analyzedAt"], phase2=profile["phase2"],
                       summary=[dict(category=c, unknown=v["unknown"]) for c, v in profile["categories"].items()],
                       items=items, phase1Applications=[a for a in applications if a["source"] != "llm"], applications=[],
                       phase1ModelApplications=[a for a in applications if a["source"] == "llm"], modelApplications=[])
    write_json(Path(home) / OBSERVATION, observation)
    return observation


def _in_scope(item, scope, tags):
    from techtags import Units
    local = {u["repo"] for u in item["localUnits"]}
    if len(local) != 1:
        return False
    repo = local.pop()
    keys = tags.get("units", {}).get(repo, [repo])
    units = Units(repo, [tags.get("folders", {}).get(k, "") for k in keys])
    chosen = set(scope)
    return bool(item["sourceRefs"]) and all((chosen.intersection(units.of(r["path"])) if r.get("path") else set(keys) <= chosen)
                                            for r in item["sourceRefs"])


def scope_result(home, pid, units):
    """지금 계산을 끝낸 가상 사람의 전체 근거 대응과 실제 반영만 남긴다."""
    applied = []
    for module in ("backend_a", "backend_b"):
        record = load(Path(home) / "out" / pid / ("final-" + module + ".json"))
        for app in record["reviewObservation"]["applications"]:
            if "fullItemId" in app:
                row = {k: v for k, v in app.items() if k not in ("itemId", "fullItemId")}
                applied.append(dict(row, itemId=app["fullItemId"]))
    return dict(units=sorted(units), applications=applied)


def publish_phase2(home, profile_path, profile, state, issues, tags, completed):
    snapshot = load(Path(home) / SNAPSHOT)
    if snapshot is None:
        return  # 구판 작업
    observation = load(Path(home) / OBSERVATION)
    if (not observation or profile.get("ruleRevision") != snapshot["ruleRevision"]
            or observation["analyzedAt"] != profile["analyzedAt"] or profile["jobId"] != snapshot["jobId"]):
        raise ValueError("게시한 프로필과 고정 관측이 다름")
    candidates = observation["phase1Applications"] + observation.get("phase1ModelApplications", [])
    observation.update(phase2=state, applications=[dict(a) for a in candidates] if state == "done" else [],
                       scopeApplications=[])
    by_id = {i["itemId"]: i for i in observation["items"]}
    for result in completed:
        scope = result["units"]
        scope_key = hashlib.sha256(json.dumps(scope).encode()).hexdigest()
        actual = {(a["itemId"], a["decisionId"], a["revision"]): a["effect"] for a in result["applications"]}
        if state == "done":
            observation["scopeApplications"].extend(dict(a, scopeKey=scope_key) for a in result["applications"])
        for app in observation["applications"]:
            original = by_id[app["itemId"]]
            if original["category"] != "B" or not _in_scope(original, scope, tags or {}):
                continue
            if actual.get((app["itemId"], app["decisionId"], app["revision"])) != "applied":
                app["effect"] = "needsEvidence"
                item = diagnostic(profile["jobId"], "B", "context_incomplete", original["itemId"], scope_key,
                                  variable=original["observedVariable"])
                by_id[item["itemId"]] = item
    for category, reason, scope in issues:
        item = diagnostic(profile["jobId"], category, reason, "phase2", scope)
        by_id[item["itemId"]] = item
        if scope:
            # 실패한 계산에 포함되는 단위만 미확인이다. 첫 단계의 독립적인 실제 결과는 보존한다.
            for app in observation["applications"]:
                original = by_id[app["itemId"]]
                if original["category"] != category:
                    continue
                if category == "B":
                    affected = _in_scope(original, scope, tags or {})
                else:
                    affected = any(u["repo"] in {s.split("/", 1)[0] for s in scope} for u in original["localUnits"])
                if affected:
                    app["effect"] = "needsEvidence"
    for all_rows, model_rows in (("applications", "modelApplications"), ("scopeApplications", "scopeModelApplications")):
        rows = observation[all_rows]
        observation[model_rows] = [a for a in rows if a["source"] == "llm"]
        observation[all_rows] = [a for a in rows if a["source"] != "llm"]
    observation["items"] = list(by_id.values())
    if profile_path is None:
        # 계정 전체 작업은 프로필과 최종 관측을 모두 완성한 뒤 작업자가 게시한다.
        write_json(Path(home) / FINAL_OBSERVATION, observation)
        return
    from review_store import publish_observation
    publish_observation(SimpleNamespace(root=Path(profile_path).parent.parent),
                        dict(id=profile["jobId"], namespace=profile["namespace"], subjectId=profile["subjectId"]),
                        observation, snapshot)
