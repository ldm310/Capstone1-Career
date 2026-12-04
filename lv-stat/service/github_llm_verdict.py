"""검증된 GitHub 판정을 같은 작업의 고정된 전체·부분집합 근거에 다시 결속한다."""
from collections import Counter

import review_evidence as ev
from review_contract import validate_link


VERDICTS = 'github-llm-verdicts.json'


def identity(item):
    key = ev._unit_key(item)
    return ev._digest(key) if key else None


def anchors(item):
    units = {u['factId']: {k: v for k, v in u.items() if k != 'factId'} for u in item['localUnits']}
    return {fid: ev._digest([anchor, units.get(fid)]) for fid, anchor in ev._anchor_map(item).items()}


def freeze(item, choice, request_id):
    """순번·가상 사람 번호가 달라져도 같은 작성자, Git 객체, 로컬 단위를 검증할 수 있게 한다."""
    ids = anchors(item)
    selected = [ids[f] for f in choice['localFactIds']]
    semantic = ev._replace_anchors(choice['semantic'], ids)
    return dict(variableId=choice['variableId'], optionId=choice['optionId'], verdict=choice['verdict'],
                anchors=selected, semantic=semantic, fullContext=ev._digest(item['context']),
                decisionId='llm-' + ev._digest([request_id, selected, semantic, choice['verdict']]))


def _restore(item, record):
    ids = {anchor: fid for fid, anchor in anchors(item).items()}
    selected = [ids[a] for a in record['anchors']]
    cat = ev._catalog()
    cmd = dict(action='link', requestId=item['jobId'], jobId=item['jobId'], memberId=item['memberId'],
               expectedItemRevision=item['itemRevision'], expectedRuleRevision=0, itemId=item['itemId'],
               catalogRevision=cat['catalogRevision'], variableId=record['variableId'], optionId=record['optionId'],
               verdict=record['verdict'], selectedFactIds=selected, semantic=ev._replace_anchors(record['semantic'], ids))
    return dict(source='llm', decisionId=record['decisionId'], revision=1, verdict=cmd['verdict'],
                variableId=cmd['variableId'], optionId=cmd['optionId'], semantic=validate_link(item, cmd, cat),
                localFactIds=selected, localUnits=[u for u in item['localUnits'] if u['factId'] in selected])


def unique_items(items):
    keys = [identity(i) for i in items]
    counts = Counter(keys)
    tids = Counter(i['targetId'] for i in items)
    return {key: item for key, item in zip(keys, items)
            if key and counts[key] == 1 and tids[item['targetId']] == 1}


def bind_models(items, records, full_items=None):
    """호출 없이 현재 범위의 단위만 복원한다. 가상 사람은 유일한 전체 관측도 함께 요구한다."""
    accepted = {}
    if not records:
        return accepted
    current = unique_items(items)
    originals = current if full_items is None else unique_items(full_items)
    for key in current.keys() & originals.keys() & records.keys():
        item, original, record = current[key], originals[key], records[key]
        if (not isinstance(record, dict) or original['context']['analysisScope'] != 'full'
                or ev._digest(original['context']) != record.get('fullContext')
                or full_items is not None and item['context']['analysisScope'] != 'subset'):
            continue
        try:
            choice = _restore(item, record)
        except (ValueError, KeyError, TypeError):
            continue
        if full_items is not None:
            choice['fullItemId'] = original['itemId']
        accepted[item['targetId']] = choice
    return accepted
