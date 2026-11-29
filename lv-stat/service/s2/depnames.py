"""lv-stat 2판 B7(고침 1): 의존성 파일과 소스 import에서 이름을 읽는 순수 부품(2026-11-29).

- 표준 re·json·fnmatch만 쓰고 s2lib를 부르지 않는다. 그래서 같은 프로세스에서 시험한다.
- 정의 파일 detect 꼴(C1, R3)을 그대로 읽는다. PREFIXES의 앞 다섯(npm pypi maven pub go)은 의존성 파일의 생태계이고,
  뒤 셋(java py js)은 소스 import의 생태계다. Dart·Go 소스의 import는 읽지 않는다(pub:·go:는 의존성 파일로만 잰다).
- dep_names·import_names는 (이름, 줄 번호 1부터)를 파일 차례로 돌려주고, 같은 이름은 첫 줄만 남긴다. 생태계를 모르는 파일은
  []다. 줄은 줄바꿈 글자로 센다. 글 앞의 BOM은 뗀다. 주석은 아래 꼴마다 적은 만큼 뺀다. Python 3.10이라 tomllib 없이
  줄 정규식으로 읽는다.
- 의존성 파일
  - package.json: 맨 위 dependencies·devDependencies·peerDependencies·optionalDependencies의 키. 한 줄 JSON도 읽는다.
  - pypi 이름은 모두 PEP 503 꼴(소문자, '-_.' 묶음은 '-')로 낸다.
    - requirements*.txt: 줄마다 PEP 508 이름. 옵션(-r 등)·주소(git+…)·주석은 이름이 아니다.
    - pyproject.toml: [project]의 dependencies와 [project.optional-dependencies]·[dependency-groups]의 배열 글(인라인 표 안은
      아님). Poetry [tool.poetry.dependencies]·[tool.poetry.dev-dependencies]·[tool.poetry.group.<이름>.dependencies]의 키
      (python은 뺀다). [build-system]은 읽지 않는다.
    - Pipfile: [packages]·[dev-packages]의 키.
    - setup.py: install_requires·extras_require·tests_require 안의 글(사전 키는 아님).
  - pom.xml: <parent>·<dependency>·<plugin> 묶음마다 바로 안에서 처음 나온 groupId·artifactId(차례 무관)를 group:artifact로
    낸다. 줄은 artifactId 줄이다. 둘 중 하나가 없는 묶음은 건너뛴다. exclusion 안의 id와 주석 안은 읽지 않는다.
  - build.gradle·build.gradle.kts: 의존성 설정 이름(_GRADLE_CONFIGS) 뒤의 따옴표 group:artifact[:판]만 읽는다. platform(…)
    안도 읽고, plugins의 id는 읽지 않는다. // 와 /* */ 주석은 빼고, 따옴표 글 안의 같은 글자는 주석이 아니다.
  - pubspec.yaml: dependencies·dev_dependencies 바로 아래 키. go.mod: require 경로('// indirect' 줄은 뺀다).
- 소스 import
  - Python(.py·.ipynb): 'import a.b'는 a.b, 'from a import b'는 a와 a.b다. 괄호·역슬래시로 이은 from 묶음은 이름마다 그 줄이다.
    .ipynb는 코드 칸의 source만 읽는다(마크다운·raw 칸과 출력은 읽지 않음, _notebook_lines). 줄 번호는 노트북 파일의 줄이다.
    상대 import(from .)는 읽지 않는다. 노트북은 따옴표 글 하나만 있는 줄(_NB_LINE, 끝 쉼표 가능)의 글을 JSON 글로 풀어 Python
    줄로 읽고, 줄 번호는 노트북 파일의 줄이다.
  - Java·Kotlin: import(static 포함)의 이름. 끝의 '.*'와 as 별칭은 뗀다.
  - JS·TS(.vue·.svelte 포함): 'import·export … from', "import '…'", require('…')·import('…')의 글. 상대 경로('.'·'/'로 시작)는
    뺀다. 줄은 그 글이 있는 줄이다. // 뒤나 '*'·'/*'로 시작하는 줄(블록 주석)의 것은 읽지 않는다.
- match(entry, eco, name): 생태계가 같고, 두 쪽을 소문자로(pypi는 PEP 503 꼴로) 맞춰 같으면 참이다. 끝이 '/'·'*'인 줄은 그 앞
  글로 시작해도 참이다. import 생태계(java·py·js)는 하위 모듈(java·py는 '.', js는 '/'로 이음)도 참이다.
"""
import fnmatch
import json
import re

