"""S5가 읽은 단위를 고정 커밋과 대조하고, 판정을 현재 회원의 단위에 다시 연결한다."""
import ast
from collections import Counter
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import subprocess

from review_contract import ReviewError, catalog, context_key, validate_link

CATEGORIES = {"prog": "L", "deploy": "O", "backend_a": "B", "backend_b": "B",
              "de": "E", "db": "D", "fe": "F", "ai": "A"}
SHA = re.compile(r"[0-9a-f]{40}")
DIGEST = re.compile(r"[0-9a-f]{64}")
ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.:@-]{0,127}")
LOCAL_UNIT = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.:#@-]{0,159}")
PATH_PART = re.compile(r"[\w.()+@ -]+")
BLOCK_PATH = re.compile(
    r"\.env|(?:^|[._ -])(?:secrets?|credentials?|passwords?|passwd|tokens?|keys?|certificates?|"
    r"keystore|service[-_]?accounts?|private[-_]?keys?|api[-_]?keys?|id_(?:rsa|dsa|ed25519|ecdsa))"
    r"(?:[._ -]|$)|(?:secret|token|privatekey|apikey|credential)"
    r"|(?:gh[pousr]_|github_pat_|AKIA[0-9A-Z])|(?:sk-(?:ant|proj)-|(?<![a-z0-9])sk-)[a-z0-9_-]{12,}"
    r"|google[-_]services\.json", re.I)
BLOCK_CONTENT = re.compile(
    rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:gh[pousr]_|github_pat_|sk-(?:ant-|proj-)?)[A-Za-z0-9_-]{12,}"
    rb"|AKIA[0-9A-Z]{16}|(?:postgres(?:ql)?|mongodb(?:\+srv)?|redis|mysql)://"
    rb"|https?://[^\s/@]+:[^\s/@]+@|\bBearer\s+[A-Za-z0-9._~+/=-]{8,}"
    rb"|(?:password|passwd|secret|credential|api[-_]?key|access[-_]?key|(?:auth|access|refresh)[-_]?token)"
    rb"['\"]?\s*[:=]\s*(?:['\"][^'\"\r\n]{1,}|[A-Za-z0-9_+/-]{8,})", re.I)
SOURCE_EXT = {".py", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".vue", ".svelte", ".java",
              ".kt", ".kts", ".swift", ".dart", ".go", ".rs", ".cs", ".rb", ".php", ".sql", ".graphql",
              ".html", ".css", ".yaml", ".yml", ".json", ".toml", ".xml", ".properties", ".gradle",
              ".astro", ".pug", ".jade", ".marko", ".elm", ".sh", ".tf", ".conf", ".cfg", ".ini", ".scala", ".ex", ".exs"}
MAX_BYTES = 300_000  # S2 blame 상한
MAX_MATERIAL = 128
EVIDENCE_REVISION = "pinned-source-1"


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _digest(value):
    return hashlib.sha256(value if isinstance(value, bytes) else _canonical(value).encode()).hexdigest()


def _match(regex, value):
    return isinstance(value, str) and regex.fullmatch(value) is not None


def safe_path(path):
    from github_llm_material import protected_path
    if not isinstance(path, str) or not 1 <= len(path) <= 480 or protected_path(path):
        return False
    parts = path.split("/")
    if any(p in ("", ".", "..") or not _match(PATH_PART, p) or BLOCK_PATH.search(p)
           or p.startswith(".") and p != ".github" for p in parts):
        return False
    name = parts[-1].lower()
    return name in ("dockerfile", "makefile", "jenkinsfile", "procfile") or (
        "." in name and "." + name.rsplit(".", 1)[1] in SOURCE_EXT)


class _Missing(Exception):
    def __init__(self, reason):
        self.reason = reason


def _git(repo, *args):
    # S2의 자격 증명 없는 git 환경에서 로컬 객체만 읽는다. 옛 git의 암묵적 fetch도 금지한다.
    from s2lib import git
    try:
        rc, result = git(repo.dir, "--no-replace-objects", "-c", "protocol.allow=never",
                         "--literal-pathspecs", *args, timeout=10)
    except (OSError, subprocess.SubprocessError):
        raise _Missing("source_missing") from None
    if rc:
        raise _Missing("source_missing")
    return result


