"""lv-stat 2판: 규칙으로 공고 줄 분류. 팀 요건 자료·정의 파일·줄 글 훑기로 줄 기록(C2)의 칸을 정한다. 2026-11-28.

- 칸은 status reason categories names kinds branches aiTool source다(C2 줄 기록에서 schema·lineKey·mapVersion·cause·attempts·
  mappedAt을 뺀 것).
  - names는 (이름, 카테고리)마다 한 칸 {name, kind, category, relation}이다. 이름마다 자기 categories ∩ 줄 카테고리에 칸을 두고,
    언어는 줄의 모든 카테고리에 칸을 둔다(줄 규칙 5: 언어도 이름이다). kinds는 {kind, category}, branches는 {branch, category}다.
    ai_tool 종류는 칸을 두지 않고 aiTool 참으로 대신한다(줄 규칙 7).
  - 정의에 없는 이름은 그 글 대신 예약 이름 UNKNOWN_NAME의 칸이 된다(줄 글은 남기지 않는다). 팀 기술이면 능력이 줄 글로 정한
    apply ∩ CODES의 카테고리마다 (능력의 종류, 없으면 other; 팀 관계)다. 그 apply는 처음 맞는 when 줄이 ask가 아니면 그 줄의 것
    (보안 일반·약한 인증 말 → 칸 없음, 부록 A 8번. 강한 인증 말이 있으면 능력의 것)이고, 아니면(ask 줄이거나 맞는 줄이 없으면)
    능력의 것이다. LLM이 낸 이름이면 LLM이 명시한 카테고리마다 (other; all)이다(카테고리마다 남은 규칙 예약 칸이 대신한다). 같은 칸은
    한 번만 둔다. 예약 이름은 정의에서 찾지 않고, 칸의 카테고리만 줄 카테고리에 더한다.
    웹(C4 줄 규칙 2)에서는 byTech·detectable에 없는 이름이라 그 칸의 값이 「모름」이다(example이면 종류 값도 후보다). 그래서 그
    카테고리는 카테고리 LV 전체(줄 규칙 5)로 점수를 내지 않는다.
  - relation은 팀 관계다(RELATION. 그 밖의 값과 팀 관계가 없는 이름은 none). 같은 이름에 관계가 둘이면 example이 이기고,
    아니면 먼저 들어온 관계를 둔다.
  - 카테고리가 하나라도 있으면 mapped다. 없으면 qsh 신호가 있으면 excluded/qsh, none 신호가 있으면 excluded/none, 둘 다 없으면
    undecided다. mapped가 아니면 categories·names·kinds·branches는 []이고 aiTool은 거짓이다.
  - 정렬: names는 (이름 casefold, CODES, 종류, RELATIONS), kinds는 (종류, CODES), branches는 (BRANCHES, CODES) 차례다. names의 뒤
    두 키는 한 (이름, 카테고리)에 칸이 여럿일 수 있는 예약 이름만 가른다.
- 차례(Rules.decide):
  1. 팀 요건(requirements[]): 기술 이름은 정의로 정규화한다. 정의에 없는 기술은 Decision.unknown으로 세고 예약 칸을 둔다.
     기술이 있으면 기술이 정하고, 능력의 갈래는 그 기술들에 갈래 카테고리가 있을 때만 둔다. 이때도 능력의 ask when 줄(화면 말)이
     맞으면 그 줄의 몫을 더하고 묻는다(부록 A 5·20·48번. ask가 아닌 when 줄은 보지 않는다). 기술이 없으면 능력의 몫(_apply)을
     쓴다. 모르는 능력과 '기타'는 쓸 수 있는 팀 자료가 아니다(기술 이름만 쓴다).
  2. 줄 글 훑기(linescan): 이름·종류·갈래와 뺄 말 신호를 더한다. 자격증 말(conflict)도 none 신호다.
  3. 쓸 수 있는 팀 자료가 없는 줄만 줄 글에서 찾은 능력 말마다 능력의 몫을 쓴다. ④에 해당하면 능력 말이 없어도 보안·인증
     능력을 쓴다.
- 능력의 몫: when에서 처음 맞는 줄이 있으면 그 줄의 apply·qsh를, 없으면 능력의 apply·qsh를 쓴다. apply가 비고 qsh도 아니면
  none 신호다. ask인 when 줄의 몫은 대체 답이다(부록 A 5·20·48번: 화면 말 → F). 다만 보안·인증 능력의 보안 일반 줄(ask 아님,
  apply 빔, qsh)이 맞았는데 줄에 강한 인증 말도 있으면 능력의 몫(B)을 대체 답으로 두고 묻는다(④). 약한 인증 말만 있으면 보안
  일반 줄이 맞는지와 관계없이 qsh를 대체 답으로 두고 묻는다.
- LLM에 보낼 줄(Decision.ask): ① 아무것도 정하지 못한 줄(undecided) ② 화면 말 때문에 B·F를 고르지 못한 능력(기술이 정한
  요건도) ③ 자격증 말과 카테고리가 같이 있는 줄 ④ 보안 일반 말과 강한 인증 말이 같이 있거나 약한 인증 말만 있는 보안·인증 줄
  (설계 3장: 다른 카테고리가 같이 있으면 그것으로 낸다) ⑤ 능력의 예약 칸을 둘 수 없는 정의에 없는
  팀 기술이 있는 줄(모르는 능력·'기타'·apply ∩ CODES가 빈 능력. 보안 일반 줄로 뺀 것은 아니다). ②~⑤의 칸은 규칙의 가장 나은
  답(대체 답)이라 LLM을 쓸 수 없으면 그것을 쓴다(A9). 기술이 정한 ②의 대체 답은 기술의 답에 when 줄의 답을 더한 것이다(화면
  말이면 B + F). ④의 대체 답은 강한 인증 말이면 B, 약한 인증 말이면 qsh다. ⑤의 대체 답은 규칙 답의 카테고리마다 예약 칸(능력의
  종류, 없으면 other; 팀 관계)을 더한 것이다. 웹은 그 카테고리의 값을 「모름」으로 낸다(아는 이름이 같이 있으면 그 값).
- Decision.unknown은 정의에 없는 팀 기술 이름과 팀 능력 이름의 수다.
- from_llm은 LLM 결과 하나를 같은 칸으로 바꾼다(source llm). exclude가 qsh·none이고 LLM 자신의 카테고리가 없으면 그 뺌이
  이긴다. 아니면 그 몫에 카테고리가 있을 때 규칙이 찾은 이름(확실하다)과 예약 칸 중 그 몫의 카테고리에 닿는 칸만 그 관계와 함께
  앞에 둔다(LLM 답을 쓰면 LLM이 정한다). 그래서 같은 이름은 팀 관계를 지키고, LLM이 버린 카테고리는 규칙 칸으로 돌아오지 않는다.
- RULES_VERSION은 규칙이나 LLM 지시문이 바뀌면 올린다. 줄 기록의 mapVersion은 map_version(defs)다.
- 줄 글은 어디에도 남기지 않는다. 표준 라이브러리만 쓴다.
"""
import collections
from dataclasses import dataclass, field