PREFIXES = ('npm', 'pypi', 'maven', 'pub', 'go', 'java', 'py', 'js')
_SUBMODULE = {'java': '.', 'py': '.', 'js': '/'}       # import 생태계: 하위 모듈을 잇는 글자
_IMPORT_ECO = {'.java': 'java', '.kt': 'java', '.py': 'py', '.ipynb': 'py',
               '.js': 'js', '.jsx': 'js', '.mjs': 'js', '.cjs': 'js', '.ts': 'js', '.tsx': 'js', '.vue': 'js', '.svelte': 'js'}

# 따옴표 글(한 줄 안)·# 주석·괄호와 구두점·그 밖의 낱말. package.json·TOML 배열·setup.py를 같은 낱말로 읽는다.
_TOKEN = re.compile(r'''"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*'|#[^\n]*|[\[\]{}():,=]|[^\s"'#\[\]{}():,=]+''')


# ---------------- 도움
def _base(path):
    return path.rsplit('/', 1)[-1]


def _ext(path):
    """확장자(소문자, 점 포함). s2lib.classify처럼 소문자로 본다."""
    base = _base(path)
    return '.' + base.rsplit('.', 1)[-1].lower() if '.' in base else ''


def _lines_of(text, found):
    """(이름, 글 위치) 목록 → 위치 차례의 (이름, 줄)."""
    out, line, last = [], 1, 0
    for name, pos in sorted(found, key=lambda item: item[1]):
        line += text.count('\n', last, pos)
        last = pos
        out.append((name, line))
    return out


def _first(items):
    """같은 이름은 첫 것만 남긴다(차례는 그대로)."""
    seen, out = set(), []
    for name, line in items:
        if name not in seen:
            seen.add(name)
            out.append((name, line))
    return out


def _pep503(name):
    return re.sub(r'[-_.]+', '-', name).lower()


_REQ = re.compile(r'\s*([A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)\s*(?=[\[(;@<>=!~]|$)')


def _req_name(spec):
    """PEP 508 요구 글의 이름(PEP 503 꼴). 이름으로 시작하지 않는 글(옵션·주소·경로)은 None."""
    m = _REQ.match(spec)
    return _pep503(m.group(1)) if m else None


# ---------------- 의존성 파일
_NPM_SECTIONS = ('dependencies', 'devDependencies', 'peerDependencies', 'optionalDependencies')


def _json_str(tok):
    """JSON 따옴표 글 낱말 → 글. 아니면 None."""
    try:
        value = json.loads(tok)
    except ValueError:
        return None
    return value if isinstance(value, str) else None


def _npm(text):
    toks = [(m.group(), m.start()) for m in _TOKEN.finditer(text)]
    found, depth, in_section = [], 0, False
    for i, (tok, pos) in enumerate(toks):
        if tok in ('{', '['):
            depth += 1
            if (depth == 2 and tok == '{' and i >= 2 and toks[i - 1][0] == ':'
                    and _json_str(toks[i - 2][0]) in _NPM_SECTIONS):
                in_section = True
        elif tok in ('}', ']'):
            if depth == 2:
                in_section = False
            depth -= 1
        elif in_section and depth == 2 and i + 1 < len(toks) and toks[i + 1][0] == ':':
            name = _json_str(tok)
            if name:
                found.append((name, pos))
    return _lines_of(text, found)


def _requirements(text):
    out = []
    for no, line in enumerate(text.split('\n'), 1):
        name = _req_name(re.sub(r'(?:^|\s)#.*', '', line))
        if name:
            out.append((name, no))
    return out


# 앞뒤 빈칸을 뗀 줄에 맞추고 이름의 빈칸은 나중에 뗀다(괄호 안에서 빈칸 수량자 둘이 붙으면 긴 빈칸 줄에서 세제곱으로 는다)
_TOML_HEADER = re.compile(r'\[\[?([^\[\]]+)\]\]?\s*(?:#.*)?$')
_TOML_KEY = re.compile(r'''\s*(?:"([^"\n]+)"|'([^'\n]+)'|([A-Za-z0-9_-]+))\s*=\s*''')
_POETRY_TABLE = re.compile(r'tool\.poetry\.(?:dependencies|dev-dependencies|group\.[^.]+\.dependencies)')