@lru_cache(maxsize=1)
def _catalog():
    return catalog()


@lru_cache(maxsize=1)
def _release_revisions():
    # 설치한 서비스 코드·정의만 읽는다. 분석 대상 폴더나 환경 변수는 검색하지 않는다.
    service = Path(__file__).resolve().parent
    library = service / "s2"
    files = sorted(library.glob("*.py")) + sorted((library / "data/linguist").glob("*.yml"))
    meter = _digest([(f.name, _digest(f.read_bytes())) for f in files])
    return meter, _digest((service / "defs/techs.json").read_bytes())


class _Sources:
    def __init__(self, repo, metadata, index, cache):
        self.repo = repo
        self.meta = metadata
        self.index = index
        self.cache = cache
        self.scope_digest = None

    def scope(self):
        if self.scope_digest is None:
            # 같은 파일에서 다른 브랜치·경로·설정이나 가상 분석 범위에 닿지 않도록
            # 인덱스의 (분석 브랜치, 선택된 경로, 객체, mode)도 결속한다. 파일 내용은 읽지 않는다.
            selected = sorted((f.get("ref", ""), f.get("path", ""), f.get("sha", ""), f.get("mode", ""))
                              for f in self.repo.versions)
            trees = []
            for ref in self.repo.refs:
                if not _match(SHA, ref.get("sha")):
                    raise _Missing("source_missing")
                tree = _git(self.repo, "rev-parse", "--verify", ref["sha"] + "^{tree}").strip()
                if not re.fullmatch(rb"[a-f0-9]{40}", tree):
                    raise _Missing("source_missing")
                trees.append((ref["ref"], tree.decode("ascii")))
            self.scope_digest = _digest([self.index.get("analysisScope"), self.index.get("scopeKey"), selected, trees])
        return self.scope_digest

    def file(self, path):
        if not safe_path(path):
            raise _Missing("sensitive_source")
        if (self.repo.snapshot_ref is None and len(self.repo.versions) != len(self.repo.files)
                and sum(f['path'] == path for f in self.repo.versions) > 1):
            raise _Missing("source_missing")
        cache_key = (self.repo.key, self.repo.snapshot_ref, path)
        if cache_key in self.cache:
            return self.cache[cache_key]
        if self.meta.get("public") is not True or type(self.meta.get("repoId")) is not int or self.meta["repoId"] <= 0:
            raise _Missing("source_missing")
        f = self.repo.file(path)
        if not f or f.get("mode") not in ("100644", "100755"):
            raise _Missing("source_missing")
        commit, blob = f.get("commit"), f.get("sha")
        if not _match(SHA, commit) or not _match(SHA, blob) or not any(
                ref.get("ref") == f.get("ref") and ref.get("sha") == commit for ref in self.repo.refs):
            raise _Missing("source_missing")
        entry = _git(self.repo, "ls-tree", "-z", "-l", commit, "--", path)
        header, sep, name = entry.partition(b"\t")
        cols = header.split()
        if not sep or name != path.encode() + b"\0" or len(cols) != 4 or cols[:3] != [
                f["mode"].encode(), b"blob", blob.encode()] or not cols[3].isdigit():
            raise _Missing("source_missing")
        size = int(cols[3])
        if size != f.get("size") or not 0 < size <= MAX_BYTES:
            raise _Missing("source_missing")
        raw = _git(self.repo, "cat-file", "blob", blob)
        if len(raw) != size:
            raise _Missing("source_missing")
        if b"\0" in raw or BLOCK_CONTENT.search(raw):
            raise _Missing("sensitive_source")
        try:
            raw.decode("utf-8")
        except UnicodeError:
            raise _Missing("source_missing") from None
        # git blame 줄은 LF로만 나눈다. CR 및 줄 끝은 다이제스트에 포함한다.
        lines = [line + b"\n" for line in raw.split(b"\n")]
        lines[-1] = lines[-1][:-1]
        if not lines[-1]:
            lines.pop()
        result = f, lines, _digest(raw)
        if len(self.cache) >= 8:
            self.cache.pop(next(iter(self.cache)))
        self.cache[cache_key] = result
        return result

    def read(self, descriptor, authored, *, window=False):
        path, start, end = (descriptor.get(k) for k in ("path", "start", "end"))
        f, lines, blob_digest = self.file(path)
        if type(start) is not int or type(end) is not int or not 1 <= start <= end:
            raise _Missing("source_missing")
        if window:
            end = min(end, len(lines))
        if start > end or end > len(lines):
            raise _Missing("context_incomplete")
        ranges = f.get("my_ranges")
        if not isinstance(ranges, list) or not all(isinstance(r, list) and len(r) == 2 and
                all(type(n) is int for n in r) and 1 <= r[0] <= r[1] <= len(lines) for r in ranges):
            if authored:
                raise _Missing("authorship_unverified")
            ranges = None
        own = None if ranges is None else [[max(a, start), min(b, end)] for a, b in ranges if a <= end and b >= start]
        if authored and (not own or own[0][0] != start or own[-1][1] != end or any(
                r[1] + 1 != s[0] for r, s in zip(own, own[1:]))):
            raise _Missing("authorship_unverified")
        kind = descriptor.get("kind", "source")
        role = descriptor.get("role", kind)
        relation = descriptor.get("relation", "one_flow")
        if not all(_match(ID, x) for x in (kind, role, relation)):
            raise _Missing("context_incomplete")
        anchor = dict(kind=kind, role=role, relation=relation, pathDigest=_digest(path),
                      sourceDigest=blob_digest, digest=_digest(b"".join(lines[start-1:end])),
                      start=start, end=end)
        ref = dict(repoId=self.meta["repoId"], public=True, commit=f["commit"], path=path, start=start, end=end)
        name = self.repo.full_name
        if isinstance(name, str) and re.fullmatch(r"[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+", name):
            ref["repoFullName"] = name
        return anchor, ref, own


