"""AI S5에서 읽은 범위를 확인하고 현재 사람에게 결속한 관리자 판정만 집계한다."""
import ast
from collections import Counter
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re

import cat_ai_rules as R


def _point(kind, path, start, end, unit=None):
    point = dict(kind=kind, path=path, start=start, end=end)
    if unit is not None:
        point["unitId"] = unit
    return point


def _proof(anchors, refs):
    return dict(anchors=anchors, references=refs, complete=True, individual=True)


def _identifier(path, kind, line):
    return hashlib.sha256(f"{kind}:{path}:{line}".encode()).hexdigest()


def _body(text, start, end):
    # S5가 실제로 보여 주는 범위에 파일 전체가 있어야 외부에 가린 선언이 없다.
    if start != 1 or not text or len(text.splitlines()) > end:
        return []
    try:
        return ast.parse(text).body
    except (SyntaxError, ValueError, RecursionError):
        return []


def integration_proof(rs, path, window):
    if not path.endswith(".py"):
        return None
    text = rs.texts[path]
    body = _body(text, *window)
    if body and all(isinstance(node, (ast.Import, ast.ImportFrom)) for node in body):
        return _proof([_point("counterexample", path, 1, len(text.splitlines()))], [])
    # SDK import, 선택적인 클라이언트 생성, 고정된 getattr로 실제 호출한 식만 결속한다.
    if not body or not isinstance(body[0], (ast.Import, ast.ImportFrom)) or len(body[0].names) != 1:
        return None
    scan = rs.scans[path]
    if "getattr" in scan.alias or "getattr" in scan.env:
        return None
    declarations, calls = body[:1], body[1:]
    if calls and isinstance(calls[0], ast.Assign):
        assignment = calls[0]
        if not (len(assignment.targets) == 1 and isinstance(assignment.targets[0], ast.Name)
                and isinstance(assignment.value, ast.Call) and not assignment.value.args and not assignment.value.keywords):
            return None
        declarations.append(assignment)
        calls = calls[1:]
    if not 1 <= len(calls) <= 32:
        return None
    anchors, pairs = [], {}
    for stmt in calls:
        if not (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call)):
            return None
        method = stmt.value.func
        if not (isinstance(method, ast.Call) and isinstance(method.func, ast.Name) and method.func.id == "getattr"
                and len(method.args) == 2 and not method.keywords and isinstance(method.args[1], ast.Constant)
                and isinstance(method.args[1].value, str)):
            return None
        resolved = (scan.res(method.args[0]) or "") + "." + method.args[1].value
        pair = next(([provider, kind] for pattern, provider, kind, _ in R.PY_API if pattern.search(resolved)), None)
        if not pair:
            return None
        unit = _identifier(rs.repo.key + "/" + path, "call", stmt.lineno)
        if unit in pairs:
            return None
        anchors.append(_point("ai_call", path, stmt.lineno, stmt.end_lineno, unit))
        pairs[unit] = pair
    refs = [_point(kind, path, node.lineno, node.end_lineno)
            for kind, node in zip(("sdk_import", "client"), declarations)]
    return dict(_proof(anchors, refs), pairs=pairs)


def _sdk_call(scan, expr, function):
    if isinstance(expr, ast.Await):
        expr = expr.value
    if isinstance(expr, ast.Call) and any(s.get("func") == function and s.get("line") == expr.lineno
                                         and s.get("rule") == "py-sdk" for s in scan.sites):
        if any(pattern.search(scan.res(expr.func) or "") for pattern, *_ in R.PY_API):
            return expr
    return None


def _function(body, scan, idx):
    if idx is not None and idx < len(scan.funcs):
        fn = scan.funcs[idx]
        matches = [f for f in body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))
                   and f.name == fn["name"]]
        if len(matches) == 1 and matches[0].lineno == fn["start"]:
            return matches[0]
    return None