def _toml_array(text, depth, collect, no, out):
    """여러 줄일 수 있는 TOML 배열의 한 줄(조각). collect면 깊이 1의 따옴표 글(인라인 표 밖)을 PEP 508 이름으로 낸다.
    → 남은 깊이(0이면 닫힘)."""
    brace = 0
    for m in _TOKEN.finditer(text):          # '# …' 주석은 줄 끝까지 낱말 하나라 글·괄호로 읽히지 않는다
        tok = m.group()
        if tok == '[':
            depth += 1
        elif tok == ']':
            depth -= 1
            if depth == 0:
                break
        elif tok == '{':
            brace += 1
        elif tok == '}':
            brace -= 1
        elif collect and depth == 1 and brace == 0 and tok[0] in '"\'':
            name = _req_name(tok[1:-1])
            if name:
                out.append((name, no))
    return depth


def _toml(text, key_table, array_key):
    """줄마다 읽는 TOML. key_table(표)이면 그 표의 키가 패키지 이름이고, array_key(표, 키)이면 그 배열의 글이 PEP 508 요구
    글이다. 배열은 모두 끝까지 따라가므로 배열 안의 줄을 표 머리로 읽지 않는다."""
    out, table, depth, collect = [], '', 0, False
    for no, line in enumerate(text.split('\n'), 1):
        if depth:
            depth = _toml_array(line, depth, collect, no, out)
            continue
        m = _TOML_HEADER.match(line.strip())
        if m:                                          # 'a . b' → 'a.b'(re.sub('\s*\.\s*')는 긴 빈칸에서 제곱으로 는다)
            table = '.'.join(part.strip() for part in m.group(1).split('.')).replace('"', '').replace("'", '')
            continue
        m = _TOML_KEY.match(line)
        if not m:
            continue
        key = next(g for g in m.groups() if g is not None)
        if key_table(table):
            name = _pep503(key)
            if name != 'python':
                out.append((name, no))
        if line[m.end():].startswith('['):
            collect = array_key(table, key)
            depth = _toml_array(line[m.end() + 1:], 1, collect, no, out)
    return out


def _pyproject(text):
    return _toml(text, lambda t: _POETRY_TABLE.fullmatch(t) is not None,
                 lambda t, k: (t == 'project' and k == 'dependencies') or t in ('project.optional-dependencies', 'dependency-groups'))


def _pipfile(text):
    return _toml(text, lambda t: t in ('packages', 'dev-packages'), lambda t, k: False)


_SETUP_ARGS = ('install_requires', 'extras_require', 'tests_require')


def _setup_py(text):
    toks = [(m.group(), m.start()) for m in _TOKEN.finditer(text) if m.group()[0] != '#']
    found, i = [], 0
    while i < len(toks):
        if toks[i][0] in _SETUP_ARGS and i + 2 < len(toks) and toks[i + 1][0] == '=' and toks[i + 2][0] in ('[', '(', '{'):
            depth, i = 0, i + 2
            while i < len(toks):
                tok = toks[i][0]
                if tok in ('[', '(', '{'):
                    depth += 1
                elif tok in (']', ')', '}'):
                    depth -= 1
                    if depth == 0:
                        break
                elif tok[0] in '"\'' and not (i + 1 < len(toks) and toks[i + 1][0] == ':'):
                    name = _req_name(tok[1:-1])
                    if name:
                        found.append((name, toks[i][1]))
                i += 1
        i += 1
    return _lines_of(text, found)


# 닫지 않은 주석·CDATA는 파일 끝까지 간다. 태그 안에는 '<'가 없다. 태그 이름은 끝까지 읽는다((?!…): 뒤의 [^<>]*?와
# 글자를 나눠 갖지 않음). 그래서 깨진 파일·긴 이름도 길이에 비례해 읽는다.
_XML = re.compile(r'<!--.*?(?:-->|\Z)|<!\[CDATA\[.*?(?:\]\]>|\Z)|<[?!][^<>]*>|<(/?)([\w.:-]+)(?![\w.:-])[^<>]*?(/?)>', re.S)
_POM_BLOCKS = ('parent', 'dependency', 'plugin')
_POM_IDS = ('groupId', 'artifactId')