def _point(kind, path, start, end=None, **fields):
    return dict(kind=kind, path=path, start=start, end=end or start, **fields)


def _proof(anchor, *references):
    return dict(anchors=[anchor], references=list(references), complete=True, individual=True)


def _legacy_request(target, window, lines):
    # S5가 정확히 찾은 HTTP 호출과 같은 파일의 리터럴 선언(단일 원소 배열의 고정 첨자 포함).
    # 다른 바인딩·런타임 주소 조립은 추출기의 구조화된 근거가 있어야 한다.
    path, ln = window["path"], target.get("line")
    if type(ln) is not int or not window["start"] <= ln <= min(window["end"], len(lines)):
        return {}
    statements = [(i, l.decode().strip()) for i, l in enumerate(lines, 1) if l.strip()]
    if len(statements) != 2 or statements[1][0] != ln or window["start"] > statements[0][0]:
        return {}
    decl = re.fullmatch(r"const\s+([A-Za-z_$][\w$]*)\s*=\s*(.+?)\s*;?", statements[0][1])
    if not decl or not re.fullmatch(r"fetch\(\s*" + re.escape(decl[1]) + r"\s*\);?", statements[1][1]):
        return {}
    literal = r"""(['"])(/[a-zA-Z0-9_{}./-]*)\1"""
    if re.fullmatch(literal, decl[2]) or re.fullmatch(r"\[\s*" + literal + r"\s*\]\s*\[0\]", decl[2]):
        return _proof(_point("request", path, ln), _point("definition", path, statements[0][0]))
    return {}


def _ai_method(function):
    if isinstance(function, ast.Attribute) and function.attr == "create":
        return function.value
    if (isinstance(function, ast.Call) and isinstance(function.func, ast.Name) and function.func.id == "getattr"
            and len(function.args) == 2 and not function.keywords and isinstance(function.args[1], ast.Constant)
            and function.args[1].value == "create"):
        return function.args[0]
    return None


