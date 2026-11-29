"""lv-stat 2판: 정의 파일(defs/techs.json) 읽기. 공고 줄 분류기와 작업자가 같은 정의를 쓴다. 2026-11-28.

- 정의 파일은 defs_build.py가 만든다. 이 모듈은 읽고 검사만 한다(표준 라이브러리만).
- load(path=None)는 검사(validate)를 지난 파일만 Defs로 돌려주고, 아니면 DefsError('정의 파일이 맞지 않습니다: <첫 문제>')를
  낸다. path가 None이면 부를 때의 DEFAULT_PATH를 읽는다.
- defs/ 폴더에는 __init__.py를 두지 않는다. 두면 `import defs`가 이 모듈 대신 그 폴더를 집는다.
- 이름 찾기(Defs.canonical)는 norm(NFC → 공백 묶음을 한 칸 → 앞뒤 공백 지움 → casefold)으로 한다. noScan 글도 찾는다.
- 줄 글 훑기의 말은 Defs.phrases()다: (글, 대소문자 구분, 효과). noScan 글은 빠지고, 능력의 when 말은 없다(any_of로만 읽음).
- 이름 목록의 차례는 어디서나 (casefold, 글)이다: kinds[].members(검사 7)·detectable_names·languages.

검사 13가지. 문제 글에는 괄호 안의 낱말이 들어간다. 꼴이 틀린 줄은 문제로 적고 뒤 검사에서 뺀다.
  1. dictVersion이 YYYY-MM-DD.N(ASCII 숫자)이다 (dictVersion).
  2. 기술 이름이 겹치지 않고, 칸이 name aliases kind categories detect detectable qsh noScan caseSensitive다 (techs[이름]).
  3. 기술 categories가 CODES 안에 있고 겹치지 않는다 (.categories).
  4. 기술 kind가 kinds 안에 있다 (.kind).
  5. detect의 칸이 deps imports files configs이고 모두 빈 글 없는 목록이다. deps는 npm:·pypi:·maven:·pub:·go:, imports는
     java:·py:·js:·pub:·go:로 시작하고, 접두어 뒤(끝의 접두사 표시 '*'를 뺀 글)가 비지 않는다. maven: 뒤는
     <group>:<artifact>이나 <group>:*, pypi: 뒤는 PEP 503 꼴이다. files는 '/'로 시작하지 않고 configs는 소문자다 (.detect).
  6. detectable이면 categories가 있고 kind가 ai_tool이 아니다 (.detectable).
  7. kinds 이름이 겹치지 않고, categories가 CODES 안에 있고, members가 그 kind를 가진 기술 이름의 정렬이다 (kinds[이름]).
  8. 갈래 줄의 (name, category)가 겹치지 않고, 이름 모음이 BRANCHES와 같고, words·evidence가 있다 (branches).
  9. 능력 이름이 겹치지 않고, categories·apply가 CODES 안, branch는 BRANCHES 안이나 null, kind는 kinds 안이나 null,
     when[]은 {words(빈 목록 아님), apply, qsh, ask}다 (capabilities[이름]).
  10. exclusions에 qsh_words·none_words·conflict_words(빈 글 없는 목록)가 있다 (exclusions).
  11. noScan·caseSensitive가 그 기술의 이름·별칭 안에 있다 (.noScan·.caseSensitive).
  12. 서로 다른 두 기술의 이름·별칭이 같은 norm을 갖지 않는다 (이름 겹침).
  13. phrases()의 말 중 주인(효과)이 다른 둘이 같은 키(norm에서 빈칸을 모두 지운 글)를 갖지 않는다. 대소문자를 가리는 짧은
      말끼리는 글 그대로 비교한다. 능력의 when 말은 보지 않는다 (말 겹침).
"""
import json
import os
import re
import string
import unicodedata

CODES = ('L', 'O', 'B', 'E', 'D', 'F', 'A')
BRANCHES = ('async', 'realtime', 'batch', 'external', 'dataplatform', 'mobile', 'ml', 'llm', 'finetune_serving',
            'mlops', 'vision')
RELATIONS = ('example', 'choose', 'all', 'none')
DEFAULT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'defs', 'techs.json')

_TECH_FIELDS = ('name', 'aliases', 'kind', 'categories', 'detect', 'detectable', 'qsh', 'noScan', 'caseSensitive')
_DETECT_FIELDS = ('deps', 'imports', 'files', 'configs')
_DEP_PREFIXES = ('npm:', 'pypi:', 'maven:', 'pub:', 'go:')
_IMPORT_PREFIXES = ('java:', 'py:', 'js:', 'pub:', 'go:')
_EXCLUSIONS = (('qsh_words', ('qsh',)), ('none_words', ('none',)), ('conflict_words', ('conflict',)))
_VERSION = re.compile(r'\d{4}-\d{2}-\d{2}\.\d+', re.ASCII)
_PREFIX = '정의 파일이 맞지 않습니다: '