def _pom(text):
    found = []
    stack = []      # (태그, 묶음이면 {id 태그: (값, 여는 태그 위치)} 아니면 None, 여는 태그 위치, 여는 태그 끝)
    opened = {}     # 태그 → stack에 열린 수
    for m in _XML.finditer(text):
        close, tag, empty = m.groups()
        if tag is None or empty:                       # 주석·CDATA·<?…?>·<!…>·<x/>
            continue
        if not close:
            stack.append((tag, {} if tag in _POM_BLOCKS else None, m.start(), m.end()))
            opened[tag] = opened.get(tag, 0) + 1
            continue
        if not opened.get(tag):                        # 열지 않은 태그를 닫음
            continue
        while True:                                    # 닫지 않은 안쪽 태그는 버린다
            name, ids, start, inner = stack.pop()
            opened[name] -= 1
            if name == tag:
                break
        if tag in _POM_IDS:
            if stack and stack[-1][1] is not None:
                stack[-1][1].setdefault(tag, (text[inner:m.start()].strip(), start))
        elif ids is not None:
            (group, _), (artifact, pos) = ids.get('groupId', ('', 0)), ids.get('artifactId', ('', 0))
            if group and artifact:
                found.append((group + ':' + artifact, pos))
    return _lines_of(text, found)


_GRADLE_CONFIGS = ('implementation', 'api', 'compileOnly', 'runtimeOnly', 'testImplementation', 'testRuntimeOnly',
                   'annotationProcessor', 'kapt', 'ksp', 'developmentOnly', 'classpath', 'compile', 'testCompile')
# 설정 이름 뒤 빈칸은 한 수량자만 받는다('\s*\(?\s*'는 '('가 없을 때 빈칸 수량자 둘이 붙어 긴 빈칸에서 제곱으로 는다.
# 주석을 빈칸으로 바꾸므로 큰 주석 뒤에서 생긴다)
_GRADLE_DEP = re.compile(r'''\b(?:%s)\b\s*(?:\(\s*)?(?:platform\s*\(\s*)?(["'])([^"'\s:]+:[^"'\s:]+)(?::[^"'\n]*)?\1'''
                         % '|'.join(_GRADLE_CONFIGS))
_C_COMMENT = re.compile(r'''"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*'|//[^\n]*|/\*.*?(?:\*/|\Z)''', re.S)


def _blank_c_comments(text):
    """// 와 /* */ 주석을 같은 길이의 빈칸으로 바꾼다(줄바꿈은 두어 위치·줄이 그대로다). 따옴표 글은 그대로 둔다.
    닫지 않은 /*는 컴파일러처럼 파일 끝까지 주석이다."""
    return _C_COMMENT.sub(lambda m: m.group() if m.group()[0] in '"\'' else re.sub(r'[^\n]', ' ', m.group()), text)


def _gradle(text):
    code = _blank_c_comments(text)
    return _lines_of(code, [(m.group(2), m.start(2)) for m in _GRADLE_DEP.finditer(code)])


_YAML_KEY = re.compile(r'([A-Za-z_][\w-]*)\s*:(?:\s|$)')
_PUB_SECTIONS = ('dependencies', 'dev_dependencies')


def _pubspec(text):
    out, in_section, indent = [], False, None
    for no, line in enumerate(text.split('\n'), 1):
        code = re.sub(r'(?:^|\s)#.*', '', line).rstrip()
        if not code:
            continue
        ind = len(code) - len(code.lstrip(' '))
        m = _YAML_KEY.match(code, ind)
        if ind == 0:
            in_section, indent = bool(m) and m.group(1) in _PUB_SECTIONS, None
        elif in_section and m and indent in (None, ind):   # 바로 아래 키만(sdk: 같은 더 깊은 키는 아님)
            indent = ind
            out.append((m.group(1), no))
    return out


_GO_PATH = r'([^\s"()]+)\s+\S'          # 경로와 판. 따옴표로 싼 경로는 읽지 않는다
_GO_LINE = re.compile(_GO_PATH)
_GO_REQUIRE = re.compile(r'require\s+' + _GO_PATH)


def _gomod(text):
    out, block = [], False
    for no, line in enumerate(text.split('\n'), 1):
        code = line.split('//', 1)[0].strip()
        if block and code.startswith(')'):
            block = False
            continue
        if not block and re.fullmatch(r'require\s*\(', code):
            block = True
            continue
        m = (_GO_LINE if block else _GO_REQUIRE).match(code)
        if m and not re.search(r'//\s*indirect\b', line):
            out.append((m.group(1), no))
    return out