import linescan
from defs import BRANCHES, CODES, RELATIONS

RULES_VERSION = '2026-11-29.4'
RELATION = {'예시': 'example', '택1': 'choose', '모두': 'all', '능력만': 'none'}
OTHER_CAP = '기타'
UNKNOWN_NAME = '정의에 없는 이름'      # 정의에 없는 이름의 칸에 쓰는 예약 이름(정의의 이름·별칭이 아니다)
AUTH_CAP = '보안·인증'                 # 부록 A 8번: 인증·인가 뜻은 B, 보안 일반(when 줄)은 없음
STRONG_AUTH_WORDS = ('로그인', '인가', '회원 인증', '사용자 인증', '본인 인증', '인증 기능', '인증 처리', '인증 로직',
                     '인증 및 인가', '토큰 인증', '권한 부여', '권한 분리', '사용자 권한')
WEAK_AUTH_WORDS = ('인증', '권한')
_WEAK_AUTH_ROW = {'apply': (), 'qsh': True, 'ask': False}

Decision = collections.namedtuple('Decision', 'fields ask unknown')

_CODE_ORDER = {c: i for i, c in enumerate(CODES)}
_BRANCH_ORDER = {b: i for i, b in enumerate(BRANCHES)}
_RELATION_ORDER = {r: i for i, r in enumerate(RELATIONS)}


