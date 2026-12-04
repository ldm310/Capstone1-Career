"""공개 색인과 고정 Git 객체를 다시 대조해 별칭·본인 줄만 요청 자료로 만든다."""
import ast
import hashlib
import json
from pathlib import Path
import re

# observe와 전송기가 같은 보호 경계를 쓸 수 있도록 이 판정은 서비스 모듈을 불러오지 않는다.
PRIVATE_PATH = re.compile(
    r"\.env|certificate|keystore|keyfile|google.?service.?info|firebase[-_]?adminsdk|"
    r"service[-_]?account|kube[-_]?config|application[-_]?default[-_]?credentials|"
    r"(?:^|/)(?:auth|authentication|oauth|sa)[.](?:json|ya?ml|toml|ini|cfg)$|"
    r"\.(?:cert|pub|crt|der|p12|pfx|jks|pem|key)(?:$|[./])", re.I)
CREDENTIAL = re.compile(
    r"-----BEGIN [A-Z ]*(?:KEY|CERTIFICATE)-----|\b(?:xox[baprs]-|AIza[\w-]{10}|ASIA[A-Z0-9]{12}|"
    r"eyJ[\w-]+\.eyJ|sk_live_|rk_live_|whsec_|glpat-|SG\.[\w-]+\.)|"
    r"<(?:password|passwd|secret|token|api[_-]?key|credential|private[_-]?key)\b|"
    r"\b(?:[\w-]*(?:password|passwd|secret|credential|token|api[-_]?key|private[-_]?key|access[-_]?key)"
    r"[\w-]*|authorization|pwd)[\x22\x27]?\s*[:=]\s*[^\s,)}]|"
    r"(?:--(?:password|passwd|secret|token|api[-_]?key|auth-token)|curl\s+-u)\s+\S", re.I)
KUBE_SECRET = re.compile(r"""(?ix)\b(?:kind["']?\s*:\s*(?:!!str\s+)?["']?Secret(?:List)?\b|stringData["']?\s*:)""")
COOKIE_LITERAL = re.compile(
    r"""\b(?:set-cookie|cookie|session(?:[-_]?id)?|jsessionid|phpsessid|connect\.sid)["']?"""
    r"""\s*(?:\]\s*)?[:=,]\s*(?:["'\x60]|[\w.-]+=)|["'\x60](?:sessionid|jsessionid|phpsessid|connect\.sid)=[^\s;'"\x60]+""", re.I)
IDENTITY_NAME = (r"(?:authors?|co[_-]?authors?|maintainers?|contributors?|repository|"
                 r"repo(?:sitory)?[_-]?url|owner|login)")
IDENTITY_FIELD = re.compile(r"\b" + IDENTITY_NAME + r"""(?:\\)*["']?\s*:\s*""", re.I)
IDENTITY_WORD = re.compile(r"\b_*" + IDENTITY_NAME + r"_*\b", re.I)
TOML_IDENTITY = re.compile(r"\b" + IDENTITY_NAME + r"""["']?\s*=\s*""", re.I)
TOML_STRING = r"""(?:"[^"\\]*"|'[^'\\]*')"""
TOML_SINGLE_LINE = re.compile(rf"(?:{TOML_STRING}|\[\s*(?:{TOML_STRING}\s*,\s*)*(?:{TOML_STRING}\s*)?\])\s*(?:#.*)?")
LOCATOR = re.compile(
    r"(?:[a-z][a-z0-9+.\-]{1,18}://|git@|(?:github|gitlab|bitbucket)\.(?:com|org)[:/]|"
    r"/(?:Users|home)/)[^\s\x22\x27<>()\x60]+|"
    r"\b[\w.%+~-]+@[\w.-]+\.[a-z]{2,}|(?<![\w.])@[a-z0-9][\w-]*(?:/[\w.-]+)?|"
    r"\b(?:\d{1,3}\.){3}\d{1,3}\b|(?<![\w])[A-Za-z0-9_/+=-]{32,}(?![\w])|"
    r"(?<![\w])[0-9a-f]{7,40}(?![\w])", re.I)
SIGNATURE = re.compile(r"^\s*(?:(?://+|/\*+|\*+|#+|--+|<!--)\s*)?"
                       r"(?:(?:co-authored-by|signed-off-by|author|reviewed-by|committed-by)\s*:|"
                       r"(?:copyright\b|©))", re.I)
REPOSITORY = re.compile(r"(\buses:\s*|\bgh\s+repo\s+\w+\s+|\brepository:\s*)"
                        r"[\x22\x27]?[a-z0-9._-]+/[a-z0-9._/-]+(?:@[a-z0-9./_-]+)?", re.I)


def protected_path(path):
    return not isinstance(path, str) or bool(PRIVATE_PATH.search(path))


def _error(code):
    from github_llm_client import GithubLLMError
    raise GithubLLMError(code)


def _one(rows):
    if len(rows) != 1:
        _error("source_missing")
    return rows[0]