def _legacy_ai(window, body):
    # import → 바인딩한 클라이언트 → 실제 호출. 외부 별칭·동적 getattr·단순 import는 적용하지 않는다.
    if len(body) != 3:
        return {}
    imp, assign, stmt = body
    if not (isinstance(imp, ast.ImportFrom) and imp.module == "openai" and not imp.level and len(imp.names) == 1
            and imp.names[0].name == "OpenAI"):
        return {}
    if not (isinstance(assign, ast.Assign) and len(assign.targets) == 1 and isinstance(assign.targets[0], ast.Name)
            and isinstance(assign.value, ast.Call) and isinstance(assign.value.func, ast.Name)
            and assign.value.func.id == (imp.names[0].asname or "OpenAI")
            and not assign.value.args and not assign.value.keywords):
        return {}
    if (not isinstance(stmt, ast.Expr) or not isinstance(stmt.value, ast.Call)
            or not window["start"] <= imp.lineno <= stmt.end_lineno <= window["end"]):
        return {}
    receiver = _ai_method(stmt.value.func)
    if not (isinstance(receiver, ast.Attribute) and receiver.attr in ("responses", "embeddings")
            and isinstance(receiver.value, ast.Name) and receiver.value.id == assign.targets[0].id):
        return {}
    path = window["path"]
    return _proof(_point("ai_call", path, stmt.lineno, stmt.end_lineno),
                  _point("sdk_import", path, imp.lineno, imp.end_lineno),
                  _point("client", path, assign.lineno, assign.end_lineno))


def _route(fn):
    if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) or len(fn.decorator_list) != 1:
        return None
    decorator = fn.decorator_list[0]
    if not (isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute)
            and decorator.func.attr in ("get", "post", "put", "delete", "patch") and len(decorator.args) == 1
            and isinstance(decorator.args[0], ast.Constant) and isinstance(decorator.args[0].value, str)):
        return None
    return decorator.func.attr.upper() + " " + decorator.args[0].value


def _legacy_response(target, window, body, data):
    units = data.get("variables", {}).get(target["var"], {}).get("_units", [])
    matching = [u for u in units if u.get("repo") == target.get("repo") and u.get("target") == target.get("target_id")
                and u.get("unit") == target.get("unit") and u.get("rule") == "unclear"]
    rule = target.get("rule_result")
    api = rule.get("api") if isinstance(rule, dict) else None
    if len(matching) != 1 or not isinstance(api, str):
        return {}
    funcs = [f for f in body if _route(f) == api and window["start"] <= f.decorator_list[0].lineno
             and f.end_lineno <= window["end"]]
    if len(funcs) != 1:
        return {}
    fn = funcs[0]
    if (len(fn.body) != 2 or not isinstance(fn.body[0], ast.Assign) or not isinstance(fn.body[0].value, ast.Call)
            or not isinstance(fn.body[1], ast.Return)):
        return {}
    path = window["path"]
    return _proof(_point("response", path, fn.body[1].lineno, fn.body[1].end_lineno, unitId=target["unit"]),
                  _point("handler", path, fn.decorator_list[0].lineno, fn.lineno),
                  _point("data_access", path, fn.body[0].lineno, fn.body[0].end_lineno))


def _structured_evidence(sources, target, data):
    """기존 추출기가 읽은 역할·관계 또는 고정할 수 있는 구판 S5 단위만 사용한다."""
    if target.get("material", {}).get("commits"):
        return {}  # 커밋·PR 본문과 관계가 고정되지 않은 자료
    if "review" in target:
        return target["review"]
    tmpl = target["template"]
    if tmpl not in ("fe.api_url", "ai.integration", "API4.response_shape"):
        return {}
    files = target.get("material", {}).get("files", [])
    if len(files) != 1 or not isinstance(files[0], dict):
        return {}
    window = files[0]
    path, lo, hi = (window.get(k) for k in ("path", "start", "end"))
    if type(lo) is not int or type(hi) is not int or not 1 <= lo <= hi:
        return {}
    _, lines, _ = sources.file(path)
    if tmpl == "fe.api_url" and path.endswith((".js", ".jsx", ".ts", ".tsx")):
        return _legacy_request(target, window, lines)
    if not path.endswith(".py"):
        return {}
    try:
        body = ast.parse(b"".join(lines).decode()).body
    except (SyntaxError, RecursionError, ValueError):
        return {}
    if tmpl == "ai.integration":
        return _legacy_ai(window, body)
    if tmpl == "API4.response_shape":
        return _legacy_response(target, window, body, data)
    return {}