def map_version(defs) -> str:
    """줄 기록의 mapVersion: '<정의 판>/<규칙 판>'."""
    return f'{defs.dict_version}/{RULES_VERSION}'


@dataclass
class Parts:
    """줄 하나의 몫. names는 이름 → 관계, kinds·branches는 (종류, 카테고리)·(갈래, 카테고리) 짝, reserved는 예약 이름
    (UNKNOWN_NAME) 칸의 (종류, 카테고리, 관계)다."""
    categories: set = field(default_factory=set)
    names: dict = field(default_factory=dict)
    kinds: set = field(default_factory=set)
    branches: set = field(default_factory=set)
    ai: bool = False
    qsh: bool = False
    none: bool = False
    reserved: set = field(default_factory=set)

    def add_names(self, names, relation):
        """이름(정규 이름)을 더한다. 이미 있는 이름은 relation이 example일 때만 바꾼다."""
        for n in names:
            if n not in self.names or relation == 'example':
                self.names[n] = relation

    def merge_in(self, other):
        """other를 제자리에서 합친다."""
        self.categories |= other.categories
        for n, relation in other.names.items():
            self.add_names((n,), relation)
        self.kinds |= other.kinds
        self.branches |= other.branches
        self.ai |= other.ai
        self.qsh |= other.qsh
        self.none |= other.none
        self.reserved |= other.reserved

    def merge(self, other) -> 'Parts':
        """self와 other의 새 합집합. 둘 다 그대로 둔다."""
        out = Parts()
        out.merge_in(self)
        out.merge_in(other)
        return out


def kind_pairs(defs, kinds) -> set:
    """종류마다 그 종류의 categories와 지은 짝. 정의에 없거나 카테고리가 없는 종류는 짝이 없다. ai_tool 짝은 finish가 aiTool로
    바꾼다."""
    out = set()
    for k in kinds:
        row = defs.kinds.get(k)
        if row:
            out.update((k, c) for c in row['categories'])
    return out


def _general_security(row) -> bool:
    """보안 일반 when 줄인가: ask가 아니고, apply ∩ CODES가 비고, qsh다(부록 A 8번 '보안 일반은 없음')."""
    return bool(row) and not row['ask'] and row['qsh'] and not set(row['apply']) & set(CODES)


def _reserved(cap, row, relation) -> set:
    """정의에 없는 팀 기술의 예약 칸: 능력이 줄 글로 정한 apply ∩ CODES의 카테고리마다 (능력의 종류, 없으면 other; 카테고리; 팀
    관계). 그 apply는 줄 글로 쓰는 when 줄(row, Rules._line_row)이 ask가 아니면 그 줄의 것(보안 일반 → [], 칸 없음: 부록 A 8번)이고,
    아니면(ask 줄이거나 쓰는 줄이 없으면) 능력의 것이다. ask 줄(화면 말)은 대체 답만 더한다."""
    apply = row['apply'] if row and not row['ask'] else cap['apply']
    return {(cap['kind'] or 'other', c, relation) for c in apply if c in CODES}


