"""F의 S5에서 고정할 수 있는 호출·처리 단위와 그 단위의 검토 결과를 잇는다."""
from collections import Counter, defaultdict
import hashlib
import json
import re

from cat_fe import FB_DOC_OPS, PRIVATE_HOST, SB_AUTH_LOCAL, STATIC_DIR, STATIC_FILE, ev_ok, norm_path, sha8


OPTIONS = {"fe.api_url": "api_calls", "fe.api_file": "api_calls",
           "fe.data_io": "data_io", "fe.events_file": "events"}
IDENT = r"[A-Za-z_$][\w$]*"
# 고정 리터럴만 다룬다. JS 이스케이프나 템플릿 치환을 잘못 정규화하지 않는다.
STRING = r"""(?:"[^"\\\n]*"|'[^'\\\n]*')"""
METHOD = r"GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS"
FETCH = re.compile(
    rf"""(?:window\.)?fetch\(\s*(?P<url>{STRING})(?:\s*,\s*\{{\s*method\s*:\s*
        (?P<q>['"])(?P<method>(?i:{METHOD}))(?P=q)\s*\}})?\s*\)\s*;?""", re.X)
CONSTANT = re.compile(rf"const\s+({IDENT})\s*=\s*(?:\[\s*({STRING})\s*\]\s*\[0\]|({STRING}))\s*;?")
# 화면에 실제 등록된 함수/인라인 처리만 본다. 구문 전체가 맞는 짧은 DOM 동작이다.
DOM_ACTION = rf"(?:document\.title\s*=\s*{STRING}|(?:window\.)?alert\(\s*{STRING}\s*\))\s*;?"
FUNCTION = re.compile(rf"function\s+({IDENT})\s*\(\s*\)\s*\{{\s*{DOM_ACTION}\s*\}}\s*;?")
LISTENER = re.compile(rf"(?P<receiver>{IDENT})\.addEventListener\(\s*(?P<event>{STRING})\s*,\s*"
                      rf"(?P<handler>{IDENT}|\(\s*\)\s*=>\s*\{{\s*{DOM_ACTION}\s*\}})\s*\)\s*;?")
ELEMENT = re.compile(rf"const\s+({IDENT})\s*=\s*document\.(?:querySelector|getElementById)\(\s*{STRING}\s*\)\s*;?")
SB_IMPORT = re.compile(r"""import\s*\{\s*createClient\s*\}\s*from\s*(['"])@supabase/supabase-js\1\s*;?""")
SB_CLIENT = re.compile(rf"const\s+({IDENT})\s*=\s*createClient\(\s*{IDENT}(?:\.{IDENT})*\s*,\s*"
                       rf"{IDENT}(?:\.{IDENT})*\s*\)\s*;?")
SB_CALL = re.compile(rf"({IDENT})\.from\(\s*({STRING})\s*\)\.(select|insert|update|delete|upsert)"
                     rf"\(\s*(?:{STRING}|{IDENT})?\s*\)\s*;?")
SB_AUTH = re.compile(rf"({IDENT})\.auth\.([A-Za-z][A-Za-z0-9]{{0,47}})\(\s*(?:{IDENT})?\s*\)\s*;?")
FB_IMPORT = re.compile(r"""import\s*\{\s*([a-zA-Z,\s]+)\s*\}\s*from\s*(?P<q>['"])firebase/firestore(?P=q)\s*;?""")
FB_CLIENT = re.compile(rf"const\s+({IDENT})\s*=\s*getFirestore\(\s*\)\s*;?")
FB_CALL = re.compile(rf"({IDENT})\(\s*(collection|collectionGroup|doc)\(\s*({IDENT})\s*,\s*"
                     rf"({STRING})\s*\)\s*(?:,\s*{IDENT})?\s*\)\s*;?")
RESERVED = {"document", "window", "fetch", "createClient", "location", "alert"}


