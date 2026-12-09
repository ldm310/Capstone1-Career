r"""lv-stat 2판: 공고 줄 글 훑기. 정의의 말(Defs.phrases())을 줄 글에서 찾아 이름·종류·갈래·능력과 뺄 말 신호를 낸다. 2026-11-28.

- 훑기 전 글: NFKC(전각 글자 → 반각) → WS(lines.WS) 묶음을 한 칸으로 → 앞뒤 공백 지움.
- 두 번 훑는다. 첫째는 기술·종류·갈래·뺄 말, 둘째는 능력 말이다. 능력 말은 팀 자료가 없을 때만 쓰는데(A6), 한 번에 훑으면
  쓰지 않을 긴 능력 말('비동기 처리')이 그 안의 갈래 말('비동기')을 가린다.
- 훑기마다 모든 말을 (...) 한 묶음씩 이은 정규식 하나를 만든다(re.I). 말은 글 길이가 긴 것부터, 같으면 글 차례로 놓는다.
  finditer로 겹치지 않게 찾고, 맞은 말은 m.lastindex로 안다. 그래서 같은 자리에서는 긴 말이 이긴다('Firebase Hosting').
- 둘째 훑기에서 맞은 능력 말의 자리가 첫째 훑기에서 맞은 말(기술 이름·별칭·종류·갈래·뺄 말) 하나의 자리 안에 다 들면 그 능력 말은
  버린다('벡터 DB'의 'DB'는 데이터베이스 능력이 아니다. 부록 A 46번). 첫째 말을 품은 더 긴 능력 말('SQL 튜닝'·'외부 API 연동')과
  걸치기만 한 능력 말('REST API 개발'의 'API 개발')은 센다.
- 말 하나의 꼴(phrase_pattern):
  - 말의 빈칸 자리는 \s*다('스프링부트' = '스프링 부트').
  - 경계는 ASCII 영문·숫자 끝에만 붙인다. 한글 끝에는 붙이지 않으므로 조사가 바로 붙어도 찾는다('자바와'). 경계 글자에 \w를
    쓰지 않는다(Python의 \w는 한글을 포함해 'C언어'에서 C를 찾지 못한다).
  - 긴 말: 앞에 영문·숫자·_가, 뒤에 영문·_가 붙으면 맞지 않는다. 뒤의 숫자는 판 숫자로 본다('Python3').
  - 짧은 말(2자 이하이고 ASCII 글자가 있음)은 앞뒤 경계가 더 넓다: 앞에 &·-, 뒤에 숫자·#·+·&·-도 막는다('R&D'·'C#'·'C++'·
    'B2C'·'Objective-C'에서 R·C를 찾지 않음).
  - 한 음절 한글 말('쉘'·'셸')은 앞에 한글 음절이 붙으면 맞지 않는다('미쉘'·'에그쉘'). 뒤는 열어 두어 조사·붙여 쓴 낱말
    ('쉘을'·'쉘명령어')도 찾는다.
  - 대소문자를 가리는 말은 (?-i:...)로, 나머지는 (?:...)로 싼다. 잡는 묶음은 없다(m.lastindex가 말 차례가 되게).
- 줄 글은 어디에도 남기지 않는다. 표준 라이브러리만 쓴다.
"""
import collections
import re
import string
import unicodedata

from defs import is_case_sensitive
from lines import WS

Found = collections.namedtuple('Found', 'names kinds branches caps qsh none conflict')

_ASCII_ALNUM = frozenset(string.ascii_letters + string.digits)
_LONG = ('A-Za-z0-9_', 'A-Za-z_')              # 긴 말의 (앞, 뒤)에 붙으면 안 되는 글자
_SHORT = ('A-Za-z0-9_&-', 'A-Za-z0-9_#+&-')    # 짧은 말의 (앞, 뒤)에 붙으면 안 되는 글자
_NEVER = '(?!)'                                # 말이 하나도 없을 때: 아무 데서도 맞지 않는다


