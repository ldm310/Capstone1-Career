"""관리자 보정의 카탈로그, 관측 문맥 키, 판정 의미 입력 계약."""
import hashlib
import json
import re
from pathlib import Path

CATALOG = Path(__file__).with_name("defs") / "review-catalog.json"
DIGEST = re.compile(r"[0-9a-f]{64}")
ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.:@-]{0,127}")
UUID4 = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
IDENTIFIER = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,47}")
SEGMENT = re.compile(r"(?:[a-zA-Z][a-zA-Z0-9_-]{0,47}|\{x\})")
SENSITIVE = re.compile(r"(?:^|[-_.])(?:password|passwd|secret|credentials?|tokens?|api[-_]?keys?|private[-_]?keys?)(?:$|[-_.])"
                       r"|gh[pousr]_|github_pat_|AKIA[0-9A-Z]|^sk[-_]"
                       r"|(?:sk-(?:ant|proj)-|(?<![a-z0-9])sk-)[a-z0-9_-]{12,}", re.I)
LINK_KEYS = set("requestId action memberId jobId itemId expectedItemRevision expectedRuleRevision "
                "catalogRevision variableId optionId verdict selectedFactIds semantic".split())
CONTEXT_KEYS = set("template meterRevision definitionRevision evidenceRevision authorship analysisScope "
                   "scopeDigest complete anchors references".split())
ANCHOR_KEYS = set("kind role relation pathDigest sourceDigest digest start end".split())