def finish(parts, defs, source) -> dict:
    """몫을 줄 칸(status reason categories names kinds branches aiTool source)으로 만든다. 판단은 머리 설명을 본다.
    예약 이름(parts.reserved)은 정의에서 찾지 않고, 그 칸의 카테고리만 줄 카테고리에 더한다."""
    techs = defs.techs
    ai = (parts.ai or any(techs[n]['kind'] == 'ai_tool' for n in parts.names)
          or any(k == 'ai_tool' for k, _ in parts.kinds))
    qsh, none = parts.qsh, parts.none
    for n in parts.names:
        if not techs[n]['categories']:                # 카테고리가 없는 이름: qsh 기술이면 qsh, 아니면 none 신호
            if techs[n]['qsh']:
                qsh = True
            else:
                none = True
    cats = (set(parts.categories) | {c for _, c in parts.kinds} | {c for _, c in parts.branches}
            | {c for _, c, _ in parts.reserved})
    for n in parts.names:
        cats.update(techs[n]['categories'])
    if ai:
        cats.add('A')
    cats &= set(CODES)
    fields = {'status': 'undecided', 'reason': None, 'categories': [], 'names': [], 'kinds': [], 'branches': [],
              'aiTool': False, 'source': source}
    if not cats:
        if qsh:
            fields.update(status='excluded', reason='qsh')
        elif none:
            fields.update(status='excluded', reason='none')
        return fields
    names = [{'name': n, 'kind': techs[n]['kind'], 'category': c, 'relation': relation}
             for n, relation in parts.names.items()
             for c in (cats if techs[n]['kind'] == 'language' else cats.intersection(techs[n]['categories']))]
    names += [{'name': UNKNOWN_NAME, 'kind': k, 'category': c, 'relation': relation}   # 칸의 카테고리는 위에서 cats에 넣었다
              for k, c, relation in parts.reserved]
    fields.update(
        status='mapped',
        categories=sorted(cats, key=_CODE_ORDER.__getitem__),
        names=sorted(names, key=lambda x: (x['name'].casefold(), _CODE_ORDER[x['category']], x['kind'],
                                           _RELATION_ORDER[x['relation']])),
        kinds=sorted(({'kind': k, 'category': c} for k, c in parts.kinds if k != 'ai_tool'),
                     key=lambda x: (x['kind'], _CODE_ORDER[x['category']])),
        branches=sorted(({'branch': b, 'category': c} for b, c in parts.branches),
                        key=lambda x: (_BRANCH_ORDER[x['branch']], _CODE_ORDER[x['category']])),
        aiTool=ai)
    return fields