def phrase_pattern(phrase: str, case_sensitive: bool) -> str:
    """말 하나의 정규식 글(잡는 묶음 없음). 판단은 머리 설명을 본다."""
    parts = phrase.split()
    body = r'\s*'.join(map(re.escape, parts))
    # 짧은 말: 따로 적은 글 없이 is_case_sensitive가 참인 말(2자 이하이고 ASCII 글자가 있음)
    before, after = _SHORT if is_case_sensitive(phrase) else _LONG
    if parts[0][0] in _ASCII_ALNUM:
        body = f'(?<![{before}]){body}'
    elif len(phrase) == 1 and '가' <= phrase <= '힣':
        body = f'(?<![가-힣]){body}'
    if parts[-1][-1] in _ASCII_ALNUM:
        body = f'{body}(?![{after}])'
    return f'(?-i:{body})' if case_sensitive else f'(?:{body})'


def _prepare(text):
    """훑기 전 글: NFKC → WS 묶음을 한 칸으로 → 앞뒤 공백 지움."""
    return WS.sub(' ', unicodedata.normalize('NFKC', text)).strip()


def _compile(rows):
    """[(글, 대소문자 구분, 효과)] → (정규식, 효과 목록). 묶음 i(1부터)가 맞으면 효과 목록[i - 1]이다."""
    rows = sorted(rows, key=lambda row: (-len(row[0]), row[0]))
    pattern = '|'.join(f'({phrase_pattern(word, cs)})' for word, cs, _ in rows)
    return re.compile(pattern or _NEVER, re.I), [effect for _, _, effect in rows]


def _matches(compiled, text):
    """글에서 겹치지 않게 찾은 말의 (자리, 효과)(글 차례). 자리는 m.span()이다."""
    rx, effects = compiled
    return [(m.span(), effects[m.lastindex - 1]) for m in rx.finditer(text)]


def _add(out, item):
    if item not in out:
        out.append(item)


class Scanner:
    """정의(Defs)의 말로 줄 글을 훑는다. 훑기 정규식은 만들 때 한 번, any_of의 정규식은 words 튜플마다 한 번 만든다."""

    def __init__(self, defs):
        rows = defs.phrases()
        self._first = _compile([row for row in rows if row[2][0] != 'cap'])    # 기술·종류·갈래·뺄 말
        self._second = _compile([row for row in rows if row[2][0] == 'cap'])   # 능력 말
        self._any = {}

    def scan(self, text) -> Found:
        """줄 글에서 찾은 것. names·kinds·caps는 이름, branches는 (갈래, 카테고리)이고, 넷 다 처음 나온 차례이고 겹치지 않는다.
        caps에는 첫째 훑기에서 맞은 말의 자리 안에 다 든 능력 말이 없다. qsh·none·conflict는 그 뺄 말이 있었는가다."""
        text = _prepare(text)
        names, kinds, branches, caps, flags = [], [], [], [], set()
        first = _matches(self._first, text)
        for _, effect in first:
            what = effect[0]
            if what == 'name':
                _add(names, effect[1])
            elif what == 'kind':
                _add(kinds, effect[1])
            elif what == 'branch':
                _add(branches, effect[1:])
            else:                                  # qsh·none·conflict
                flags.add(what)
        for (start, end), effect in _matches(self._second, text):
            if not any(a <= start and end <= b for (a, b), _ in first):    # 첫째 말 안에 다 든 능력 말은 버린다
                _add(caps, effect[1])
        return Found(names, kinds, branches, caps, 'qsh' in flags, 'none' in flags, 'conflict' in flags)

    def any_of(self, words, text) -> bool:
        """words의 말 중 하나라도 줄 글에 있는가. scan과 같은 글 다듬기·같은 꼴이다(짧은 말은 대소문자를 가린다)."""
        key = tuple(words)
        rx = self._any.get(key)
        if rx is None:
            rx = self._any[key] = _compile([(w, is_case_sensitive(w), None) for w in key])[0]
        return rx.search(_prepare(text)) is not None