# 파일 이름(fnmatch) → (생태계, 읽는 함수). dep_eco와 dep_names가 같은 표를 쓴다.
_DEP_FILES = (('package.json', 'npm', _npm), ('requirements*.txt', 'pypi', _requirements), ('Pipfile', 'pypi', _pipfile),
              ('pyproject.toml', 'pypi', _pyproject), ('setup.py', 'pypi', _setup_py), ('pom.xml', 'maven', _pom),
              ('build.gradle', 'maven', _gradle), ('build.gradle.kts', 'maven', _gradle), ('pubspec.yaml', 'pub', _pubspec),
              ('go.mod', 'go', _gomod))


def _dep_file(path):
    base = _base(path)
    return next(((eco, read) for glob, eco, read in _DEP_FILES if fnmatch.fnmatchcase(base, glob)), (None, None))


# ---------------- 소스 import
_PY_IMPORT = re.compile(r'\s*import\s+(.*)')
# from 꼴 셋을 갈래로 나눠 빈칸·점 수량자가 서로 붙지 않게 한다(붙으면 긴 빈칸·점 줄에서 세제곱·제곱으로 는다).
#   'from 점들 [이름] import'(상대. 점은 끝까지 읽음), 'from 이름 import', 'from import'(이름 없음).
# group(1)은 절대 import의 이름(상대·이름 없음은 None), group(2)는 import 뒤 글이다.
_PY_FROM = re.compile(r'\s*from\b(?:\s*\.+(?!\.)(?:\s*[\w.]+)?|\s+(\w[\w.]*))?\s+import\b\s*(.*)')
_PY_DOTTED = re.compile(r'\s*(\w+(?:\.\w+)*)(?:\s+as\s+\w+)?\s*')
_PY_NAME = re.compile(r'\s*(\w+)(?:\s+as\s+\w+)?\s*')
_NB_LINE = re.compile(r'^\s*"(.*)",?\s*$')
_NB_TYPE = re.compile(r'^\s*"cell_type"\s*:\s*"([^"\\]*)"')
_NB_SOURCE = re.compile(r'^\s*"(?:source|input)"\s*:\s*(.*?)\s*$')    # input: nbformat 3 코드 칸의 source 자리


def _py_names(text, rx):
    """쉼표로 나눈 조각 중 rx에 맞는 이름. '*'와 빈 조각은 이름이 아니다."""
    return [m.group(1) for m in map(rx.fullmatch, text.split(',')) if m]


def _py_cut(text, closer):
    """from 묶음의 한 조각 → (이름 글, 묶음이 아직 열려 있으면 closer 아니면 None). closer는 ')'이나 역슬래시다."""
    if closer == ')':
        end = text.find(')')
        return (text, closer) if end < 0 else (text[:end], None)
    return (text[:-1], closer) if text.endswith('\\') else (text, None)


def _python(lines):
    """(줄 번호, Python 줄)들 → (이름, 줄)들."""
    out, mod, closer = [], '', None
    for no, raw in lines:
        code = raw.split('#', 1)[0].rstrip()
        if closer:                                     # 괄호·역슬래시로 이은 from 묶음
            body, closer = _py_cut(code, closer)
            if mod:
                out.extend((mod + '.' + name, no) for name in _py_names(body, _PY_NAME))
            continue
        for stmt in code.split(';'):
            m = _PY_FROM.match(stmt)
            if m:
                mod, rest = m.group(1) or '', m.group(2)   # 상대 import는 이름이 없어 읽지 않는다(이은 줄도)
                rest = rest.strip()
                body, closer = _py_cut(rest[1:], ')') if rest.startswith('(') else _py_cut(rest, '\\')
                if mod:
                    out.append((mod, no))
                    out.extend((mod + '.' + name, no) for name in _py_names(body, _PY_NAME))
                if closer:
                    break
                continue
            m = _PY_IMPORT.match(stmt)
            if m:
                out.extend((name, no) for name in _py_names(m.group(1), _PY_DOTTED))
    return out


def _nb_pieces(no, value):
    """source 값(글자열 하나나 글자열 목록) → (줄 번호 no, Python 줄)들"""
    for item in ([value] if isinstance(value, str) else value if isinstance(value, list) else []):
        if isinstance(item, str):
            for piece in item.split('\n'):
                yield no, piece