def _safe_local(value):
    return _match(LOCAL_UNIT, value) and not BLOCK_PATH.search(value)


def _in_material(descriptor, files):
    return (type(descriptor.get("start")) is int and type(descriptor.get("end")) is int
            and any(isinstance(f, dict) and f.get("path") == descriptor.get("path")
                    and type(f.get("start")) is int and type(f.get("end")) is int
                    and f["start"] <= descriptor["start"] <= descriptor["end"] <= f["end"] for f in files))


def _item(sources, module, target, data, index):
    category = CATEGORIES[module]
    variable, template = target.get("var"), target.get("template")
    if module == "ai" and isinstance(variable, str) and not variable.startswith("ai."):
        variable = "ai." + variable
    cat = _catalog()
    option = next((o for c in cat["categories"] if c["code"] == category
                   for v in c["variables"] if v["id"] == variable for o in v["options"] if o["id"] == template), None)
    tid = target.get("target_id")
    item_id = _digest([index.get("jobId"), module, tid, index.get("scopeKey")])
    meter, definitions = _release_revisions()
    context = dict(template=template if option else "unknown", meterRevision=_digest([meter, index.get("meterRevision")]),
                   definitionRevision=_digest([definitions, cat["catalogRevision"], index.get("definitionRevision")]),
                   evidenceRevision=EVIDENCE_REVISION, complete=False, analysisScope=index.get("analysisScope"),
                   authorship="unknown", anchors=[], references=[], scopeDigest="")
    item = dict(itemId=item_id, itemRevision=1, category=category, observedVariable=variable if option else None,
                optionId=template if option else None, reason="s5_pending", facts=[], sourceRefs=[],
                context=context, scope="unavailable", localUnits=[], memberId=index.get("memberId"),
                accountKey=index.get("accountKey"), jobId=index.get("jobId"), targetId=tid)
    if not option or not sources:
        item["reason"] = "unsupported_template" if not option else "source_missing"
        return item
    ownership = []
    source_refs = {}
    local_project = (data.get("stats", {}).get("projects") or {}).get(sources.repo.key, sources.repo.key)

    def record(d, group, *, window=False):
        anchor, ref, own = sources.read(d, group == "anchors", window=window)
        src_id = _digest([item_id, ref])
        if src_id not in source_refs:
            source_refs[src_id] = dict(ref, id=src_id)
        fact_id = _digest([item_id, group, anchor])
        if any(f["id"] == fact_id for f in item["facts"]):
            raise _Missing("context_incomplete")
        item["facts"].append(dict(id=fact_id, kind=anchor["kind"], role=anchor["role"], relation=anchor["relation"],
                                  sourceRefIds=[src_id]))
        context[group].append(anchor)
        ownership.append([anchor, own])
        if group == "anchors":
            unit = d.get("unitId", _digest([ref["repoId"], ref["path"], anchor]))
            if not _safe_local(unit):
                raise _Missing("context_incomplete")
            local = dict(factId=fact_id, unitId=unit, repo=sources.repo.key, project=local_project)
            if "baasOperation" in d:
                op = d["baasOperation"]
                if (template not in ("fe.api_url", "fe.api_file") or anchor["kind"] != "request"
                        or not isinstance(op, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9]{0,47}", op)):
                    raise _Missing("context_incomplete")
                local["baasOperation"] = op
            item["localUnits"].append(local)

    try:
        proof = _structured_evidence(sources, target, data)
        if not isinstance(proof, dict):
            raise _Missing("context_incomplete")
        anchors, references = proof.get("anchors", []), proof.get("references", [])
        if not isinstance(anchors, list) or not isinstance(references, list) or len(anchors) + len(references) > MAX_MATERIAL:
            raise _Missing("candidate_omitted")
        if not anchors:
            # S5의 넓은 참고 범위는 사람에게 보여줄 수 있지만 측정 단위로 연결할 수는 없다.
            for window in target.get("material", {}).get("files", [])[:MAX_MATERIAL]:
                if isinstance(window, dict):
                    record(dict(window, kind="source", role="material"), "references", window=True)
            raise _Missing("context_incomplete")
        kinds = set(option["requiredFactKinds"]) | {"counterexample", "scope_coverage"}
        for additional in option.get("conditionalFactKinds", {}).values():
            kinds.update(additional)
        windows = target.get("material", {}).get("files", [])
        if not all(isinstance(d, dict) and d.get("kind") in kinds and _in_material(d, windows) for d in anchors):
            raise _Missing("context_incomplete")
        for group, descriptors in (("anchors", anchors), ("references", references)):
            for d in descriptors:
                if not isinstance(d, dict):
                    raise _Missing("context_incomplete")
                record(d, group)
        if proof.get("truncated") or proof.get("dynamic") or target.get("truncated"):
            raise _Missing("candidate_omitted" if proof.get("truncated") or target.get("truncated") else "context_incomplete")
        context["authorship"] = "verified_lines"
        scope = index.get("analysisScope")
        if (scope not in ("full", "subset") or (scope == "subset" and not index.get("scopeKey"))
                or not _match(DIGEST, index.get("accountKey"))):
            raise _Missing("context_incomplete")
        item["authorshipDigest"] = _digest(sorted(ownership, key=_canonical))
        context["scopeDigest"] = _digest([sources.scope(), item["authorshipDigest"]])
        for which in ("anchors", "references"):
            context[which].sort(key=_canonical)
        partial = sources.repo.meta.get("partial")
        complete = (proof.get("complete") is True and not partial and all(own is not None for _, own in ownership))
        context["complete"] = complete
        if complete and context_key(context):
            item["scope"] = "common"
        elif proof.get("individual") is True:
            item["scope"] = "individual"
        else:
            raise _Missing("context_incomplete")
    except _Missing as missing:
        item["reason"] = missing.reason
        context["complete"] = False
        item["localUnits"] = []
    item["sourceRefs"] = list(source_refs.values())
    return item


def observe(person, module_key, data, source_index):
    """원래 추출기의 S5 대상만 읽는다. source_index는 현재 실행의 신뢰된 collector metadata다."""
    if module_key not in CATEGORIES:
        return []
    repo_inputs = source_index.get("repos") or {}
    cache = {}
    targets = [t for t in data.get("s5_targets", []) if isinstance(t, dict)
               and t.get("trace") != "no_trace" and isinstance(t.get("target_id"), str)]
    needed = {(t.get("repo"), t.get("snapshotRef")) for t in targets}
    readers = {}
    for repo in person.repos:
        metadata = repo_inputs.get(repo.key)
        if not isinstance(metadata, dict):
            continue
        if (repo.key, None) in needed:
            readers[repo.key, None] = _Sources(repo, metadata, source_index, cache)
        if any((repo.key, r['ref']) in needed for r in repo.refs):
            for view in repo.snapshots():
                if (repo.key, view.snapshot_ref) in needed:
                    readers[repo.key, view.snapshot_ref] = _Sources(view, metadata, source_index, cache)
    counts = Counter(t["target_id"] for t in targets)
    return [_item(readers.get((t.get("repo"), t.get("snapshotRef"))), module_key, t, data, source_index)
            for t in targets if counts[t["target_id"]] == 1]


def _anchor_map(item):
    refs = {s["id"]: s for s in item["sourceRefs"]}
    anchors = item["context"]["anchors"] + item["context"]["references"]

    def covers(src, anchor):
        return (_digest(src["path"]) == anchor["pathDigest"]
                and src["start"] <= anchor["start"] <= anchor["end"] <= src["end"])

    # 모든 문맥 재료가 실제 해당 커밋의 출처에 결속돼야 한다. 일부 참고 자료는 선택 fact가 없다.
    if not all(any(covers(src, a) for src in refs.values()) for a in anchors):
        return {}
    mapping, used = {}, set()
    for f in item["facts"]:
        ids = f["sourceRefIds"]
        if not ids or not all(i in refs for i in ids):
            return {}
        hit = [a for a in anchors if all(a[k] == f[k] for k in ("kind", "role", "relation"))
               and any(covers(refs[i], a) for i in ids)]
        if len(hit) != 1 or _canonical(hit[0]) in used or f["id"] in mapping:
            return {}
        mapping[f["id"]] = hit[0]
        used.add(_canonical(hit[0]))
    return mapping


def _pinned(item):
    return sorted([{k: ref[k] for k in ("repoId", "commit", "path", "start", "end")}
                   for ref in item["sourceRefs"]], key=_canonical)


def _replace_anchors(semantic, ids, common=False):
    result = {}
    for field, value in semantic.items():
        if isinstance(value, list):
            rows = []
            for v in value:
                if isinstance(v, dict):
                    v = dict(v)
                    anchor = v.pop("anchorFactId")
                    v["anchor" if common else "anchorFactId"] = ids[anchor]
                rows.append(v)
            value = rows
        result[field] = value
    return result


def make_matcher(item, selected_fact_ids, semantic=None):
    """원장에 저장할 비교 문맥. 개인값·작업 ID는 공통 비교 재료에서 제외한다."""
    if item["scope"] not in ("individual", "common") or not selected_fact_ids:
        return None
    anchors = _anchor_map(item)
    if not anchors or any(f not in anchors for f in selected_fact_ids):
        return None
    matcher = dict(contextKey=context_key(item["context"]), context=item["context"],
                   selectedAnchors=[anchors[f] for f in selected_fact_ids])
    if semantic is not None:
        matcher["semantic"] = _replace_anchors(semantic, anchors, common=True)
    if item["scope"] == "individual":
        matcher.update(pinnedSources=_pinned(item), accountKey=item["accountKey"])
    return matcher


def _same_context(left, right):
    # 외부에서 JSON 배열의 순서가 바뀌어도 정규 비교 재료 전부가 같아야 한다.
    def canonical(c):
        return dict(c, anchors=sorted(c["anchors"], key=_canonical),
                    references=sorted(c["references"], key=_canonical))
    return canonical(left) == canonical(right)


def same_common_scope(item, decision):
    """정상 재결속과 저장 충돌 검사가 같은 전체 공통 문맥을 사용한다."""
    matcher = decision.get("matcher")
    if (item.get("scope") != "common" or decision.get("scope") != "common" or not isinstance(matcher, dict)
            or decision.get("optionId") != item["optionId"] or decision.get("variableId") != item["observedVariable"]):
        return False
    key = context_key(item["context"])
    return bool(key and key == matcher.get("contextKey") and _same_context(matcher["context"], item["context"]))


def _bind_one(item, dec):
    matcher = dec.get("matcher")
    if (dec.get("active") is not True or dec.get("verdict") not in ("accept", "fail", "exempt")
            or not isinstance(matcher, dict) or dec.get("scope") not in ("common", "individual")
            or item.get("scope") not in ("common", "individual")
            or dec.get("optionId") != item["optionId"] or dec.get("variableId") != item["observedVariable"]):
        return None
    if dec["scope"] == "common":
        if not same_common_scope(item, dec):
            return None
    elif (dec["memberId"] != item["memberId"] or matcher["accountKey"] != item["accountKey"]
          or matcher["pinnedSources"] != _pinned(item) or not _same_context(matcher["context"], item["context"])):
        return None
    return _apply_anchors(item, dec, matcher)


def _apply_anchors(item, dec, matcher):
    anchor_map = _anchor_map(item)
    current = {_canonical(a): f for f, a in anchor_map.items()}
    selected = [current[_canonical(a)] for a in matcher["selectedAnchors"]]
    previous = dec["selectedFactIds"]
    if len(selected) != len(previous) or len(set(previous)) != len(previous):
        return None
    ids = dict(zip(previous, selected))
    semantic = _replace_anchors(dec["semantic"], ids)
    if "semantic" in matcher and matcher["semantic"] != _replace_anchors(semantic, anchor_map, common=True):
        return None
    cat = _catalog()
    command = dict(action="link", requestId=dec["requestId"], memberId=item["memberId"], jobId=item["jobId"],
                   itemId=item["itemId"], expectedItemRevision=item["itemRevision"], expectedRuleRevision=dec["revision"],
                   catalogRevision=cat["catalogRevision"], variableId=dec["variableId"], optionId=dec["optionId"],
                   verdict=dec["verdict"], selectedFactIds=selected, semantic=semantic)
    return dict(decisionId=dec["decisionId"], revision=dec["revision"],
                source="admin" if dec["memberId"] == item["memberId"] else "auto",
                variableId=dec["variableId"], optionId=dec["optionId"], verdict=dec["verdict"],
                semantic=validate_link(item, command, cat), localFactIds=selected,
                localUnits=[u for u in item["localUnits"] if u["factId"] in selected])


def bind(observations, active_decisions):
    """현재 분석 안에서만 targetId를 키로 쓴다. 충돌·중복·불완전한 선택은 집계기에 보내지 않는다."""
    accepted = {}
    if not active_decisions:
        return accepted
    counts = Counter(i.get("targetId") for i in observations)
    flows = [_unit_key(i) for i in observations]
    occurrences = Counter(flows)
    for item, flow in zip(observations, flows):
        if counts[item.get("targetId")] != 1 or (flow and occurrences[flow] != 1):
            continue
        choices = []
        for decision in active_decisions:
            try:
                choice = _bind_one(item, decision)
            except (ReviewError, ValueError, TypeError, KeyError):
                continue
            if choice:
                choices.append(choice)
        if len(choices) == 1:
            accepted[item["targetId"]] = choices[0]
    return accepted


def _unit_key(item):
    """같은 실행의 기술별 부분집합을 전체 관측과 잇는다. 범위의 차이는 별도로 유지한다."""
    if (item.get("scope") not in ("individual", "common") or not _anchor_map(item)
            or not _match(DIGEST, item.get("authorshipDigest"))):
        return None
    context = item["context"]
    material = {k: v for k, v in context.items() if k not in ("analysisScope", "scopeDigest")}
    return _canonical([item["memberId"], item["jobId"], item["accountKey"], item["category"],
                       item["observedVariable"], item["optionId"], item["authorshipDigest"], _pinned(item), material])


def bind_subset(subset_items, full_items, active_decisions):
    """전체 관측의 판정을 검사한 뒤, 같은 실행의 부분집합에 남은 동일 단위만 그곳의 로컬 ID로 묶는다."""
    accepted = bind(subset_items, active_decisions)
    full_by_key = {}
    for item in full_items:
        if item["context"].get("analysisScope") == "full":
            full_by_key.setdefault(_unit_key(item), []).append(item)
    subset_keys = [_unit_key(i) for i in subset_items]
    keys, targets = Counter(subset_keys), Counter(i.get("targetId") for i in subset_items)
    for item, key in zip(subset_items, subset_keys):
        target = item["targetId"]
        full = full_by_key.get(key, [])
        if (target in accepted or item["context"].get("analysisScope") != "subset" or key is None
                or keys[key] != 1 or targets[target] != 1 or len(full) != 1):
            continue
        original = full[0]
        choices = []
        for dec in active_decisions:
            try:
                if _bind_one(original, dec):
                    choice = _apply_anchors(item, dec, dec["matcher"])
                    if choice:
                        choices.append(choice)
            except (ReviewError, ValueError, TypeError, KeyError):
                continue
        if len(choices) == 1:
            accepted[target] = dict(choices[0], fullItemId=original["itemId"])
    return accepted