class DefsError(ValueError):
    """정의 파일이 없거나, JSON이 아니거나, 검사를 지나지 못했다."""


def norm(s: str) -> str:
    """찾기 키: NFC → 공백 묶음을 한 칸으로 → 앞뒤 공백 지움 → casefold."""
    return ' '.join(unicodedata.normalize('NFC', s).split()).casefold()


def _short(phrase):
    """짧은 말: 2자 이하이고 ASCII 영문 글자가 하나 이상 있다(C·R·Go·JS·C#·MQ·DW·DB·k6)."""
    return len(phrase) <= 2 and any(c in string.ascii_letters for c in phrase)


def is_case_sensitive(phrase: str, explicit=()) -> bool:
    """대소문자를 가려 훑는 말: explicit(그 기술의 caseSensitive)에 있거나 짧은 말이다."""
    return phrase in explicit or _short(phrase)


def _sort_key(s):
    return (s.casefold(), s)


def _is_words(value, allow_empty=True):
    """빈 글(공백만 있는 글 포함)이 없는 글 목록인가. allow_empty가 거짓이면 빈 목록도 안 된다."""
    return (isinstance(value, list) and (allow_empty or bool(value))
            and all(isinstance(w, str) and bool(w.strip()) for w in value))


def _is_codes(value):
    """CODES 안의 값이 겹치지 않는 목록인가."""
    return (isinstance(value, list) and all(isinstance(c, str) and c in CODES for c in value)
            and len(set(value)) == len(value))


def _name_of(row):
    """줄의 이름(공백만이 아닌 글). 줄이 객체가 아니거나 이름이 없으면 None."""
    name = row.get('name') if isinstance(row, dict) else None
    return name if isinstance(name, str) and name.strip() else None


def _rows(data, key, out):
    """data[key]가 목록이면 그 목록, 아니면 문제를 적고 []."""
    rows = data.get(key)
    if isinstance(rows, list):
        return rows
    out.append(f'{key}: 목록이 아닙니다')
    return []


def _entry_problem(key, entry):
    """detect 글 하나(빈 글이 아님)의 문제. 맞으면 None."""
    if key == 'files':
        return "'/'로 시작합니다" if entry.startswith('/') else None
    if key == 'configs':
        return None if entry == entry.lower() else '소문자가 아닙니다'
    prefixes = _DEP_PREFIXES if key == 'deps' else _IMPORT_PREFIXES
    prefix = next((p for p in prefixes if entry.startswith(p)), None)
    if prefix is None:
        return '접두어가 ' + '·'.join(prefixes) + ' 중 하나가 아닙니다'
    body = entry[len(prefix):]
    if not body.removesuffix('*'):          # 끝의 '*'는 접두사 표시일 뿐이다
        return '접두어 뒤가 비었습니다'
    if prefix == 'maven:':
        parts = body.split(':')
        if not (len(parts) == 2 and parts[0] and '*' not in parts[0] and parts[1]
                and (parts[1] == '*' or '*' not in parts[1])):
            return 'maven 꼴(<group>:<artifact>·<group>:*)이 아닙니다'
    if prefix == 'pypi:' and re.sub(r'[-_.]+', '-', body).lower() != body:
        return 'PEP 503 꼴(소문자, -_. 묶음은 -)이 아닙니다'
    return None


def _check_detect(at, detect, out):
    """검사 5."""
    if not (isinstance(detect, dict) and set(detect) == set(_DETECT_FIELDS)):
        out.append(f'{at}.detect: 칸이 deps imports files configs가 아닙니다')
        return
    for key in _DETECT_FIELDS:
        if not _is_words(detect[key]):
            out.append(f'{at}.detect.{key}: 빈 글 없는 글 목록이 아닙니다')
            continue
        for entry in detect[key]:
            why = _entry_problem(key, entry)
            if why:
                out.append(f'{at}.detect.{key}: {why}({entry!r})')


