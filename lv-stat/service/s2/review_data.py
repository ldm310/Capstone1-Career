"""O/E/D 검토 단위의 입력 점검과 해당 변수에 남은 대기. 점수는 각 추출기가 낸다."""
import collections
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from review_evidence import BLOCK_CONTENT, safe_path


def safe_text(path, text):
    return safe_path(path) and isinstance(text, str) and len(text) <= 300_000 and not BLOCK_CONTENT.search(text.encode())


def key(*parts):
    """외부 이름을 결과에 보관하지 않는 안정적인 로컬 단위 키."""
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def site(kind, path, start, end=None, **properties):
    return dict(kind=kind, path=path, start=start, end=end or start, **properties)


def proof(anchors, references, exhaustive=True):
    return dict(anchors=anchors, references=references, complete=exhaustive, individual=True,
                exhaustive=exhaustive)


def selected(target, decision, projects):
    """bind에서 검증한 사실 중 이 추출기가 실제로 낸 현재 개인의 앵커만 찾는다."""
    if (decision.get("optionId") != target["template"] or decision.get("variableId") != target["var"]
            or decision.get("source") not in ("admin", "auto", "llm")):
        return {}
    review = target.get("review") or {}
    if not review.get("individual") or review.get("truncated") or review.get("dynamic"):
        return {}
    anchors = {a["unitId"]:a for a in review.get("anchors", []) if "unitId" in a}
    units = {}
    chosen = decision.get("localFactIds")
    if (not isinstance(chosen, list) or not all(isinstance(fid, str) for fid in chosen)
            or len(set(chosen)) != len(chosen)):
        return {}
    repo = target["repo"]
    local_units = decision.get("localUnits")
    if not isinstance(local_units, list):
        return {}
    for local in local_units:
        if not isinstance(local, dict):
            return {}
        uid, fid = local.get("unitId"), local.get("factId")
        if (uid not in anchors or fid not in chosen or fid in units or local.get("repo") != repo
                or local.get("project") != projects.get(repo, repo)):
            return {}
        units[fid] = anchors[uid]
    return units


def rows(decision, units, field, kind, extra_fields=(), extra_keys=()):
    semantic = decision.get("semantic")
    if not isinstance(semantic, dict) or set(semantic) != {field, *extra_keys}:
        return []
    entries = semantic[field]
    if not isinstance(entries, list) or not entries:
        return []
    out = []
    ids = set()
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"anchorFactId", *extra_fields}:
            return []
        fid = entry["anchorFactId"]
        if not isinstance(fid, str) or fid not in units or fid in ids or units[fid]["kind"] != kind:
            return []
        ids.add(fid)
        out.append((units[fid], entry))
    return out if ids == {fid for fid, a in units.items() if a["kind"] == kind} else []


def resolve(data, accepted, apply):
    pending, applications = [], []
    sources = collections.defaultdict(set)
    projects = data["stats"].get("projects", {})
    for target in data.get("s5_targets", []):
        if target.get("trace") == "no_trace":
            continue
        tid = target["target_id"]
        decision = accepted.get(tid)
        if not decision:
            pending.append(target)
            continue
        record = dict(targetId=tid, decisionId=decision["decisionId"], revision=decision["revision"],
                      source=decision["source"], effect="needsEvidence")
        applications.append(record)
        units = selected(target, decision, projects)
        review = target.get("review") or {}
        remaining = True
        if units and decision["verdict"] == "fail" and decision.get("semantic") == {}:
            # 불완전한 범위의 다른 후보까지 한 번에 닫지 않는다.
            if review.get("exhaustive") and any(a["kind"] == "counterexample" for a in units.values()):
                record["effect"] = "applied"
                remaining = False
        elif units and decision["verdict"] == "accept":
            used = apply(target, decision, units)
            if used:
                record["effect"] = "applied"
                remaining = (not review.get("exhaustive") or
                             any(a["unitId"] not in used for a in review.get("anchors", [])))
        if record["effect"] == "applied":
            sources[target["var"]].add(decision["source"])
        if remaining:
            pending.append(target)
    data["reviewApplications"] = applications
    data["s5_targets"] = pending
    return sources


def waiting(data, var):
    extra = sum(sum(data["stats"].get(field, {}).get(var, {}).values()) for field in
                ("reviewOmittedByRepo", "reviewMissingByRepo", "reviewDependentByRepo"))
    return extra + sum(t["var"] == var for t in data["s5_targets"])


def settle(data, var, value, sources):
    rec = data["variables"][var]
    n = waiting(data, var)
    rec["waiting_n"] = n
    if isinstance(rec.get("s5"), dict):
        rec["s5"].update(waiting=n, status="대기" if n else "완료")
        if "pending" in rec["s5"]:
            rec["s5"]["pending"] = n
    rec["value"] = None if n and not value else value
    if sources.get(var):
        rec["reviewSources"] = sorted(sources[var])
        rec["state"] = ("value_llm" if sources[var] == {"llm"} else "value_review") if rec["value"] is not None else None
    elif rec["value"] is None:
        rec["state"] = None
    elif rec["state"] in (None, "value_llm", "unknown_failed"):
        rec["state"] = "value_rule" if value else "zero_unused"
    return n
