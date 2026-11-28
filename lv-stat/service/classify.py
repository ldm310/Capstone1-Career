"""lv-stat 2판: 규칙으로 공고 줄 분류. 팀 요건 자료·정의 파일·줄 글 훑기로 줄 기록(C2)의 칸을 정한다. 2026-11-28.

- 칸은 status reason categories names kinds branches aiTool source다(C2 줄 기록에서 schema·lineKey·mapVersion·cause·attempts·
  mappedAt을 뺀 것).
  - names는 (이름, 카테고리)마다 한 칸 {name, kind, category, relation}이다. 이름마다 자기 categories ∩ 줄 카테고리에 칸을 두고,
    언어는 줄의 모든 카테고리에 칸을 둔다(줄 규칙 5: 언어도 이름이다). kinds는 {kind, category}, branches는 {branch, category}다.
    ai_tool 종류는 칸을 두지 않고 aiTool 참으로 대신한다(줄 규칙 7).
  - relation은 팀 관계다(RELATION. 그 밖의 값과 팀 관계가 없는 이름은 none). 같은 이름에 관계가 둘이면 example이 이기고,
    아니면 먼저 들어온 관계를 둔다.
  - 카테고리가 하나라도 있으면 mapped다. 없으면 qsh 신호가 있으면 excluded/qsh, none 신호가 있으면 excluded/none, 둘 다 없으면
    undecided다. mapped가 아니면 categories·names·kinds·branches는 []이고 aiTool은 거짓이다.
  - 정렬: names는 (이름 casefold, CODES), kinds는 (종류, CODES), branches는 (BRANCHES, CODES) 차례다.
- 차례(Rules.decide):
  1. 팀 요건(requirements[]): 기술 이름은 정의로 정규화한다. 기술이 있으면 기술이 정하고, 능력의 갈래는 그 기술들에 갈래
     카테고리가 있을 때만 둔다. 기술이 없으면 능력의 몫(_apply)을 쓴다. 모르는 능력과 '기타'는 쓸 수 있는 팀 자료가 아니다
     (기술 이름만 쓴다).
  2. 줄 글 훑기(linescan): 이름·종류·갈래와 뺄 말 신호를 더한다. 자격증 말(conflict)도 none 신호다.
  3. 쓸 수 있는 팀 자료가 없는 줄만 줄 글에서 찾은 능력 말마다 능력의 몫을 쓴다.
- 능력의 몫: when에서 처음 맞는 줄이 있으면 그 줄의 apply·qsh를, 없으면 능력의 apply·qsh를 쓴다. apply가 비고 qsh도 아니면
  none 신호다. ask인 when 줄의 몫은 대체 답이다(부록 A 5·20·48번: 화면 말 → F).
- LLM에 보낼 줄(Decision.ask): ① 아무것도 정하지 못한 줄(undecided) ② 화면 말 때문에 B·F를 고르지 못한 능력 ③ 자격증 말과
  카테고리가 같이 있는 줄. ②·③의 칸은 규칙의 가장 나은 답(대체 답)이라 LLM을 쓸 수 없으면 그것을 쓴다(A9).
- Decision.unknown은 정의에 없는 팀 기술 이름과 팀 능력 이름의 수다.
- from_llm은 LLM 결과 하나를 같은 칸으로 바꾼다(source llm). 그 몫에 카테고리가 있으면 규칙이 찾은 이름(확실하다)을 그 관계와
  함께 앞에 둔다. 그래서 같은 이름은 팀 관계를 지킨다.
- RULES_VERSION은 규칙이나 LLM 지시문이 바뀌면 올린다. 줄 기록의 mapVersion은 map_version(defs)다.
- 줄 글은 어디에도 남기지 않는다. 표준 라이브러리만 쓴다.
"""
import collections
from dataclasses import dataclass, field

import linescan
from defs import BRANCHES, CODES

RULES_VERSION = '2026-11-28.1'
RELATION = {'예시': 'example', '택1': 'choose', '모두': 'all', '능력만': 'none'}
OTHER_CAP = '기타'