def _check_techs(data, kind_names, out):
    """검사 2~6·11. 이름이 있는 기술 줄을 돌려준다(검사 7·12·13이 씀)."""
    named, seen = [], set()
    for i, row in enumerate(_rows(data, 'techs', out)):
        name = _name_of(row)
        if name is None:
            out.append(f'techs[#{i}]: 이름이 없습니다')
            continue
        at = f'techs[{name}]'
        if name in seen:
            out.append(f'{at}: 이름이 겹칩니다')
        seen.add(name)
        named.append(row)
        if set(row) != set(_TECH_FIELDS):
            missing = [k for k in _TECH_FIELDS if k not in row]
            extra = sorted(str(k) for k in row if k not in _TECH_FIELDS)
            out.append(f'{at}: 칸이 {" ".join(_TECH_FIELDS)}가 아닙니다(없음 {missing}, 남음 {extra})')
        for key in ('aliases', 'noScan', 'caseSensitive'):
            if not _is_words(row.get(key)):
                out.append(f'{at}.{key}: 빈 글 없는 글 목록이 아닙니다')
        cats, kind = row.get('categories'), row.get('kind')
        if not _is_codes(cats):
            out.append(f'{at}.categories: CODES 안의 겹치지 않는 목록이 아닙니다({cats!r})')
        if not (isinstance(kind, str) and kind in kind_names):
            out.append(f'{at}.kind: kinds에 없는 종류입니다({kind!r})')
        _check_detect(at, row.get('detect'), out)
        detectable = row.get('detectable')
        if not isinstance(detectable, bool):
            out.append(f'{at}.detectable: 참·거짓이 아닙니다')
        elif detectable and (cats == [] or kind == 'ai_tool'):
            out.append(f'{at}.detectable: 참인데 categories가 비었거나 kind가 ai_tool입니다')
        if not isinstance(row.get('qsh'), bool):
            out.append(f'{at}.qsh: 참·거짓이 아닙니다')
        if _is_words(row.get('aliases')):
            spelled = [name, *row['aliases']]
            for key in ('noScan', 'caseSensitive'):
                stray = [w for w in row[key] if w not in spelled] if _is_words(row.get(key)) else []
                if stray:
                    out.append(f'{at}.{key}: 이름·별칭에 없는 글입니다({stray!r})')
    return named


def _check_kinds(data, techs, out):
    """검사 7. 이름과 words가 맞는 종류 줄을 돌려준다(검사 13이 씀)."""
    good, seen = [], set()
    for i, row in enumerate(_rows(data, 'kinds', out)):
        name = _name_of(row)
        if name is None:
            out.append(f'kinds[#{i}]: 이름이 없습니다')
            continue
        at = f'kinds[{name}]'
        if name in seen:
            out.append(f'{at}: 이름이 겹칩니다')
        seen.add(name)
        if not _is_codes(row.get('categories')):
            out.append(f'{at}: categories가 CODES 안의 겹치지 않는 목록이 아닙니다')
        want = sorted((t['name'] for t in techs if t.get('kind') == name), key=_sort_key)
        if row.get('members') != want:
            out.append(f'{at}: members가 그 종류를 가진 기술 이름의 정렬과 다릅니다(맞는 값 {want!r})')
        if _is_words(row.get('words')):
            good.append(row)
        else:
            out.append(f'{at}: words가 빈 글 없는 글 목록이 아닙니다')
    return good


def _check_branches(data, out):
    """검사 8. 꼴이 맞는 갈래 줄을 돌려준다(검사 13이 씀)."""
    good, seen = [], set()
    for i, row in enumerate(_rows(data, 'branches', out)):
        if not (isinstance(row, dict) and isinstance(row.get('name'), str) and isinstance(row.get('category'), str)
                and row['category'] in CODES and _is_words(row.get('words'), allow_empty=False)
                and isinstance(row.get('evidence'), str) and row['evidence'].strip()):
            out.append(f'branches[#{i}]: name·category(CODES)·words(빈 목록 아님)·evidence가 맞지 않습니다')
            continue
        key = (row['name'], row['category'])
        if key in seen:
            out.append(f'branches[{key[0]}/{key[1]}]: 같은 (name, category) 줄이 또 있습니다')
            continue
        seen.add(key)
        good.append(row)
    names = {row['name'] for row in good}
    if names != set(BRANCHES):
        missing = [b for b in BRANCHES if b not in names]
        out.append(f'branches: 갈래 이름이 BRANCHES와 다릅니다(없음 {missing}, 남음 {sorted(names - set(BRANCHES))})')
    return good


def _is_when(row):
    return (isinstance(row, dict) and _is_words(row.get('words'), allow_empty=False) and _is_codes(row.get('apply'))
            and isinstance(row.get('qsh'), bool) and isinstance(row.get('ask'), bool))