def _digest(parts):
    return hashlib.sha256(json.dumps(parts, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def _proof(target, ff, entries, references=(), *, exhaustive):
    """소스 내용 대신 이미 읽은 범위의 본인 줄·역할과 로컬 계산 키만 남긴다."""
    windows = target["material"]["files"]

    def covered(lo, hi):
        return any(w["path"] == ff.path and w["start"] <= lo <= hi <= w["end"] for w in windows)

    groups = defaultdict(list)
    for entry in entries:
        relation = "api_flow" if target["template"] == "fe.data_io" else f"unit-{entry[2]}"
        groups[relation].append(entry)
    refs_by_relation = defaultdict(list)
    for role, lo, hi, relation in references:
        refs_by_relation[relation].append((role, lo, hi))
    anchors, units, refs = [], {}, []
    for relation, group in groups.items():
        spans = [(lo, hi) for _, _, lo, hi, _ in group]
        needed = refs_by_relation[relation]
        if not any(line in ff.own for lo, hi in spans for line in range(lo, hi + 1)):
            continue  # 다른 사람의 단위는 판정·대기에서 모두 제외한다.
        if (not all(covered(lo, hi) and all(n in ff.own for n in range(lo, hi + 1)) for lo, hi in spans)
                or not all(covered(lo, hi) for _, lo, hi in needed)):
            exhaustive = False
            continue
        for kind, role, lo, hi, record in group:
            uid = _digest([ff.path, kind, role, lo, hi])
            point = dict(kind=kind, role=role, relation=relation, path=ff.path, start=lo, end=hi, unitId=uid)
            if record.get("baasOperation"):
                point["baasOperation"] = record["baasOperation"]
            anchors.append(point)
            units[uid] = dict(record, kind=kind)
        for role, lo, hi in needed:
            refs.append(dict(kind=role, relation=relation, path=ff.path, start=lo, end=hi))
    if anchors:
        target["review"] = dict(anchors=anchors, references=refs, complete=True, individual=True)
        target["reviewUnits"] = units
        target["reviewExhaustive"] = exhaustive


def _request(project, method, url, base_hosts):
    if (not url.startswith(("/", "http://", "https://")) or "\\" in url
            or "@" in url.partition("?")[0] or any(c in url for c in "{}")):
        return None
    host, path = norm_path(url)
    if not host and "?" not in url and STATIC_FILE.search(path) and (path.count("/") <= 1 or STATIC_DIR.match(path)):
        return {"kind": "counterexample"}
    key = sha8("|".join((project, method, path)))
    return dict(form="routes", key=key, semanticDigest=_digest([method, path]),
                external=bool(host and not PRIVATE_HOST.match(host) and host not in base_hosts))


def annotate_url(target, ff, project, base_hosts):
    """주소를 못 푼 S5의 실제 fetch와 같은 파일의 단일 고정 주소 선언."""
    source = [(i, line.strip()) for i, line in enumerate(ff.text.splitlines(), 1) if line.strip()]
    if len(source) != 2 or source[1][0] != target.get("line"):
        return
    declaration, call = source
    m = CONSTANT.fullmatch(declaration[1])
    if not m or m[1] in RESERVED or not re.fullmatch(r"fetch\(\s*" + re.escape(m[1]) + r"\s*\)\s*;?", call[1]):
        return
    record = _request(project, "GET", (m[2] or m[3])[1:-1], base_hosts)
    if record:
        _proof(target, ff, [(record.get("kind", "request"), "fetch", call[0], call[0], record)],
               [("definition", declaration[0], declaration[0], f"unit-{call[0]}")], exhaustive=True)


def _script_lines(ff):
    # Astro의 서버 frontmatter·템플릿·속성 속 문자열을 브라우저 실행 코드로 취급하지 않는다.
    # 텍스트만 있는 정적 요소와 한 개의 독립 <script> 블록을 지원한다.
    if not ff.path.lower().endswith(".astro"):
        return None
    lines = [line.strip() for line in ff.text.splitlines()]
    if lines.count("<script>") != 1 or lines.count("</script>") != 1:
        return None
    first, last = lines.index("<script>"), lines.index("</script>")
    if last <= first:
        return None
    element = r"""<(button|div|span|p)(?: (?:id|class)=["'][\w -]+["'])?>[^<>{}]*</\1>"""
    if any(line and not re.fullmatch(element, line) for line in lines[:first] + lines[last + 1:]):
        return None
    return [(n, s) for n, s in enumerate(lines[first + 1:last], first + 2) if s]


def _sdk_unit(entries, references, line, project, identity, refs):
    record = dict(form="baas", key=sha8("|".join([project, *identity])),
                  semanticDigest=_digest(identity), baasOperation=identity[-1])
    entries.append(("request", "sdk_call", line, line, record))
    references.extend((role, n, n, f"unit-{line}") for role, n in refs)


def script_units(ff, project, base_hosts):
    lines = _script_lines(ff)
    if not lines:
        return None
    definitions, nodes, clients = {}, {}, {}
    api, events, api_refs, event_refs = [], [], [], []
    sdk_import = None
    firestore_import, firestore_names, databases = None, set(), {}
    used_names = set(RESERVED)
    # 이 작은 문법 밖의 분기·별칭·재대입·다른 스코프가 있으면 판정을 재사용할 수 없다.
    for line, code in lines:
        if m := FUNCTION.fullmatch(code):
            destination = definitions
        elif m := ELEMENT.fullmatch(code):
            destination = nodes
        elif m := SB_CLIENT.fullmatch(code):
            if not sdk_import:
                return None
            destination = clients
        elif m := FB_CLIENT.fullmatch(code):
            if "getFirestore" not in firestore_names:
                return None
            destination = databases
        else:
            destination = None
        if destination is not None:
            if m[1] in used_names:
                return None
            used_names.add(m[1])
            destination[m[1]] = line
        elif SB_IMPORT.fullmatch(code):
            if sdk_import:
                return None
            sdk_import = line
        elif m := FB_IMPORT.fullmatch(code):
            names = {name.strip() for name in m[1].split(",")}
            if firestore_import or names & used_names or not names <= FB_DOC_OPS | {"collection", "collectionGroup", "doc", "getFirestore"}:
                return None
            firestore_import, firestore_names = line, names
            used_names.update(names)
        elif m := FETCH.fullmatch(code):
            record = _request(project, (m["method"] or "GET").upper(), m["url"][1:-1], base_hosts)
            if record is None:
                return None
            api.append((record.get("kind", "request"), "fetch", line, line, record))
        elif (m := SB_CALL.fullmatch(code)) or (m := SB_AUTH.fullmatch(code)):
            if m[1] not in clients:
                return None
            if m.re == SB_AUTH:
                collection, operation = "auth", m[2]
                if operation in SB_AUTH_LOCAL:
                    api.append(("counterexample", "local_sdk", line, line, {}))
                    continue
            else:
                collection, operation = m[2][1:-1], m[3]
            identity = ["supabase", collection, operation]
            refs = [("sdk_import", sdk_import), ("sdk_client", clients[m[1]])]
            _sdk_unit(api, api_refs, line, project, identity, refs)
        elif m := FB_CALL.fullmatch(code):
            operation, selector, client, literal = m.groups()
            if not {operation, selector} <= firestore_names or operation not in FB_DOC_OPS or client not in databases:
                return None
            identity = ["firebase", literal[1:-1].split("/")[0], operation]
            refs = [("sdk_import", firestore_import), ("sdk_client", databases[client])]
            _sdk_unit(api, api_refs, line, project, identity, refs)
        elif m := LISTENER.fullmatch(code):
            receiver, event, handler = m["receiver"], m["event"][1:-1], m["handler"]
            if receiver not in ("document", "window") and receiver not in nodes:
                return None
            if not ev_ok(event, False):
                events.append(("counterexample", "non_interaction", line, line, {}))
                continue
            if handler in definitions:
                definition = definitions[handler]
                record = ("event", "named", definition, definition, {})
                if record not in events:
                    events.append(record)
                event_refs.append(("registration", line, line, f"unit-{definition}"))
            elif handler.startswith("("):
                events.append(("event", "inline", line, line, {}))
            else:
                return None
            if receiver in nodes:
                relation = f"unit-{definitions.get(handler, line)}"
                event_refs.append(("element", nodes[receiver], nodes[receiver], relation))
        else:
            return None
    return {"fe.api_file": (api, sorted(set(api_refs))), "fe.events_file": (events, sorted(set(event_refs)))}


def annotate_file(target, ff, units):
    if units:
        entries, references = units[target["template"]]
        _proof(target, ff, entries, references, exhaustive=True)


# S2는 큰 컴포넌트 몸통이나 컴포넌트로 보이는 대문자 함수의 흐름을 자동 연결하지 않는다.
# 본인이 쓴 한 함수에서 같은 await의 로딩 표시와 catch의 사용자 경고를 직접 확인할 수 있는 사례.
FLOW = re.compile(
    rf"\s*(?:export\s+)?async\s+function\s+(?P<fn>{IDENT})\s*\(\s*\)\s*\{{\s*"
    rf"(?P<selector>const\s+(?P<indicator>{IDENT})\s*=\s*document\.getElementById\(\s*{STRING}\s*\)\s*;)\s*"
    rf"(?P<loading>(?P=indicator)\.hidden\s*=\s*false\s*;)\s*try\s*\{{\s*"
    rf"await\s+(?P<request>fetch\(\s*{STRING}\s*\)\s*;)\s*\}}\s*"
    rf"catch(?:\s*\(\s*(?P<error>{IDENT})\s*\))?\s*\{{\s*"
    rf"(?P<error_ui>window\.alert\(\s*{STRING}\s*\)\s*;)\s*\}}\s*\}}\s*"
    rf"(?P<registration>document\.addEventListener\(\s*(?P<event>{STRING})\s*,\s*(?P=fn)\s*\)\s*;)\s*")


def annotate_flow(target, row):
    for ff, off, how in row["use_sites"]:
        if how != "direct" or ff.repo.key != row["repo"] or ff.mobile or not ff.path.endswith((".js", ".jsx", ".ts", ".tsx")):
            continue
        m = FLOW.fullmatch(ff.text)
        if (not m or m.start("request") != off or not ev_ok(m["event"][1:-1], False)
                or any(m[name] in RESERVED for name in ("fn", "indicator", "error"))):
            continue
        entries = [(kind, kind, ff.line(m.start(kind)), ff.line(m.end(kind) - 1), {"key":target["key"]})
                   for kind in ("request", "loading", "error_ui")]
        refs = [(role, ff.line(m.start(role)), ff.line(m.end(role) - 1), "api_flow") for role in ("selector", "registration")]
        _proof(target, ff, entries, refs, exhaustive=True)
        return


def _selected(target, decision, project):
    """재결속이 선택한 단위가 이 실행의 추출기에서 확인한 종류·의미·키와 일치해야 한다."""
    template = target["template"]
    if (OPTIONS.get(template) != target["var"] or decision.get("variableId") != target["var"]
            or decision.get("optionId") != template or decision.get("source") not in ("admin", "auto", "llm")):
        return None
    facts, units = decision.get("localFactIds"), decision.get("localUnits")
    known = target.get("reviewUnits") or {}
    if not isinstance(facts, list) or not isinstance(units, list) or not facts or not known:
        return None
    selected = {}
    for unit in units:
        uid, fid = unit["unitId"], unit["factId"]
        if (unit["repo"] != target["repo"] or unit["project"] != project or uid not in known or fid in selected):
            return None
        selected[fid] = uid
    if len(set(selected.values())) != len(selected) or set(selected) != set(facts) or len(selected) != len(facts):
        return None
    kinds = Counter(known[uid]["kind"] for uid in selected.values())
    semantic = decision.get("semantic")
    if decision.get("verdict") == "fail":
        return set(selected.values()) if not semantic and set(kinds) == {"counterexample"} else None
    if decision.get("verdict") != "accept" or not isinstance(semantic, dict) or len(semantic) != 1:
        return None
    form, choices = next(iter(semantic.items()))
    if not isinstance(choices, list) or not choices:
        return None
    expected = {"fe.api_url": ("routes", "baas"), "fe.api_file": ("routes", "baas"),
                "fe.data_io": ("requests",), "fe.events_file": ("events",)}
    if form not in expected[template] or len(choices) > (1 if template in ("fe.api_url", "fe.data_io") else 32):
        return None
    primary = "event" if form == "events" else "request"
    ids = [c["anchorFactId"] for c in choices]
    if len(set(ids)) != len(ids) or set(ids) != {fid for fid, uid in selected.items() if known[uid]["kind"] == primary}:
        return None
    if form == "requests":
        if kinds != {"request": 1, "loading": 1, "error_ui": 1}:
            return None
        if not target.get("key") or any(known[uid].get("key") != target["key"] for uid in selected.values()):
            return None
    elif set(kinds) != {primary}:
        return None
    if form in ("routes", "baas"):
        fields = ("method", "path") if form == "routes" else ("sdk", "collection", "operation")
        for choice in choices:
            record = known[selected[choice["anchorFactId"]]]
            if choice.keys() != {"anchorFactId", *fields} or record.get("form") != form:
                return None
            identity = [choice[k] for k in fields]
            if _digest(identity) != record["semanticDigest"] or sha8("|".join([project, *identity])) != record["key"]:
                return None
    elif any(c.keys() != {"anchorFactId"} for c in choices):
        return None
    return set(selected.values())


def _insert(record, field, repo, keys):
    by = record.setdefault(field, {})
    old = set(by.get(repo, []))
    if keys:
        by[repo] = sorted(old | keys)
    return len(keys - old)


def _apply_units(final, target, decision, selected):
    var, repo = target["var"], target["repo"]
    record = final["variables"][var]
    units = [target["reviewUnits"][uid] for uid in selected]
    if decision["verdict"] == "accept":
        if var == "api_calls":
            web = set(record["key_hashes"])
            mobile = {h for hs in record.get("mobile_keys_by_repo", {}).values() for h in hs}
            keys = {u["key"] for u in units}
            added = len(keys - web - mobile)
            record["key_hashes"] = sorted(web | keys)
            _insert(record, "keys_by_repo", repo, keys)
            _insert(record, "external_keys_by_repo", repo, {u["key"] for u in units if u.get("external")})
            record["by_repo"][repo] = len(record["keys_by_repo"][repo])
            if "mobile" in final["stats"]:
                final["stats"]["mobile"]["api_keys_app_only"] = len(mobile - web - keys)
        elif var == "data_io":
            added = _insert(record, "keys_by_repo", repo, {target["key"]})
            record["by_repo"][repo] = len(record["keys_by_repo"][repo])
        else:
            added = _insert(record, "reviewKeysByRepo", repo, selected)
            record["by_repo"][repo] = record["by_repo"].get(repo, 0) + added
        record["value"] = (record["value"] or 0) + added
        record["state"] = "value_review"
    sources = record.setdefault("reviewSources", [])
    if decision["source"] not in sources:
        sources.append(decision["source"])
        sources.sort()
    if record["value"] is not None and decision["verdict"] == "accept":
        record["state"] = "value_llm" if sources == ["llm"] else "value_review"


def apply(final, accepted):
    """입력은 finalize의 사본이다. 계산할 수 있는 선택 전체를 먼저 검증하고 반영한다."""
    pending, applications = [], []
    projects = final["stats"].get("projects", {})
    for target in final["s5_targets"]:
        tid = target["target_id"]
        decision = accepted.get(tid)
        if not decision:
            pending.append(target)
            continue
        application = dict(targetId=tid, decisionId=decision["decisionId"], revision=decision["revision"],
                           source=decision["source"], effect="needsEvidence")
        applications.append(application)
        try:
            selected = _selected(target, decision, projects.get(target["repo"], target["repo"]))
        except (KeyError, TypeError, ValueError):
            selected = None
        if not selected:
            pending.append(target)
            continue
        _apply_units(final, target, decision, selected)
        application["effect"] = "applied"
        remaining = set(target["reviewUnits"]) - selected
        if remaining or not target.get("reviewExhaustive"):
            target["s5"]["remainingUnits"] = len(remaining)
            pending.append(target)
    final["s5_targets"] = pending
    final["reviewApplications"] = applications
    waiting = Counter(t["var"] for t in pending)
    omitted = final["stats"].get("reviewOmittedByRepo")
    if omitted is not None:
        waiting.update({var:sum(by.values()) for var, by in omitted.items()})
    else:
        # 구판은 레포를 특정하지 못한 실제 초과 수만 보존한다.
        for var, field in (("api_calls", "api_unresolved_over_cap"), ("data_io", "data_io_partial_over_cap")):
            waiting[var] += final["stats"].get(field, 0)
    for var in ("api_calls", "data_io", "events"):
        record = final["variables"][var]
        record["s5"]["waiting"] = waiting[var]
        record["complete"] = waiting[var] == 0
        if not waiting[var] and record["value"] == 0 and record.get("state") is None:
            record["state"] = "zero_unused"
    return final