class Rules:
    """팀 요건 자료와 정의·줄 글 훑기로 줄을 정한다. scanner가 None이면 linescan.Scanner(defs)를 만든다."""

    def __init__(self, defs, scanner=None):
        self.defs = defs
        self.scanner = scanner if scanner is not None else linescan.Scanner(defs)

    def decide(self, text, requirements) -> Decision:
        """줄 글과 그 줄의 팀 요건(백엔드 상세의 requirements[]: {capabilityName, relation, otherName, techs: [{techName,
        writtenName}]})으로 Decision(fields, ask, unknown)을 낸다."""
        p, fallback, ask, unknown, team = Parts(), Parts(), False, 0, False
        orphans = set()                                       # 능력의 칸을 둘 수 없는 정의에 없는 팀 기술: (종류, 팀 관계)
        for req in requirements or ():
            cap = self.defs.capabilities.get(req.get('capabilityName'))
            relation = RELATION.get(req.get('relation'), 'none')
            names, unresolved = [], 0
            for t in req.get('techs') or ():
                n = self.defs.canonical(t.get('techName') or '') or self.defs.canonical(t.get('writtenName') or '')
                if n:
                    names.append(n)
                else:
                    unresolved += 1
            unknown += unresolved + (cap is None)
            usable = cap is not None and cap['name'] != OTHER_CAP   # 쓸 수 있는 팀 자료인가
            if unresolved:                                    # 정의에 없는 팀 기술: 능력의 종류와 능력이 줄 글로 정한 apply로 예약 칸
                row = self._line_row(cap, text)[0] if usable else None
                cells = _reserved(cap, row, relation) if usable else set()
                p.reserved |= cells
                if not cells and not _general_security(row):  # 칸을 둘 수 없다(보안 일반 뺌이 아님): 묻는다. 규칙만 쓸 때의 칸은 아래
                    ask = True
                    orphans.add(((cap['kind'] if usable else None) or 'other', relation))
            if not usable:                                    # 쓸 수 있는 팀 자료가 아니다: 기술 이름만 쓴다
                p.add_names(names, relation)
                continue
            team = True
            if names:                                         # 기술이 정한다. 능력의 갈래는 그 카테고리가 있을 때만
                p.add_names(names, relation)
                p.ai |= cap['aiTool']
                if cap['branch']:
                    row = self.defs.branch_default(cap['branch'])
                    if row['category'] in self.defs.categories_of(names):
                        p.branches.add((row['name'], row['category']))
                when = self._row(cap, text, ask_only=True)    # 화면 말: 기술이 정해도 묻고, 대체 답에 그 줄의 몫을 더한다
                if when:                                      # 종류 칸은 없다(기술이 정한 요건이라 kinds=False)
                    fallback.merge_in(self._share(cap, when['apply'], when['qsh'], kinds=False))
                    ask = True
                continue
            hit, hit_ask = self._apply(cap, text, kinds=not unresolved)
            (fallback if hit_ask else p).merge_in(hit)
            ask |= hit_ask
        f = self.scanner.scan(text)
        p.add_names(f.names, 'none')
        p.kinds |= kind_pairs(self.defs, f.kinds)
        p.branches |= set(f.branches)
        p.qsh |= f.qsh
        p.none |= f.none or f.conflict
        if not team:                                          # 팀 자료가 없는 줄만 줄 글의 능력 말을 쓴다
            caps = list(f.caps)
            auth = self.defs.capabilities.get(AUTH_CAP)
            if auth is not None and AUTH_CAP not in caps and self._line_row(auth, text)[1]:
                caps.append(AUTH_CAP)                         # 능력 말이 없어도 인증 뜻이 애매하면 보안·인증 줄로 묻는다
            for name in caps:
                hit, hit_ask = self._apply(self.defs.capabilities[name], text, kinds=True)
                (fallback if hit_ask else p).merge_in(hit)
                ask |= hit_ask
        merged, source = p.merge(fallback), 'team' if team else 'rule'
        fields = finish(merged, self.defs, source)
        if orphans and fields['categories']:                  # 규칙만 쓸 때: 줄의 카테고리마다 예약 칸(웹은 카테고리 LV 전체가 아니라 「모름」)
            merged.reserved |= {(kind, c, relation) for kind, relation in orphans for c in fields['categories']}
            fields = finish(merged, self.defs, source)
        ask = ask or fields['status'] == 'undecided' or (f.conflict and bool(fields['categories']))
        return Decision(fields, ask, unknown)

    def _apply(self, cap, text, kinds):
        """능력 하나의 (몫, ask). 줄 글로 쓰는 when 줄(_line_row)이 있으면 그 줄의 apply·qsh를, 없으면 능력의 apply·qsh를 쓴다. ask는
        그 줄이 ask이거나 인증 몫일 때 참이고, 그때 몫은 대체 답이다."""
        row, auth = self._line_row(cap, text)
        src = row or cap
        return self._share(cap, src['apply'], src['qsh'], kinds), auth or bool(row and row['ask'])

    def _row(self, cap, text, ask_only=False):
        """cap['when']에서 줄 글에 처음 맞는 줄. ask_only면 ask 줄만 본다. 없으면 None."""
        return next((w for w in cap['when'] if (w['ask'] or not ask_only) and self.scanner.any_of(w['words'], text)),
                    None)

    def _line_row(self, cap, text):
        """능력이 줄 글로 쓰는 when 줄과 인증 질의 여부. 보안 일반 줄에 강한 인증 말이 있으면 능력의 몫(B)을 쓰고 묻는다.
        약한 인증 말만 있으면 qsh를 쓰고 묻는다. 그 밖에는 처음 맞는 when 줄을 쓴다."""
        row = self._row(cap, text)
        if cap['name'] == AUTH_CAP:
            if self.scanner.any_of((*cap['words'], *STRONG_AUTH_WORDS), text):
                if _general_security(row):
                    return None, True
            elif self.scanner.any_of(WEAK_AUTH_WORDS, text):
                return _WEAK_AUTH_ROW, True
        return row, False

    def _share(self, cap, apply, qsh, kinds):
        """몫 만들기: categories = apply. kinds가 참이고 능력에 종류가 있으면 그 종류의 categories ∩ apply마다 종류 짝, 능력에 갈래가
        있으면 apply의 카테고리 중 정의에 그 갈래 줄이 있는 것마다 갈래 짝을 둔다. apply가 비고 qsh도 아니면 none 신호다."""
        part = Parts(categories=set(apply), ai=cap['aiTool'], qsh=qsh, none=not apply and not qsh)
        if kinds and cap['kind']:
            part.kinds = {(cap['kind'], c) for c in self.defs.kinds[cap['kind']]['categories'] if c in apply}
        if cap['branch']:
            part.branches = {(cap['branch'], c) for c in apply if self.defs.branch_row(cap['branch'], c)}
        return part