def _check_capabilities(data, kind_names, out):
    """검사 9. 이름과 words가 맞는 능력 줄을 돌려준다(검사 13이 씀)."""
    good, seen = [], set()
    for i, row in enumerate(_rows(data, 'capabilities', out)):
        name = _name_of(row)
        if name is None:
            out.append(f'capabilities[#{i}]: 이름이 없습니다')
            continue
        at = f'capabilities[{name}]'
        if name in seen:
            out.append(f'{at}: 이름이 겹칩니다')
        seen.add(name)
        for key in ('categories', 'apply'):
            if not _is_codes(row.get(key)):
                out.append(f'{at}.{key}: CODES 안의 겹치지 않는 목록이 아닙니다')
        for key, allowed, label in (('branch', BRANCHES, 'BRANCHES'), ('kind', kind_names, 'kinds')):
            if key not in row:
                out.append(f'{at}.{key}: 칸이 없습니다')
            elif not (row[key] is None or (isinstance(row[key], str) and row[key] in allowed)):
                out.append(f'{at}.{key}: {label}에 없는 이름입니다({row[key]!r})')
        for key in ('qsh', 'aiTool'):
            if not isinstance(row.get(key), bool):
                out.append(f'{at}.{key}: 참·거짓이 아닙니다')
        when = row.get('when')
        if not (isinstance(when, list) and all(_is_when(w) for w in when)):
            out.append(f'{at}.when: {{words(빈 목록 아님), apply, qsh, ask}} 줄의 목록이 아닙니다')
        if _is_words(row.get('words')):
            good.append(row)
        else:
            out.append(f'{at}.words: 빈 글 없는 글 목록이 아닙니다')
    return good


def _check_exclusions(data, out):
    """검사 10. 꼴이 맞는 뺄 말 목록을 돌려준다(검사 13이 씀)."""
    ex = data.get('exclusions')
    if not isinstance(ex, dict):
        out.append('exclusions: 객체가 아닙니다')
        return {}
    good = {}
    for key, _ in _EXCLUSIONS:
        if _is_words(ex.get(key)):
            good[key] = ex[key]
        else:
            out.append(f'exclusions.{key}: 빈 글 없는 글 목록이 아닙니다')
    return good


def _check_name_clash(techs, out):
    """검사 12. noScan 글도 이름·별칭이므로 본다(canonical이 찾는 글)."""
    owner = {}
    for t in techs:
        if not _is_words(t.get('aliases')):
            continue
        for w in (t['name'], *t['aliases']):
            first = owner.setdefault(norm(w), (w, t['name']))
            if first[1] != t['name']:
                out.append(f'이름 겹침: {first[0]!r}({first[1]})와 {w!r}({t["name"]})')


def _check_word_clash(phrases, out):
    """검사 13. phrases는 _phrase_list의 (글, 대소문자 구분, 효과)이고, 효과가 주인이다."""
    groups = {}
    for word, _, effect in phrases:
        groups.setdefault(norm(word).replace(' ', ''), []).append((word, effect))
    for items in groups.values():
        for i, (w1, e1) in enumerate(items):
            for w2, e2 in items[i + 1:]:
                if e1 != e2 and not (_short(w1) and _short(w2) and w1 != w2):
                    out.append(f'말 겹침: {w1!r}({"/".join(e1)})와 {w2!r}({"/".join(e2)})')


def _phrase_list(techs, kinds, branches, capabilities, exclusions):
    """(글, 대소문자 구분, 효과) 목록. 파일 차례이고, 같은 줄은 한 번만 넣는다."""
    out, seen = [], set()

    def add(word, explicit, effect):
        row = (word, is_case_sensitive(word, explicit), effect)
        if row not in seen:
            seen.add(row)
            out.append(row)

    for t in techs:
        for w in (t['name'], *t['aliases']):
            if w not in t['noScan']:
                add(w, t['caseSensitive'], ('name', t['name']))
    for k in kinds:
        for w in k['words']:
            add(w, (), ('kind', k['name']))
    for b in branches:
        for w in b['words']:
            add(w, (), ('branch', b['name'], b['category']))
    for c in capabilities:
        for w in c['words']:
            add(w, (), ('cap', c['name']))
    for key, effect in _EXCLUSIONS:
        for w in exclusions.get(key, ()):
            add(w, (), effect)
    return out