def _unique_bindings(body):
    """함수·import·클라이언트 이름이 모듈에서 다시 쓰였으면 코드를 같은 호출로 확정할 수 없다."""
    names = []
    for stmt in body:
        if isinstance(stmt, (ast.Import, ast.ImportFrom)):
            names.extend(alias.asname or alias.name.split(".")[0] for alias in stmt.names)
        elif isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
            names.append(stmt.targets[0].id)
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            names.append(stmt.name)
        elif not isinstance(stmt, ast.Expr):
            return False
    return len(set(names)) == len(names)


def _model_save(rs, path, hit, body):
    # 저장한 객체와 같은 지역 이름으로 추정기를 생성하고 학습했다는 S2 규칙 근거가 있어야 한다.
    scan = rs.scans[path]
    for stmt in body:
        if stmt.lineno != hit["line"] or not isinstance(stmt, ast.Expr) or not isinstance(stmt.value, ast.Call):
            continue
        call = stmt.value
        if not call.args or not isinstance(call.args[0], ast.Name):
            return None
        name = call.args[0].id
        trained = {x["line"] for x in scan.tech if x["tech"] == "model_training" and x["strong"]
                   and x["func"] is None and x["line"] < stmt.lineno}
        for train in body:
            if not (train.lineno in trained and isinstance(train, ast.Expr) and isinstance(train.value, ast.Call)):
                continue
            method = train.value.func
            if isinstance(method, ast.Attribute) and isinstance(method.value, ast.Name) and method.value.id == name:
                anchor = _point("technique", path, stmt.lineno, stmt.end_lineno, _identifier(path, "save", stmt.lineno))
                return _proof([anchor], [_point("training", path, train.lineno, train.end_lineno),
                                         _point("implementation", path, 1, len(rs.texts[path].splitlines()))])
    return None


def technique_proof(rs, path, hit, window):
    # 한 함수의 실제 SDK 응답이 다음 SDK 호출의 인자에 쓰인 경우. 단순히 두 번 부른 것은 보류.
    if (hit["rule"] not in ("2+llm-calls-one-func", "model-dump")
            or hit.get("cell") is not None or not path.endswith(".py")):
        return None
    text = rs.texts[path]
    body = _body(text, *window)
    if not _unique_bindings(body):
        return None
    if hit["rule"] == "model-dump":
        return _model_save(rs, path, hit, body)
    scan = rs.scans[path]
    idx = hit.get("func")
    fn = _function(body, scan, idx)
    if not fn or len(fn.body) != 2:
        return None
    first, last = fn.body
    if not (isinstance(first, ast.Assign) and len(first.targets) == 1 and isinstance(first.targets[0], ast.Name)
            and _sdk_call(scan, first.value, idx) and isinstance(last, ast.Return)):
        return None
    second = _sdk_call(scan, last.value, idx)
    if not second:
        return None
    inputs = second.args + [k.value for k in second.keywords]
    if any(isinstance(n, ast.Name) and n.id == first.targets[0].id for arg in inputs for n in ast.walk(arg)):
        unit = _identifier(path, "technique", first.lineno)
        return _proof([_point("technique", path, first.lineno, last.end_lineno, unit)],
                      [_point("implementation", path, 1, len(text.splitlines()))])
    return None