class ReviewError(ValueError):
    """입력의 원문을 포함하지 않는, 웹·워커가 처리할 수 있는 오류."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _require(condition, code):
    if not condition:
        raise ReviewError(code)


def _matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _canonical(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def catalog():
    """릴리스에서 발행할 목록을 읽는다. 호출자는 독립된 사본을 받는다."""
    return json.loads(CATALOG.read_text(encoding="utf-8"))


def _range(start, end):
    return type(start) is int and type(end) is int and 1 <= start <= end


def _anchor(anchor):
    if not isinstance(anchor, dict) or anchor.keys() != ANCHOR_KEYS:
        return False
    if not all(_matches(ID, anchor[k]) for k in ("kind", "role", "relation")):
        return False
    if not all(_matches(DIGEST, anchor[k]) for k in ("pathDigest", "sourceDigest", "digest")):
        return False
    a, b = anchor["start"], anchor["end"]
    return _range(a, b) or (type(a) is int and type(b) is int and a == b == 0)


def context_key(context):
    """고정 출처를 읽고 귀속·참조를 확인한 수집기만 완전성을 선언할 수 있다."""
    if not isinstance(context, dict) or context.keys() != CONTEXT_KEYS or context["complete"] is not True:
        return None
    if context["authorship"] not in ("verified_lines", "verified_repository") or context["analysisScope"] not in ("full", "subset"):
        return None
    if not all(_matches(ID, context[k]) for k in ("template", "meterRevision", "definitionRevision", "evidenceRevision")):
        return None
    if not _matches(DIGEST, context["scopeDigest"]):
        return None
    normalized = dict(context)
    for field in ("anchors", "references"):
        values = context[field]
        if not isinstance(values, list) or not all(_anchor(v) for v in values):
            return None
        if field == "anchors" and not values:
            return None
        ordered = sorted(values, key=_canonical)
        if any(a == b for a, b in zip(ordered, ordered[1:])):
            return None
        normalized[field] = ordered
    return hashlib.sha256(_canonical(normalized).encode()).hexdigest()


def _indexed(rows, key):
    _require(isinstance(rows, list), "invalid_evidence")
    result = {}
    for row in rows:
        _require(isinstance(row, dict) and _matches(ID, row.get(key)) and row[key] not in result, "invalid_evidence")
        result[row[key]] = row
    return result


def _source(ref):
    # 출처의 공개 상태와 정확한 내용을 수집기가 검증한다. 여기서는 고정된 위치의 형태를 재검사한다.
    if not (ref and ref.get("public") is True and type(ref.get("repoId")) is int and ref["repoId"] > 0
            and _matches(re.compile("[a-f0-9]{40}"), ref.get("commit"))):
        return False
    if "path" not in ref:
        return ref.get("start") in (None, 0) and ref.get("end") in (None, 0)
    path = ref["path"]
    if not isinstance(path, str) or len(path) > 480 or not _range(ref.get("start"), ref.get("end")):
        return False
    parts = path.split("/")
    return all(p not in ("", ".", "..") and not p.lower().startswith(".env") and p.lower() not in
               (".git", ".ssh", ".aws", ".npmrc", ".netrc", ".pypirc", "id_rsa", "id_ed25519")
               and not p.lower().endswith((".pem", ".key", ".p12", ".pfx", ".jks", ".keystore")) and not SENSITIVE.search(p)
               and not re.search(r"[\\:\x00-\x1f\x7f?#%]", p) for p in parts)


def _selected(item, ids):
    _require(isinstance(ids, list) and len(ids) <= 128 and all(_matches(ID, k) for k in ids), "invalid_selection")
    _require(len(set(ids)) == len(ids), "invalid_selection")
    facts = _indexed(item.get("facts"), "id")
    refs = _indexed(item.get("sourceRefs"), "id")
    selected = {}
    for k in ids:
        fact = facts.get(k)
        _require(fact is not None and all(_matches(ID, fact.get(f)) for f in ("kind", "role", "relation")), "invalid_selection")
        ids_ = fact.get("sourceRefIds")
        _require(isinstance(ids_, list) and ids_ and all(_matches(ID, i) and _source(refs.get(i)) for i in ids_), "invalid_evidence")
        selected[k] = fact
    return selected


def _identifier(value):
    return _matches(IDENTIFIER, value) and not SENSITIVE.search(value)


def _route(path):
    if not isinstance(path, str) or len(path) > 240 or not path.startswith("/"):
        return False
    return path == "/" or all(_matches(SEGMENT, p) and not SENSITIVE.search(p) for p in path[1:].split("/"))


def _unit_list(field, value, selected, bindings):
    allowed = field["allowed"]
    _require(isinstance(value, list) and allowed["min"] <= len(value) <= allowed["max"], "invalid_semantic")
    enums = allowed.get("enums", {})
    identifiers = allowed.get("identifiers", [])
    keys = {"anchorFactId", *enums, *identifiers}
    if field["type"] == "routeList":
        keys.add("path")
    seen_units = set()
    for unit in value:
        _require(isinstance(unit, dict) and unit.keys() == keys, "invalid_semantic")
        k = unit["anchorFactId"]
        _require(_matches(ID, k) and k in selected and selected[k]["kind"] == allowed["anchorKind"], "invalid_selection")
        local = bindings.get(k)
        _require(local is not None and all(isinstance(local.get(f), str) and local[f] for f in ("repo", "project", "unitId")),
                 "unbound_unit")
        identity = (local["repo"], local["project"], local["unitId"])
        _require(identity not in seen_units, "duplicate_unit")
        seen_units.add(identity)
        for name, choices in enums.items():
            bound_field = allowed.get("boundEnums", {}).get(name)
            bound_value = local.get(bound_field) if bound_field else None
            if bound_field and bound_field in local:
                _require(isinstance(bound_value, str) and unit[name] == bound_value, "invalid_semantic")
            _require(unit[name] in choices or (_identifier(unit[name]) and unit[name] == bound_value), "invalid_semantic")
        for name in identifiers:
            segments = [unit[name]]
            if name == allowed.get("targetIdentifier") and isinstance(unit[name], str):
                segments = unit[name].split(":", 1)
            _require(all(_identifier(segment) for segment in segments), "invalid_semantic")
        if field["type"] == "routeList":
            _require(_route(unit["path"]), "invalid_semantic")
    return sorted((dict(unit) for unit in value), key=_canonical)


def _field(field, value, selected, bindings):
    kind = field["type"]
    if kind in ("unitList", "routeList"):
        return _unit_list(field, value, selected, bindings)
    choices = field["allowed"]
    if kind == "enum":
        _require(isinstance(value, str) and value in choices, "invalid_semantic")
        return value
    if kind == "enumList":
        _require(isinstance(value, list) and value and all(isinstance(v, str) and v in choices for v in value)
                 and len(set(value)) == len(value), "invalid_semantic")
        return sorted(value)
    _require(kind == "flags" and isinstance(value, dict) and set(value) == set(choices)
             and all(type(v) is bool for v in value.values()), "invalid_semantic")
    return dict(value)


def _baas_operation(option, unit, local):
    sdk, target, operation = unit["sdk"], unit["collection"], unit["operation"]
    groups = option["sdkTargetOperations"][sdk]
    if ":" in target:
        return operation in groups.get(target.split(":", 1)[0] + ":", [])
    if operation in groups["collection"] or operation in groups.get(target, []):
        return True
    # S2는 이 경우에만 고정 동작 표 대신 실제 SDK 메서드 이름을 읽는다.
    return (sdk == "supabase" and target == "auth" and _identifier(operation)
            and operation == local.get("baasOperation") and operation not in option["excludedAuthOperations"])


def _semantic(option, semantic, selected, bindings):
    fields = {f["key"]: f for f in option["semanticFields"]}
    _require(semantic.keys() <= fields.keys() and all(not f["required"] or k in semantic for k, f in fields.items()),
             "invalid_semantic")
    result = {k: _field(fields[k], v, selected, bindings) for k, v in semantic.items()}
    if option["id"] in ("fe.api_url", "fe.api_file"):
        _require(len(result) == 1, "invalid_semantic")
        for unit in result.get("baas", []):
            _require(_baas_operation(option, unit, bindings[unit["anchorFactId"]]), "invalid_semantic")
    return result


def _backend_verdict(option, semantic):
    if option == "API4.response_shape":
        return {"fields": "accept", "model": "fail", "no_db": "exempt"}[semantic["shape"]]
    if option == "API7.external_call":
        if semantic["callType"] == "internal":
            return "exempt"
        checks = (semantic["timeout"], semantic["failureHandling"])
        if "no" in checks:
            return "fail"
        _require(checks == ("yes", "yes"), "insufficient_evidence")
        return "accept"
    if option == "sec4_api":
        if semantic["kind"] in ("admin", "none") or (semantic["kind"] == "self" and semantic["target_in"] == "none"):
            return "exempt"
        checked = semantic["shape"] in ("compare", "owner_query", "guard", "preauthorize")
        _require(checked == (semantic["owner_check"] == "yes"), "inconsistent_verdict")
        return "accept" if checked else "fail"
    return None


def _check_fact_conditions(option, semantic, selected):
    kinds = {f["kind"] for f in selected.values()}
    conditions = option.get("conditionalFactKinds", {})
    required = set(option["requiredFactKinds"])
    if option["id"] == "db.depth.unruled":
        # 로컬 단위마다 대응하는 튜닝·범위 증명이 있어야 한다. 다른 쿼리의 증명을 돌려쓸 수 없다.
        proof_kinds = set(conditions["operations.criterion:tuning"])
        tuning_relations = []
        for unit in semantic["operations"]:
            if unit["criterion"] == "tuning":
                tuning_relations.append(selected[unit["anchorFactId"]]["relation"])
        required.update(proof_kinds if tuning_relations else ())
        _require(len(set(tuning_relations)) == len(tuning_relations), "unrelated_evidence")
        for kind in proof_kinds:
            relations = {f["relation"] for f in selected.values() if f["kind"] == kind}
            _require(relations == set(tuning_relations), "insufficient_evidence")
    else:
        selectors = {f"{key}:{value}" for key, value in semantic.items() if isinstance(value, str)}
        if option["id"] == "API7.external_call" and semantic["callType"] == "internal":
            selectors = {"callType:internal"}
        for selector in selectors:
            required.update(conditions.get(selector, []))
        if len(kinds) > 1:
            _require(len({f["relation"] for f in selected.values()}) == 1, "unrelated_evidence")
    _require(kinds == required, "insufficient_evidence")


def validate_link(item, command, catalog):
    """현재 관측의 판정에 필요한 입력만 돌려준다. 원장의 동시성·소유권은 호출자가 검사한다."""
    _require(isinstance(item, dict) and isinstance(command, dict) and command.keys() == LINK_KEYS
             and command["action"] == "link", "invalid_command")
    _require(_matches(UUID4, command["requestId"]) and _matches(UUID4, command["jobId"])
             and _matches(re.compile("[a-f0-9]{32}"), command["memberId"])
             and all(type(command[k]) is int and command[k] >= 0 for k in ("expectedItemRevision", "expectedRuleRevision")),
             "invalid_command")
    _require(command["catalogRevision"] == catalog["catalogRevision"] and command["itemId"] == item.get("itemId")
             and command["expectedItemRevision"] == item.get("itemRevision"), "stale_observation")
    variable, oid, verdict = (command[k] for k in ("variableId", "optionId", "verdict"))
    _require(variable == item.get("observedVariable") and oid == item.get("optionId"), "incompatible_option")
    option = next((o for c in catalog["categories"] if c["code"] == item.get("category")
                   for v in c["variables"] if v["id"] == variable for o in v["options"] if o["id"] == oid), None)
    _require(option is not None and verdict in option["verdicts"], "incompatible_option")
    semantic = command["semantic"]
    _require(isinstance(semantic, dict), "invalid_semantic")
    selected = _selected(item, command["selectedFactIds"])
    if verdict == "needs_evidence":
        allowed = set(option["requiredFactKinds"]) | {"counterexample", "scope_coverage"}
        for kinds in option.get("conditionalFactKinds", {}).values():
            allowed.update(kinds)
        _require(all(f["kind"] in allowed for f in selected.values()), "invalid_selection")
        _require(not semantic, "invalid_semantic")
        return {}
    _require(item.get("scope") in ("individual", "common") and selected, "insufficient_evidence")
    bindings = _indexed(item.get("localUnits"), "factId")
    kinds = {f["kind"] for f in selected.values()}
    typed_verdict = oid in ("API4.response_shape", "API7.external_call", "sec4_api")
    local_ids = set(selected) & bindings.keys()
    _require(local_ids, "unbound_unit")
    for k in local_ids:
        _require(all(isinstance(bindings[k].get(f), str) and bindings[k][f] for f in ("repo", "project", "unitId")), "unbound_unit")
    _require(len({(bindings[k]["repo"], bindings[k]["project"]) for k in local_ids}) == 1, "unrelated_evidence")
    if verdict == "fail" and not typed_verdict:
        # 미충족은 실제 반례 또는 전 범위 검토에만 결속한다.
        _require(not semantic and kinds & {"counterexample", "scope_coverage"}, "insufficient_evidence")
        permitted = set(option["requiredFactKinds"]) | {"counterexample", "scope_coverage"}
        for more in option.get("conditionalFactKinds", {}).values():
            permitted.update(more)
        _require(kinds <= permitted, "invalid_selection")
        _require(len({f["relation"] for f in selected.values()}) == 1, "unrelated_evidence")
        return {}
    result = _semantic(option, semantic, selected, bindings)
    _check_fact_conditions(option, result, selected)
    expected = _backend_verdict(oid, result)
    if expected is not None:
        primary = option["requiredFactKinds"][0]
        candidates = [k for k, f in selected.items() if f["kind"] == primary]
        _require(len(candidates) == 1 and candidates[0] in bindings and verdict == expected, "inconsistent_verdict")
    return result