def _notebook_lines(text):
    """노트북 파일의 코드 칸 source → (그 줄 번호, JSON 글로 풀어 낸 Python 줄). 마크다운·raw 칸과 출력(outputs)의 글은 Python이 아니라서
    읽지 않는다(최종 검토 고침: 마크다운의 'import torch'가 PyTorch 꼬리표를 내던 것).
    nbformat(Jupyter·VS Code·Colab)은 칸의 키를 차례대로 써서 "cell_type"이 "source"보다 먼저 온다. source 배열(줄마다 따옴표 글
    하나, ']'로 닫음)은 그 앞 cell_type이 code일 때만 읽고, 배열이 끝나면 칸 종류를 지운다. 한 줄 꼴("source": [...] · "...")도 읽는다.
    nbformat 3 코드 칸의 "input"도 source로 본다. 첫 source가 첫 cell_type보다 먼저인(키 차례가 다른) 파일은 칸 종류를 알 수 없어
    모든 source를 읽는다(출력은 여전히 읽지 않음)."""
    lines = text.split('\n')
    first_type = next((i for i, line in enumerate(lines) if _NB_TYPE.match(line)), None)
    first_src = next((i for i, line in enumerate(lines) if _NB_SOURCE.match(line)), None)
    by_type = first_type is not None and (first_src is None or first_type < first_src)
    ctype, in_src = None, False
    for no, line in enumerate(lines, 1):
        if in_src:
            if line.lstrip().startswith(']'):
                in_src, ctype = False, None
                continue
            m = _NB_LINE.match(line)
            if m and (ctype == 'code' or not by_type):
                try:
                    source = json.loads('"' + m.group(1) + '"')
                except ValueError:
                    continue
                yield from _nb_pieces(no, source)
            continue
        m = _NB_TYPE.match(line)
        if m:
            ctype = m.group(1)
            continue
        m = _NB_SOURCE.match(line)
        if not m:
            continue
        rest = m.group(1)
        if rest == '[':
            in_src = True
            continue
        if ctype == 'code' or not by_type:               # 한 줄 꼴: "source": [] · ["…", …] · "…"
            try:
                yield from _nb_pieces(no, json.loads(rest[:-1] if rest.endswith(',') else rest))
            except ValueError:
                pass
        ctype = None


_JAVA_IMPORT = re.compile(r'[ \t]*import\s+(?:static\s+)?([\w$]+(?:\.[\w$]+)*)')


def _java(text):
    out = []
    for no, line in enumerate(text.split('\n'), 1):
        m = _JAVA_IMPORT.match(line)
        if m:
            out.append((m.group(1), no))
    return out


# 문장 머리(줄 처음이나 ';' 뒤)의 import·export … from '…'. 가운데는 import 절의 꼴만 본다:
# [type] [기본 이름,] (* [as 이름] | {…} | 이름). {…}는 여러 줄일 수 있고 // · /* */ 주석을 넘는다. 꼴로만 읽으므로
# 따옴표·';' 없는 긴 파일(export const … 줄들)에서도 시도마다 이름 하나·{…} 하나에서 끝난다(줄 수에 비례).
# {…} 안의 // 주석은 줄 끝까지 가야 한다(주석 글을 다른 글자로 나눠 읽는 길이 없어 닫지 않은 {에서도 한 번에 끝난다).
# from 앞의 빈칸은 갈래마다 한 수량자만 받는다('* [as 이름]' 뒤에 빈칸 수량자 둘이 붙으면 긴 빈칸에서 제곱으로 는다).
_JS_BRACES = r'''\{(?:[^{}'";/]|//[^\n]*(?![^\n])|/\*(?:[^*]|\*(?!/))*\*/)*\}'''
_JS_FROM = re.compile(r'''(?m)(?:^|;)[ \t]*(?:import|export)\b(?:\s+type)?(?:\s*[\w$]+\s*,)?\s*'''
                      r'''(?:\*\s*(?:as\s+[\w$]+\s*)?|(?:''' + _JS_BRACES + r'''|[\w$]+)\s*)\bfrom\s*(['"])([^'"\n]+)\1''')
_JS_BARE = re.compile(r'''(?m)(?:^|;)[ \t]*import\s*(['"])([^'"\n]+)\1''')
_JS_CALL = re.compile(r'''\b(?:require|import)\s*\(\s*(['"])([^'"\n]+)\1\s*\)''')


_JS_COMMENT_LINE = re.compile(r'[ \t]*(?:\*|/\*)')      # 블록 주석 안의 줄('*'·'/*'로 시작)