Decision = collections.namedtuple('Decision', 'fields ask unknown')

_CODE_ORDER = {c: i for i, c in enumerate(CODES)}
_BRANCH_ORDER = {b: i for i, b in enumerate(BRANCHES)}


def map_version(defs) -> str:
    """줄 기록의 mapVersion: '<정의 판>/<규칙 판>'."""
    return f'{defs.dict_version}/{RULES_VERSION}'


@dataclass
class Parts:
    """줄 하나의 몫. names는 이름 → 관계, kinds·branches는 (종류, 카테고리)·(갈래, 카테고리) 짝이다."""
    categories: set = field(default_factory=set)
    names: dict = field(default_factory=dict)
    kinds: set = field(default_factory=set)
    branches: set = field(default_factory=set)
    ai: bool = False
    qsh: bool = False
    none: bool = False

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


def finish(parts, defs, source) -> dict:
    """몫을 줄 칸(status reason categories names kinds branches aiTool source)으로 만든다. 판단은 머리 설명을 본다."""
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
    cats = set(parts.categories) | {c for _, c in parts.kinds} | {c for _, c in parts.branches}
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
    fields.update(
        status='mapped',
        categories=sorted(cats, key=_CODE_ORDER.__getitem__),
        names=sorted(names, key=lambda x: (x['name'].casefold(), _CODE_ORDER[x['category']])),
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
            if cap is None or cap['name'] == OTHER_CAP:      # 쓸 수 있는 팀 자료가 아니다: 기술 이름만 쓴다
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
            for name in f.caps:
                hit, hit_ask = self._apply(self.defs.capabilities[name], text, kinds=True)
                (fallback if hit_ask else p).merge_in(hit)
                ask |= hit_ask
        fields = finish(p.merge(fallback), self.defs, 'team' if team else 'rule')
        ask = ask or fields['status'] == 'undecided' or (f.conflict and bool(fields['categories']))
        return Decision(fields, ask, unknown)

    def _apply(self, cap, text, kinds):
        """능력 하나의 (몫, ask). when에서 처음 맞는 줄이 있으면 그 줄의 apply·qsh를, 없으면 능력의 apply·qsh를 쓴다. ask는 맞은
        줄이 ask일 때 참이고, 그때 몫은 대체 답이다."""
        row = next((w for w in cap['when'] if self.scanner.any_of(w['words'], text)), None)
        src = row or cap
        return self._share(cap, src['apply'], src['qsh'], kinds), bool(row and row['ask'])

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
    """LLM 결과 하나(A7 스키마의 결과 항목)를 줄 칸으로 바꾼다. (칸, 정의에 없는 이름 수)를 돌려준다.

    categories는 CODES 안의 것, names는 정의의 정규 이름(없으면 센다), kinds는 카테고리가 있는 종류, branches는 정의에 있는 짝만
    쓴다. exclude가 qsh·none이면 그 신호이고, no인데 쓸 것이 아무것도 없으면 none 신호다. 그 몫에 카테고리가 있으면
    rule_fields(규칙이 낸 칸)의 이름을 그 관계와 함께 앞에 둔다."""
    share, unknown = Parts(), 0
    share.categories = {c for c in result['categories'] if c in CODES}
    for name in result['names']:
        n = defs.canonical(name)
        if n:
            share.add_names((n,), 'none')
        else:
            unknown += 1
    share.kinds = kind_pairs(defs, result['kinds'])
    share.branches = {(b['branch'], b['category']) for b in result['branches']
                      if defs.branch_row(b['branch'], b['category'])}
    share.ai = bool(result['aiTool'])
    share.qsh = result['exclude'] == 'qsh'
    share.none = result['exclude'] == 'none' or (
        result['exclude'] == 'no'
        and not (share.categories or share.names or share.kinds or share.branches or share.ai))
    fields = finish(share, defs, 'llm')
    if rule_fields and fields['categories']:
        rule = Parts()
        for cell in rule_fields['names']:
            rule.add_names((cell['name'],), cell['relation'])
        fields = finish(rule.merge(share), defs, 'llm')
    return fields, unknown