def from_llm(result, defs, rule_fields=None) -> tuple[dict, int]:
    """LLM 결과 하나(A7 스키마의 결과 항목)를 줄 칸으로 바꾼다. (칸, 정의에 없는 이름 수)를 돌려준다. 이름 수는 뺀 줄에서도
    센다.

    차례(앞의 것이 이긴다):
    1. exclude가 qsh·none이고 LLM 자신의 categories ∩ CODES가 비면 그 이유로 뺀다(설계 5.2: LLM이 '없음'이라 한 줄은
       excluded/none). names·kinds·branches·aiTool과 rule_fields의 이름이 있어도 칸은 모두 비고 aiTool은 거짓이다.
    2. 아니면 몫을 만든다. categories는 CODES 안의 것, names는 정의의 정규 이름, kinds는 카테고리가 있는 종류, branches는 정의에
       있는 짝만 쓴다. LLM이 카테고리를 냈으면 exclude가 qsh·none이어도 그 카테고리로 낸다. exclude가 no인데 쓸 것이 아무것도
       없으면 none 신호다.
    3. LLM 답을 쓰면 LLM이 정한다(Task 10 F4 판정): rule_fields(규칙이 낸 칸)의 이름 칸·예약 칸 중 그 몫의 카테고리(LLM
       카테고리와 LLM의 이름·종류·갈래·aiTool이 정한 것)에 닿는 칸만 쓴다. 이름은 칸 하나라도 닿으면 두고, 그 이름의 카테고리는
       finish가 정의대로 다 더한다(Redis → B + D). 그래서 화면 말 줄에 LLM이 F만 내면 규칙의 B 이름(REST API)은 B를 다시 넣지
       않는다.
    4. 정의에 없는 이름은 LLM이 명시한 카테고리마다 예약 칸(other; all)이 된다. 다만 3에서 남은 규칙의 예약 칸이 그 카테고리에
       있으면 그 칸(팀 능력의 종류·apply·팀 관계)이 대신한다.
    5. 그 몫에 카테고리가 있으면 3에서 남은 규칙의 이름과 예약 칸을 그 관계와 함께 앞에 둔다."""
    cats = {c for c in result['categories'] if c in CODES}
    share, unknown = Parts(categories=cats), 0
    for name in result['names']:
        n = defs.canonical(name)
        if n:
            share.add_names((n,), 'none')
        else:
            unknown += 1
    exclude = result['exclude']
    if exclude in ('qsh', 'none') and not cats:                  # 1. LLM의 뺌이 이긴다
        return finish(Parts(qsh=exclude == 'qsh', none=exclude == 'none'), defs, 'llm'), unknown
    share.kinds = kind_pairs(defs, result['kinds'])
    share.branches = {(b['branch'], b['category']) for b in result['branches']
                      if defs.branch_row(b['branch'], b['category'])}
    share.ai = bool(result['aiTool'])
    share.none = exclude == 'no' and not (share.categories or share.names or share.kinds or share.branches or share.ai)
    fields = finish(share, defs, 'llm')
    llm_cats = set(fields['categories'])
    rule = Parts()
    for cell in (rule_fields or {}).get('names', ()):
        if cell['category'] not in llm_cats:                     # 3. LLM이 정한다: LLM 몫의 카테고리 밖 규칙 칸은 버린다
            continue
        if cell['name'] == UNKNOWN_NAME:
            rule.reserved.add((cell['kind'], cell['category'], cell['relation']))
        else:
            rule.add_names((cell['name'],), cell['relation'])
    if unknown:                                                  # 4. 규칙의 예약 칸이 없는 카테고리마다 other·all
        covered = {c for _, c, _ in rule.reserved}
        share.reserved = {('other', c, 'all') for c in cats - covered}
    if share.reserved:
        fields = finish(share, defs, 'llm')
    if rule_fields and fields['categories']:                     # 5. 규칙이 찾은 이름은 확실하다
        fields = finish(rule.merge(share), defs, 'llm')
    return fields, unknown