def validate(data: dict) -> list[str]:
    """정의의 문제 글 목록. 비어 있으면 맞는 파일이다(검사는 머리 설명)."""
    if not isinstance(data, dict):
        return ['맨 위가 객체가 아닙니다']
    out = []
    version = data.get('dictVersion')
    if not (isinstance(version, str) and _VERSION.fullmatch(version)):
        out.append(f'dictVersion: YYYY-MM-DD.N 꼴이 아닙니다({version!r})')
    if data.get('source') is not None and not isinstance(data['source'], dict):
        out.append('source: 객체가 아닙니다')
    kind_rows = data.get('kinds')
    kind_names = {n for n in map(_name_of, kind_rows) if n} if isinstance(kind_rows, list) else set()
    techs = _check_techs(data, kind_names, out)              # 검사 2~6·11
    kinds = _check_kinds(data, techs, out)                   # 검사 7
    branches = _check_branches(data, out)                    # 검사 8
    caps = _check_capabilities(data, kind_names, out)        # 검사 9
    exclusions = _check_exclusions(data, out)                # 검사 10
    _check_name_clash(techs, out)                            # 검사 12
    scan_techs = [t for t in techs if all(_is_words(t.get(k)) for k in ('aliases', 'noScan', 'caseSensitive'))]
    _check_word_clash(_phrase_list(scan_techs, kinds, branches, caps, exclusions), out)   # 검사 13
    return out


class Defs:
    """검사를 지난 정의(load가 만든다). 작업자는 .techs·.kinds·.canonical()·.detectable_names()·.languages()·
    .dict_version만 쓴다."""

    def __init__(self, data: dict):
        """data는 validate(data) == []인 정의다."""
        self.dict_version = data['dictVersion']
        self.source = data.get('source') or {}
        self.techs = {t['name']: t for t in data['techs']}
        self.kinds = {k['name']: k for k in data['kinds']}
        self.branch_rows = list(data['branches'])
        self.capabilities = {c['name']: c for c in data['capabilities']}
        self.exclusions = {key: list(data['exclusions'][key]) for key, _ in _EXCLUSIONS}
        self._names = {norm(w): t['name'] for t in data['techs'] for w in (t['name'], *t['aliases'])}
        self._rows = {(r['name'], r['category']): r for r in self.branch_rows}
        self._first = {}
        for r in self.branch_rows:
            self._first.setdefault(r['name'], r)
        self._phrases = _phrase_list(data['techs'], data['kinds'], self.branch_rows, data['capabilities'],
                                     self.exclusions)

    def canonical(self, name: str) -> str | None:
        """정규 이름이나 별칭(noScan 글 포함)을 norm으로 찾은 정규 이름. 없거나 빈 글이면 None."""
        return self._names.get(norm(name))

    def categories_of(self, names) -> set[str]:
        """이름들(정규 이름·별칭)의 categories 합집합. 모르는 이름은 뺀다."""
        out = set()
        for n in names:
            c = self.canonical(n)
            if c:
                out.update(self.techs[c]['categories'])
        return out

    def branch_default(self, name: str) -> dict:
        """그 갈래의 첫 줄(파일 차례). BRANCHES에 없는 이름이면 KeyError."""
        return self._first[name]

    def branch_row(self, name: str, category: str) -> dict | None:
        return self._rows.get((name, category))

    def detectable_names(self, code: str) -> list[str]:
        """detectable이 참이고 categories에 code가 있는 이름((casefold, 글) 차례)."""
        return sorted((n for n, t in self.techs.items() if t['detectable'] and code in t['categories']), key=_sort_key)

    def languages(self) -> list[str]:
        """kind가 language인 이름((casefold, 글) 차례)."""
        return sorted((n for n, t in self.techs.items() if t['kind'] == 'language'), key=_sort_key)

    def phrases(self) -> list[tuple[str, bool, tuple]]:
        """(글, 대소문자 구분, 효과)의 목록(새 목록). 효과는 ('name', 정규 이름)·('kind', 종류)·('branch', 갈래, 카테고리)·
        ('cap', 능력)·('qsh',)·('none',)·('conflict',)이다."""
        return list(self._phrases)


def load(path: str | None = None) -> Defs:
    """정의 파일을 읽고 검사한 Defs. path가 None이면 부를 때의 DEFAULT_PATH를 읽는다(시험이 바꿀 수 있게)."""
    if path is None:
        path = DEFAULT_PATH
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except OSError as e:
        raise DefsError(f'{_PREFIX}파일을 읽지 못했습니다({type(e).__name__})') from e
    except ValueError as e:      # 깨진 JSON(JSONDecodeError)·UTF-8이 아님(UnicodeDecodeError)
        raise DefsError(f'{_PREFIX}JSON 파일이 아닙니다({type(e).__name__})') from e
    problems = validate(data)
    if problems:
        raise DefsError(_PREFIX + problems[0])
    return Defs(data)
