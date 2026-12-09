"""현재 실행에 다시 결속된 관리자 판정을 백엔드의 기존 S5 계산 입력으로 옮긴다."""
from collections import Counter, defaultdict
from functools import lru_cache
import hashlib
import json
import re
from pathlib import Path


@lru_cache(maxsize=1)
def _options():
    path = Path(__file__).resolve().parents[1] / "defs" / "review-catalog.json"
    catalog = json.loads(path.read_text(encoding="utf-8"))
    return {(v["id"], o["id"]): o for c in catalog["categories"] if c["code"] == "B"
            for v in c["variables"] for o in v["options"]}


def unit_key(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def _valid_semantic(option, semantic, verdict, units):
    typed = option["id"] in ("API4.response_shape", "API7.external_call", "sec4_api")
    if verdict == "fail" and not typed:
        return semantic == {}  # bind가 현재 근거의 반례/전체 범위를 검증했다.
    fields = option["semanticFields"]
    if set(semantic) != {f["key"] for f in fields}:
        return False
    for field in fields:
        value, allowed = semantic[field["key"]], field["allowed"]
        if field["type"] == "enum":
            if value not in allowed:
                return False
        elif field["type"] == "unitList":
            if not isinstance(value, list) or not allowed["min"] <= len(value) <= allowed["max"]:
                return False
            selected = set()
            for row in value:
                if not isinstance(row, dict) or row.keys() != {"anchorFactId"}:
                    return False
                unit = units.get(row["anchorFactId"])
                if not unit or unit in selected:
                    return False
                selected.add(unit)
        else:
            return False
    if not typed:
        return True
    if option["id"] == "API4.response_shape":
        return verdict == {"fields": "accept", "model": "fail", "no_db": "exempt"}[semantic["shape"]]
    if option["id"] == "API7.external_call":
        checks = (semantic["timeout"], semantic["failureHandling"])
        if semantic["callType"] == "internal":
            return verdict == "exempt"
        return (verdict == "fail" and "no" in checks) or (verdict == "accept" and checks == ("yes", "yes"))
    if semantic["kind"] in ("none", "admin") or (semantic["kind"] == "self" and semantic["target_in"] == "none"):
        return verdict == "exempt"
    checked = semantic["shape"] in ("compare", "owner_query", "guard", "preauthorize")
    return (semantic["owner_check"] == "yes") == checked and verdict == ("accept" if checked else "fail")


def _answer(t, a, data):
    vid, template = t["var"], t["template"]
    option = _options().get((vid, template))
    if (not option or t.get("trace") == "no_trace" or a.get("variableId") != vid or a.get("optionId") != template
            or a.get("source") not in ("admin", "auto", "llm") or a.get("verdict") == "needs_evidence"
            or a.get("verdict") not in option["verdicts"]):
        return None
    facts, local = a.get("localFactIds"), a.get("localUnits")
    if not isinstance(facts, list) or not isinstance(local, list) or not local:
        return None
    units = {}
    project = (data.get("stats", {}).get("projects") or {}).get(t["repo"], t["repo"])
    for u in local:
        if (not isinstance(u, dict) or u.get("repo") != t["repo"] or u.get("project") != project
                or not isinstance(u.get("factId"), str) or u["factId"] not in facts or u["factId"] in units
                or not isinstance(u.get("unitId"), str) or not u["unitId"]):
            return None
        units[u["factId"]] = u["unitId"]
    semantic, verdict = a.get("semantic"), a["verdict"]
    if not isinstance(semantic, dict) or not _valid_semantic(option, semantic, verdict, units):
        return None
    unit = t.get("unit")
    if unit and unit not in units.values():
        return None
    if vid in ("backend.api.API3", "backend.api.API4", "backend.api.API7", "backend.api.API9"):
        matched = [u for u in data["variables"].get(vid, {}).get("_units", ())
                   if u.get("repo") == t["repo"] and u.get("target") == t["target_id"] and u.get("rule") == "unclear"]
        if len(matched) != 1 or matched[0].get("unit") not in units.values():
            return None
    elif not vid == "backend.gate" and vid not in data["variables"]:
        return None
    value = semantic
    if template == "API4.response_shape" and verdict == "exempt":
        value = "nodata"
    elif template == "API7.external_call" and verdict == "exempt":
        value = "internal"
    return dict(decision="yes" if verdict == "accept" else "no", value=value, source=a["source"], verdict=verdict)


def answers(data, accepted):
    rows = data.get("s5_targets", ())
    count = Counter(t["target_id"] for t in rows)
    result = {}
    for t in rows:
        tid = t["target_id"]
        if tid not in accepted or count[tid] != 1:
            continue
        answer = _answer(t, accepted[tid], data)
        if answer:
            result[tid] = answer
    return result


def _source(sources):
    return next(source for source in ("admin", "auto", "llm") if source in sources)


def finish(data, out, accepted, used):
    targets = {t["target_id"]: t for t in out.get("s5_targets", ())}
    repo_sources = defaultdict(lambda: defaultdict(set))
    applications = []
    for t in data.get("s5_targets", ()):
        tid = t["target_id"]
        if tid not in accepted:
            continue
        d = accepted[tid]
        applied = tid in used and tid in targets
        applications.append(dict(targetId=tid, decisionId=d["decisionId"], revision=d["revision"],
                                 source=d["source"], effect="applied" if applied else "needsEvidence"))
        if applied:
            repo_sources[t["var"]][t["repo"]].add(d["source"])
    for vid, by in repo_sources.items():
        v = out["variables"][vid]
        v["reviewSources"] = {rk: sorted(sources) for rk, sources in by.items()}
        src = _source(set().union(*by.values()))
        if v.get("state") == "value_llm" or (v.get("value") is not None and not str(v.get("state")).startswith("unknown")):
            v["state"] = "value_" + src
        parent = vid.rpartition(".")[0]
        if parent in out["variables"] and out["variables"][parent].get("value") is not None:
            p = out["variables"][parent]
            p["state"] = "value_" + _source({src, str(p["state"]).removeprefix("value_")})
        for rk, sources in by.items():
            item = v.get("by_repo", {}).get(rk)
            if isinstance(item, dict) and item.get("state") == "value_llm":
                item["state"] = "value_" + _source(sources)
    out["reviewApplications"] = applications
    out["s5_targets"] = [t for t in out.get("s5_targets", ()) if t["target_id"] not in used]
    st = out.setdefault("stats", {})
    waiting = Counter(t["var"] for t in out["s5_targets"])
    coverage_known = True
    for vid, v in out["variables"].items():
        measured = (v.get("s5") or {}).get("waiting", 0)
        if isinstance(measured, int):
            waiting[vid] = max(waiting[vid], measured)
        if "candidate_coverage_unknown" in v.get("reviewReasons", {}).values():
            coverage_known = False
    st["s5_waiting"] = sum(waiting.values())
    st["complete"] = not st["s5_waiting"] and coverage_known
    return out


def gate_reasons(data, variables, supported, unavailable):
    for vid in variables:
        v = data["variables"].get(vid)
        if v is None or not unavailable:
            continue
        v["reviewReasons"] = dict(unavailable)
        if not supported:
            v.update(value=None, state="unknown_no_rule")


def _point(kind, path, first, last=None, **fields):
    return dict(kind=kind, path=path, start=first, end=last or first, **fields)


def _single_line(lines, pattern):
    found = [(i, m) for i, line in enumerate(lines, 1) if (m := pattern.fullmatch(line.strip()))]
    return found[0] if len(found) == 1 else (None, None)


def _javascript_lines(text):
    import cat_backend_a_oc as oc

    clean, masked = oc.strip_c(text)
    return [line if visible.strip() else '' for line, visible in zip(clean.splitlines(), masked.splitlines())]


def _mongoose_context(lines):
    """동일 파일의 실제 import 및 단일 모델 선언을 확인한다."""
    driver, _ = _single_line(lines, re.compile(r"""const mongoose\s*=\s*require\(['"]mongoose['"]\);?"""))
    model, decl = _single_line(lines, re.compile(
        r"""const ([A-Z]\w*)\s*=\s*mongoose\.model\(['"]\w+['"],\s*new mongoose\.Schema\(\{[^{}]*\}\)\);?"""))
    if driver and model and driver < model:
        return driver, model, decl.group(1)
    return None


def express_gate_proof(repo, ctx, files):
    """이미 읽은 Express 라우트 안의 실제 Mongoose distinct 호출과 같은 파일의 본인 50줄을 고정한다."""
    import backend_gate as G

    route_lines = {(e['file'], e['line']) for e in ctx['routes'] if e.get('fw') == 'express' and e['verb'] == 'GET'}
    for path, start, end in files:
        if 'express' not in ctx['file_fw'].get(path, ()) or not path.endswith(('.js', '.cjs')):
            continue
        text = ctx['texts'].get(path)
        if not text:
            continue
        lines = _javascript_lines(text)
        mongo = _mongoose_context(lines)
        stack, _ = _single_line(lines, re.compile(r"""const express\s*=\s*require\(['"]express['"]\);?"""))
        app_line, app = _single_line(lines, re.compile(r'const (\w+)\s*=\s*express\(\);?'))
        if not mongo or not stack or not app_line or app_line < stack:
            continue
        model = re.escape(mongo[2])
        # 이 형식은 라우트 → 인라인 본문 → 모델을 한 줄에서 추적할 수 있다.
        route = re.compile(re.escape(app.group(1)) + r"""\.get\(['"][^'"]+['"],\s*async\s*\(req,\s*res\)\s*=>\s*\{\s*"""
                           r'const (\w+)\s*=\s*await ' + model + r"""\.distinct\(['"]\w+['"]\);\s*res\.json\(\1\);\s*\}\);?""")
        local_lines = G.own_set(repo, path)
        if not local_lines:
            continue
        counted = [i for i, ln in enumerate(G.masked_lines(path, text), 1) if ln.strip() and i in local_lines]
        if len(counted) < 50:
            continue
        for n in range(max(start, app_line + 1, mongo[1] + 1), min(end, len(lines)) + 1):
            if (path, n) in route_lines and n in local_lines and route.fullmatch(lines[n - 1].strip()):
                unit = unit_key(path, n, 'gate')
                return dict(complete=True, individual=True, anchors=[_point('handler', path, n, unitId=unit)],
                            references=[_point('stack', path, stack, app_line),
                                        _point('db_access', path, n, role='query'),
                                        _point('db_access', path, mongo[0], mongo[1], role='model_declaration'),
                                        _point('authored_backend', path, counted[0], counted[49])])
    return None


def express_owner_proof(text, api):
    """직접 인증한 사용자와 같은 함수 안에서 읽고 삭제하는 모델 자원을 검토할 수 있다."""
    if not text or not api.get('followed') or api['verb'] != 'DELETE':
        return None
    path, first, last = api['followed'][0]
    if path != api['file'] or not path.endswith(('.js', '.cjs')):
        return None
    lines = _javascript_lines(text)
    if not 1 <= api['line'] <= first <= last <= min(len(lines), api['line'] + 60):
        return None
    mongo = _mongoose_context(lines)
    signing, _ = _single_line(lines, re.compile(r"""const jwt\s*=\s*require\(['"]jsonwebtoken['"]\);?"""))
    if not mongo or not signing:
        return None
    body = '\n'.join(lines[api['line'] - 1:last])
    user = re.search(r'req\.user\s*=\s*jwt\.verify\(req\.headers\.authorization,\s*process\.env\.\w+\)', body)
    lookup = re.search(r'const (\w+)\s*=\s*await ' + re.escape(mongo[2]) + r'\.findById\(req\.params\.(\w+)\)', body)
    if not user or not lookup or (':' + lookup.group(2)) not in api['path']:
        return None
    row = re.escape(lookup.group(1))
    if not (re.search(r'\b' + row + r'\.ownerId\b', body) and re.search(r'\breq\.user\.id\b', body)
            and re.search(r'\b' + row + r'\.deleteOne\(\)', body) and 'ownerId:' in lines[mongo[1] - 1]):
        return None
    unit = unit_key(path, api['line'], api['verb'], api['path'])
    return dict(complete=False, individual=True, anchors=[_point('owner_api', path, api['line'], last, unitId=unit)],
                references=[_point('model_declaration', path, mongo[0], mongo[1]), _point('auth_library', path, signing)])