def _identity_lines(path, source):
    """대입 우변의 본인정보를 물리적 줄 범위로 가려, 문맥 창이 중간에서 시작해도 보호한다."""
    hidden = set()
    if not IDENTITY_WORD.search(source):
        return hidden
    if path.lower().endswith(".py"):
        if re.search(r"\r(?!\n)", source):  # Python과 git blame의 줄 번호가 달라진다.
            _error("sensitive_source")
        try:
            tree = ast.parse(source)
        except (SyntaxError, ValueError, RecursionError):
            _error("sensitive_source")
        for node in ast.walk(tree):
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                names = [t.id for t in targets if isinstance(t, ast.Name)]
                names.extend(t.attr for t in targets if isinstance(t, ast.Attribute))
            elif isinstance(node, ast.keyword):
                names = [node.arg or ""]
            else:
                continue
            if (any(IDENTITY_WORD.fullmatch(name) for name in names)
                    and node.value and any(isinstance(v, ast.Constant) and isinstance(v.value, (str, bytes))
                                           for v in ast.walk(node.value))):
                hidden.update(range(node.lineno, node.end_lineno + 1))
    elif path.lower().endswith(".toml"):
        for n, line in enumerate(source.split("\n"), 1):
            # [[project.authors]] 아래의 name 등도 같은 메타데이터에 속한다.
            if line.lstrip().startswith("[") and IDENTITY_WORD.search(line.partition("]")[0]):
                _error("sensitive_source")
            match = TOML_IDENTITY.search(line)
            if match:
                # TOML의 여러 줄 문자열·표·배열은 경계를 추측하지 않고 파일 전체를 보류한다.
                if not TOML_SINGLE_LINE.fullmatch(line[match.end():]):
                    _error("sensitive_source")
                hidden.add(n)
    return hidden


def _scrubber(person, aliases):
    names = {person.login}
    for repo in person.repos:
        names.update([repo.key, *repo.full_name.split("/")])
    tokens = {n:"[identity]" for n in names if n}
    for path, alias in aliases.items():
        tokens[path] = alias
        tokens[Path(path).name] = alias
    # 긴 이름이 짧은 이름이나 구성 요소보다 먼저 치환돼야 한다.
    by_name = {s.casefold(): replacement for s, replacement in tokens.items()}
    pattern = re.compile("|".join(re.escape(n) if len(n) > 2 else r"(?<![\w-])"+re.escape(n)+r"(?![\w-])"
                                  for n in sorted(tokens, key=lambda n: (-len(n), n))), re.I)

    def scrub(line):
        if SIGNATURE.match(line) or IDENTITY_FIELD.search(line):
            return "[identity]"
        line = REPOSITORY.sub(r"\1[repository]", line)
        line = LOCATOR.sub("[redacted]", line)
        return pattern.sub(lambda m: by_name.get(m[0].casefold(), "[redacted]"), line)
    return scrub


def _external_paths(reader, target, item):
    """실제 FE 추출기가 읽은 본인 선언·호출에서 같은 프로젝트 요청 키를 복원한다."""
    if target["template"] not in ("fe.api_url", "fe.api_file"):
        return {}
    from cat_fe import norm_path
    from review_contract import _route
    from review_frontend import CONSTANT, FETCH, _request

    facts = {f["id"]: f for f in item["facts"]}
    references = {r["id"]: r for r in item["sourceRefs"]}
    bound = {}
    for unit in item["localUnits"]:
        fid = unit["factId"]
        actual = (target.get("reviewUnits") or {}).get(unit["unitId"], {})
        if facts[fid]["kind"] != "request" or actual.get("form") != "routes":
            continue
        # URL 상수의 선언은 요청 자체와 같은 relation의 별도 사실일 수 있다.
        candidates = set()
        for f in facts.values():
            if f["relation"] != facts[fid]["relation"] or f["kind"] not in ("request","definition"):
                continue
            for ref_id in f["sourceRefIds"]:
                ref = references[ref_id]
                _, lines, _ = reader.file(ref["path"])
                for line in lines[ref["start"]-1:ref["end"]]:
                    code = line.decode().strip()
                    if match := FETCH.fullmatch(code):
                        method, url = (match["method"] or "GET").upper(), match["url"][1:-1]
                    elif match := CONSTANT.fullmatch(code):
                        method, url = "GET", (match[2] or match[3])[1:-1]
                    else:
                        continue
                    if not url.startswith(("https://", "http://")):
                        continue
                    candidate = _request(unit["project"], method, url, set())
                    _, route = norm_path(url)
                    if (candidate and candidate.get("key") == actual.get("key") and _route(route)
                            and candidate.get("semanticDigest") == actual.get("semanticDigest")):
                        candidates.add(route)
        if len(candidates) == 1:
            bound[fid] = candidates.pop()
    return bound