def _js(text):
    """맞은 글을 문장 머리 차례로 보고, 줄마다 한 번만 그 줄의 주석 시작(cut)을 잰다. 문장 머리가 cut 뒤면 주석 속이다
    (// 뒤이거나 '*'·'/*'로 시작하는 줄). 긴 한 줄에서도 길이에 비례한다."""
    cands = sorted((m.start(), m.start(2), m.group(2)) for rx in (_JS_FROM, _JS_BARE, _JS_CALL) for m in rx.finditer(text)
                   if not m.group(2).startswith(('.', '/')))
    found, line_end, cut = [], -1, -1
    for start, pos, spec in cands:
        if start > line_end:
            line_start = text.rfind('\n', 0, start) + 1
            line_end = text.find('\n', start)
            line_end = len(text) if line_end < 0 else line_end
            cut = line_start if _JS_COMMENT_LINE.match(text, line_start) else text.find('//', line_start, line_end)
        if cut < 0 or cut > start:
            found.append((spec, pos))
    return _lines_of(text, found)


# ---------------- 밖에서 쓰는 것
def dep_eco(path):
    """의존성 파일의 생태계(npm·pypi·maven·pub·go). path는 레포 상대 경로이고 파일 이름으로 고른다. 그 밖은 None."""
    return _dep_file(path)[0]


def import_eco(path):
    """소스 파일의 import 생태계(java·py·js). 확장자로 고른다. 그 밖(.dart·.go 등)은 None."""
    return _IMPORT_ECO.get(_ext(path))


def _no_bom(text):
    """글 앞의 BOM(U+FEFF)을 뗀다. s2는 파일을 utf-8로 풀어 BOM이 남는다. 줄바꿈이 없는 글자라 줄 번호는 그대로다."""
    return text[1:] if text.startswith('\U0000feff') else text


def dep_names(path, text):
    """의존성 파일의 이름 → [(이름, 줄)]. 파일 차례이고 같은 이름은 첫 줄만. 생태계를 모르면 []."""
    read = _dep_file(path)[1]
    return _first(read(_no_bom(text))) if read else []


def import_names(path, text):
    """소스 파일의 import 이름 → [(이름, 줄)]. 파일 차례이고 같은 이름은 첫 줄만. 생태계를 모르면 []."""
    text = _no_bom(text)
    eco = import_eco(path)
    if eco == 'java':
        items = _java(text)
    elif eco == 'py':
        items = _python(_notebook_lines(text) if _ext(path) == '.ipynb' else enumerate(text.split('\n'), 1))
    elif eco == 'js':
        items = _js(text)
    else:
        return []
    return _first(items)


def parse_entry(entry):
    """detect 글 → (생태계, 몸, 접두사인가). 끝이 '/'·'*'이면 접두사이고 끝 '*'는 뗀다.
    첫 ':' 앞이 PREFIXES에 없으면(':'가 없을 때도) ValueError. 끝 '*'를 뗀 몸이 비어도(모든 이름에 맞는 줄) ValueError다
    (정의 파일 검사 5와 같은 뜻)."""
    eco, sep, body = entry.partition(':')
    if not sep or eco not in PREFIXES:
        raise ValueError('detect 접두어가 %s 중 하나가 아닙니다: %r' % (' '.join(PREFIXES), entry))
    if not body.removesuffix('*'):
        raise ValueError('detect 접두어 뒤가 비었습니다: %r' % (entry,))
    return eco, body.removesuffix('*'), body.endswith(('/', '*'))


def match(entry, eco, name):
    """detect 글 entry가 생태계 eco의 이름 name에 맞는가(모듈 설명의 match 규칙)."""
    entry_eco, body, is_prefix = parse_entry(entry)
    if entry_eco != eco:
        return False
    body, name = body.lower(), name.lower()
    if eco == 'pypi':
        body, name = _pep503(body), _pep503(name)
    sep = _SUBMODULE.get(eco)
    return name == body or (is_prefix and name.startswith(body)) or (sep is not None and name.startswith(body + sep))


def match_file(glob, path):
    """레포 상대 경로가 files glob에 맞는가(fnmatch: '*'는 '/'도 넘는다)."""
    return fnmatch.fnmatchcase(path, glob)


def match_config(sub, line):
    """줄에 configs 글 조각이 들어 있는가(소문자로 비교)."""
    return sub.lower() in line.lower()