def feature_proof(rs, path, site, window, feature_key):
    if site.get("cell") is not None or not path.endswith(".py"):
        return None
    text = rs.texts[path]
    body = _body(text, *window)
    if not _unique_bindings(body):
        return None
    scan = rs.scans[path]
    idx = site.get("func")
    fn = _function(body, scan, idx)
    if not fn or fn.decorator_list or len(fn.body) != 1 or not isinstance(fn.body[0], ast.Return):
        return None
    result = _sdk_call(scan, fn.body[0].value, idx)
    if not result or result.lineno != site["line"]:
        return None
    routes = []
    for stmt in body:
        if not isinstance(stmt, ast.Expr) or not isinstance(stmt.value, ast.Call):
            continue
        call = stmt.value
        if scan.res(call.func) != "fastapi.FastAPI().add_api_route" or stmt.lineno <= fn.end_lineno:
            continue
        if not (len(call.args) == 2 and isinstance(call.args[1], ast.Name) and call.args[1].id == fn.name):
            continue
        route = call.args[0]
        if not (isinstance(route, ast.Constant) and isinstance(route.value, str) and route.value.startswith("/")
                and len(call.keywords) == 1 and call.keywords[0].arg == "methods"):
            return None
        methods = call.keywords[0].value
        if not (isinstance(methods, (ast.List, ast.Tuple)) and len(methods.elts) == 1
                and isinstance(methods.elts[0], ast.Constant)
                and methods.elts[0].value in ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")):
            return None
        entry = methods.elts[0].value + " " + route.value
        routes.append(_point("entrypoint", path, stmt.lineno, stmt.end_lineno,
                             feature_key(rs.proj, "http", entry)))
    if len(routes) == 1:
        return _proof(routes + [_point("ai_call", path, result.lineno, result.end_lineno)],
                      [_point("implementation", path, 1, len(text.splitlines()))])
    return None


def tool_proof(rs, path, text):
    # 고정된 Copilot 설정에서 생성기 표시는 다른 작성자의 줄, 실제 설정 단계는 본인의 줄이어야 한다.
    if path not in (".github/workflows/copilot-setup-steps.yml", ".github/workflows/copilot-setup-steps.yaml"):
        return None
    lines = text.splitlines()
    if not 0 < len(lines) <= 120:
        return None
    if not any(R.GEN_FINGERPRINT.search(line) and rs.own.is_mine(path, n) is False
               for n, line in enumerate(lines, 1)):
        return None
    context = "\n".join(lines)
    steps = re.search(r"(?m)^jobs:\s*\n  copilot-setup-steps:\n(?:    runs-on: [\w-]+\n)?    steps:\s*$", context)
    if not steps:
        return None
    start = context[:steps.end()].count("\n") + 1
    for n, line in enumerate(lines[start:], start + 1):
        if line.strip() and not line.startswith("      "):
            break
        if re.fullmatch(r"      - run: [^|>#\s].*", line) and rs.own.is_mine(path, n) is True:
            return _proof([_point("ai_activity", path, n, n, _identifier(path, "tool", n))],
                          [_point("configuration", path, 1, len(lines))])
    return None


@lru_cache(maxsize=1)
def _options():
    # 발행하는 카탈로그와 같은 enum과 입력 필드를 쓴다. S2는 격리 하위 프로세스에서도 실행된다.
    path = Path(__file__).resolve().parents[1] / "defs/review-catalog.json"
    cat = json.loads(path.read_text(encoding="utf-8"))
    return {(v["id"], o["id"]): o for c in cat["categories"] if c["code"] == "A"
            for v in c["variables"] for o in v["options"]}


def _validated(target, choice, projects, is_example):
    vid = "ai." + target["var"]
    option = _options().get((vid, target.get("template")))
    verdict = choice.get("verdict")
    if (not option or choice.get("variableId") != vid or choice.get("optionId") != option["id"]
            or verdict not in option["verdicts"] or verdict == "needs_evidence" or target.get("truncated")
            or target.get("material", {}).get("commits")):
        return None
    # 구판 S5에는 예제의 실제 SDK 호출도 들어갈 수 있다. 결속 뒤에도 원래 측정 범위를 적용한다.
    if vid == "ai.integrations":
        files = target.get("material", {}).get("files")
        if not files or any(not isinstance(f, dict) or not isinstance(f.get("path"), str)
                            or is_example(f["path"]) for f in files):
            return None
    proof = target.get("review") or {}
    if proof.get("truncated") or proof.get("dynamic"):
        return None
    repo = target["repo"]
    selected = choice.get("localFactIds")
    units = choice.get("localUnits")
    if not (isinstance(selected, list) and selected and all(isinstance(f, str) for f in selected)
            and isinstance(units, list) and units):
        return None
    bindings = {}
    for u in units:
        if (not isinstance(u, dict) or u.get("factId") not in selected or u.get("factId") in bindings
                or u.get("repo") != repo or u.get("project") != projects.get(repo, repo)
                or not isinstance(u.get("unitId"), str) or not u["unitId"]):
            return None
        bindings[u["factId"]] = u
    semantic = choice.get("semantic")
    if verdict == "fail":
        negative = any(a.get("kind") in ("counterexample", "scope_coverage") for a in proof.get("anchors", []))
        return [] if semantic == {} and negative else None
    field, = option["semanticFields"]
    if not isinstance(semantic, dict) or set(semantic) != {field["key"]}:
        return None
    allowed = field["allowed"]
    entries = semantic[field["key"]]
    if not isinstance(entries, list) or not allowed["min"] <= len(entries) <= allowed["max"]:
        return None
    rows, seen = [], set()
    enums = allowed.get("enums", {})
    roles = {d["kind"] for d in proof.get("anchors", []) + proof.get("references", [])}
    if (proof or vid != "ai.integrations") and not set(option["requiredFactKinds"]) <= roles:
        return None
    anchors = {a["unitId"] for a in proof.get("anchors", []) if "unitId" in a and a["kind"] == allowed["anchorKind"]}
    for row in entries:
        if (not isinstance(row, dict) or row.keys() != {"anchorFactId", *enums}
                or not isinstance(row["anchorFactId"], str)):
            return None
        unit = bindings.get(row["anchorFactId"])
        if (unit is None or unit["unitId"] in seen or (anchors and unit["unitId"] not in anchors)
                or any(row[k] not in values for k, values in enums.items())):
            return None
        if "pairs" in proof and proof["pairs"].get(unit["unitId"]) != [row["provider"], row["kind"]]:
            return None
        seen.add(unit["unitId"])
        rows.append((unit["unitId"], row))
    return rows


def _merge_list(rec, field, repo, values):
    by_repo = rec.setdefault(field, {})
    local = set(by_repo.get(repo, [])) | set(values)
    by_repo[repo] = sorted(local)
    rec.setdefault("by_repo", {})[repo] = len(local)
    return {x for values in by_repo.values() for x in values}


def _apply_positive(vid, rec, target, rows):
    repo = target["repo"]
    if vid == "ai.integrations":
        pairs = [r["provider"] + "/" + r["kind"] for _, r in rows]
        have = _merge_list(rec, "pairs_by_repo", repo, pairs)
        parts = rec["parts"]
        have.update(parts["pairs"])
        parts.update(pairs=sorted(have), providers=sorted({p.split("/", 1)[0] for p in have}),
                     local_pairs=sorted(set(parts.get("local_pairs", [])) | {
                         p for p in pairs if R.LOCAL_PROV.search(p) or p.startswith("Ollama/")}))
        rec["value"] = len(have)
    elif vid == "ai.techniques":
        have = _merge_list(rec, "techs_by_repo", repo, [r["technique"] for _, r in rows])
        parts = rec["parts"]
        have.update(parts["llm_list"] + parts["ml_list"])
        llm, ml = sorted(have.intersection(R.TECH_LLM)), sorted(have.intersection(R.TECH_ML))
        parts.update(llm_list=llm, ml_list=ml, llm=len(llm), ml=len(ml))
        rec["value"] = len(llm) + len(ml)
    elif vid == "ai.features":
        # 생산자가 기존 규칙과 같은 (현재 프로젝트, 종류, 진입점)의 식별자를 준다.
        keys = [unit for unit, _ in rows]
        if not all(re.fullmatch(r"[0-9a-f]{8}", k) for k in keys):
            return False
        if rec.get("value") and not rec.get("features_by_repo"):
            return False
        have = _merge_list(rec, "features_by_repo", repo, keys)
        rec["value"] = len(have)
    elif vid == "ai.verified_prs":
        # PR 번호는 공통 의미값이 아니다. 이번 자료에 결속한 PR과 기존 규칙의 머지 조건을 확인한다.
        result = target.get("rule_result") or {}
        n = result.get("pr")
        if (type(n) is not int or n <= 0 or result.get("merged") is not True or rows[0][0] != f"pr:{n}"
                or "prs_by_repo" not in rec):
            return False
        _merge_list(rec, "prs_by_repo", repo, [n])
        rec["value"] = sum(rec["by_repo"].values())
    elif vid == "ai.tool_trace":
        rec.setdefault("by_repo", {})[repo] = True
        rec["value"] = True
    return True


def reviewed(data, accepted, finalize, person, limits, is_example):
    targets = [t for t in data.get("s5_targets", []) if t.get("trace") != "no_trace"]
    out = finalize(person, dict(data, s5_targets=targets), {})
    targets = out["s5_targets"]
    out["reviewApplications"] = []
    stats, variables = out.setdefault("stats", {}), out["variables"]
    projects = stats.get("projects", {})
    pending = []
    counts = Counter(t["target_id"] for t in targets)
    for t in targets:
        tid, vid = t["target_id"], "ai." + t["var"]
        choice = accepted.get(tid)
        if not isinstance(choice, dict) or choice.get("source") not in ("admin", "auto", "llm"):
            pending.append(t)
            continue
        rec = variables.get(vid)
        rows = _validated(t, choice, projects, is_example) if counts[tid] == 1 and rec is not None else None
        applied = rows is not None and (not rows or _apply_positive(vid, rec, t, rows))
        out["reviewApplications"].append(dict(targetId=tid, decisionId=choice["decisionId"], revision=choice["revision"],
                                              source=choice["source"], effect="applied" if applied else "needsEvidence"))
        accepted_units = {u for u, _ in rows} if rows else set()
        known_pairs = (t.get("review") or {}).get("pairs", {})
        if not applied or (rows and known_pairs.keys() - accepted_units):
            pending.append(t)
        if applied:
            sources = rec.setdefault("reviewSources", [])
            if choice["source"] not in sources:
                sources.append(choice["source"])
            if rows:
                rec["state"] = "value_llm" if set(sources) == {"llm"} else "value_rule"
    out["s5_targets"] = pending
    waiting = Counter("ai." + t["var"] for t in pending)
    omitted = stats.get("reviewOmitted")
    caps = set()
    if omitted is None:
        # 구판은 상한 도달 시 정확한 생략 개수를 남기지 않았다. 별도 coverage 상태로 보존한다.
        ts = Counter("ai." + t["var"] for t in targets)
        caps = {vid for vid, limit in limits.items() if vid != "ai.techniques" and ts[vid] >= limit}
        techs = Counter(t["template"] for t in targets if t["var"] == "techniques")
        if any(n >= (4 if option == "ai.technique.any" else limits["ai.techniques"]) for option, n in techs.items()):
            caps.add("ai.techniques")
    else:
        caps = {vid for vid, count in omitted.items() if count}
        waiting.update(omitted)
    stats["reviewCapBound"] = sorted(caps)
    summary = out["finalized"]["summary"]
    for vid, rec in variables.items():
        if "s5" not in rec and vid not in caps:
            continue
        n = waiting[vid]
        s5 = rec.setdefault("s5", {})
        s5["waiting"] = rec["s5_waiting"] = n
        coverage_unknown = vid in caps and omitted is None
        if coverage_unknown:
            s5["coverageUnknown"] = True
            s5["pending"] = max(n, 1)
        summary[vid[3:]] = s5
        if not rec.get("value"):
            if n or coverage_unknown:
                rec["value"], rec["state"] = None, None
            else:
                rec["value"] = False if vid == "ai.tool_trace" else 0
                rec["state"] = "value_rule"
    out["finalized"]["complete"] = not pending and not caps
    return out