def material(home, person, module, data, item, target, extension):
    import review_evidence as ev
    if type(extension) is not int or extension not in (0, 35, 100):
        _error("invalid_window")
    if module not in ev.CATEGORIES or item.get("category") != ev.CATEGORIES[module]:
        _error("unsupported_template")
    if target.get("trace") == "no_trace":
        _error("no_trace")
    if person.pid != "P01" or _one([t for t in data["s5_targets"] if t.get("target_id") == target["target_id"]
                                     and t.get("trace") != "no_trace"]) != target:
        _error("source_missing")
    proof = target.get("review") or {}
    windows = target["material"].get("files") or []
    points = [*windows, *proof.get("anchors", ()), *proof.get("references", ())]
    if not points or len(points) > 2 * ev.MAX_MATERIAL or target["material"].get("commits"):
        _error("unsupported_source")
    # 모든 경로를 확인한 뒤에만 최초 Git 읽기를 시작한다.
    for d in points:
        path = d.get("path")
        if protected_path(path) or not ev.safe_path(path):
            _error("sensitive_source")
        if type(d.get("start")) is not int or type(d.get("end")) is not int or not 1 <= d["start"] <= d["end"]:
            _error("invalid_window")
    if item.get("scope") not in ("common", "individual"):
        reason = item.get("reason")
        _error(reason if reason in ("sensitive_source","source_missing","authorship_unverified","context_incomplete",
                                    "candidate_omitted","unsupported_template") else "unavailable")
    home = Path(home)
    snapshot = json.loads((home / "review-snapshot.json").read_text(encoding="utf-8"))
    index = {k:snapshot[k] for k in ("memberId","accountKey","jobId")}
    if any(item.get(k) != v for k, v in index.items()):
        _error("stale_observation")
    row = _one([p for p in json.loads((home / "people.json").read_text(encoding="utf-8")) if p["pid"] == "P01"])
    if row["login"].casefold() != person.login.casefold() or (
            index["accountKey"] != hashlib.sha256(person.login.lower().encode()).hexdigest()):
        _error("stale_observation")
    repo = _one([r for r in person.repos if r.key == target["repo"]])
    meta = _one([r for r in row["repos"] if r["key"] == repo.key])
    if (meta.get("full_name") != repo.full_name or meta.get("public") is False or meta.get("private") is True
            or type(meta.get("repoId")) is not int or meta["repoId"] <= 0):
        _error("source_missing")
    if target.get("snapshotRef") is not None:
        ref = target["snapshotRef"]
        repo = _one([r for r in repo.snapshots() if r.snapshot_ref == ref])
    index.update(analysisScope="full")
    reader = ev._Sources(repo, dict(public=True, repoId=meta["repoId"]), index, {})
    current = ev._item(reader, module, target, data, index)
    if current["scope"] == "unavailable":
        _error(current["reason"])
    if any(item.get(k) != value for k,value in current.items()):
        _error("stale_observation")
    refs = current["sourceRefs"]
    aliases = {p:"F"+str(i) for i,p in enumerate(dict.fromkeys(d["path"] for d in [*windows, *refs]),1)}
    scrub = _scrubber(person, aliases)
    gathered, commits = {}, set()
    for path, alias in aliases.items():
        record, lines, _ = reader.file(path)
        commits.add(record["commit"])
        source = b"".join(lines).decode()
        if CREDENTIAL.search(source) or COOKIE_LITERAL.search(source) or KUBE_SECRET.search(source):
            _error("sensitive_source")
        identity_lines = _identity_lines(path, source)
        # 여러 줄에 걸친 작성자·레포 객체/배열/블록은 줄 단위로 안전하게 가릴 수 없다.
        for line in source.splitlines():
            for match in IDENTITY_FIELD.finditer(line):
                tail = line[match.end():].lstrip()
                if not tail or tail[0] in "{[|>":
                    _error("sensitive_source")
        # 색인 범위가 없는 파일은 참고 자료로도 유료 요청에 포함하지 않는다.
        ranges = record.get("my_ranges")
        if not isinstance(ranges, list) or not all(isinstance(r,list) and len(r) == 2 and
                all(type(n) is int for n in r) and 1 <= r[0] <= r[1] <= len(lines) for r in ranges):
            _error("authorship_unverified")
        owned = {n for start,end in ranges for n in range(start,end+1)}
        needed = set()
        for window in windows:
            if window["path"] == path:
                if window["start"] > len(lines):
                    _error("invalid_window")
                needed.update(range(max(1,window["start"]-extension),min(len(lines),window["end"]+extension)+1))
        for ref in refs:
            if ref["path"] == path:
                facts = set(range(ref["start"],ref["end"]+1))
                if not facts <= owned or not any(lines[n-1].strip() for n in facts):
                    _error("authorship_unverified")
                needed.update(facts)
        gathered[alias] = [[n,"[identity]" if n in identity_lines else scrub(lines[n-1].decode().rstrip("\r\n"))] for n in sorted(needed & owned)
                           if lines[n-1].strip()]
    if len(commits) != 1:
        _error("mixed_snapshot")
    by_ref = {r["id"]:r for r in refs}
    return current, {k:v for k,v in gathered.items() if v}, {
        f["id"]:[[aliases[r["path"]], r["start"], r["end"]] for ref_id in f["sourceRefIds"]
                 for r in [by_ref[ref_id]]] for f in current["facts"]}, _external_paths(reader, target, current)
