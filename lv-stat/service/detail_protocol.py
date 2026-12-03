"""공고 세부 평가 v1. 큐에는 검증된 수치와 열거형 결과만 남긴다."""
import hashlib
import json
import math
import re

VERSION = 'posting-detail/1'
MAX_PACKET_BYTES = 128 * 1024
GAPS = ('implementation', 'integration', 'scope', 'operation', 'verification', 'security',
        'data', 'insufficient_evidence')
KINDS = ('code_metric', 'code_check', 'technology', 'document_claim')
UUID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}')


class DetailError(ValueError):
    """발생 지점에서 정한 공개 상수 코드만 담는다."""


def compact(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':'))


def strict_json(raw):
    def unique(pairs):
        obj = {}
        for k, v in pairs:
            if k in obj:
                raise ValueError('duplicate_key')
            obj[k] = v
        return obj
    return json.loads(raw, object_pairs_hook=unique)


def digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def cache_key(subject, job, focus_hash, evidence_hash):
    return digest('\n'.join((VERSION, subject, job, focus_hash, evidence_hash)))


def valid_job(job):
    return (isinstance(job, str) and re.fullmatch(r'be:[1-9][0-9]{0,15}', job) is not None
            and int(job[3:]) <= 2**53 - 1)


def focus_rows(rows):
    if not isinstance(rows, list) or len(rows) > 3:
        raise DetailError('focus_unavailable')
    out, seen = [], set()
    for row in rows:
        if not isinstance(row, dict):
            raise DetailError('focus_unavailable')
        seq = row.get('seq')
        if (type(seq) is not int or not 1 <= seq <= 3 or seq in seen
                or any(not isinstance(row.get(k), str) or not row[k].strip() for k in ('focus', 'criterion'))):
            raise DetailError('focus_unavailable')
        seen.add(seq)
        out.append(dict(seq=seq, focus=row['focus'], criterion=row['criterion']))
    return sorted(out, key=lambda row: row['seq'])


def focus_digest(rows):
    return digest(compact([[r['seq'], r['focus'], r['criterion']] for r in focus_rows(rows)]))


def _number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def _matches(pattern, text):
    return isinstance(text, str) and re.fullmatch(pattern, text) is not None


def _safe_label(value):
    # 표시 이름·단위는 서버가 고정 정의에서 고른다. 문장 개행, URL 등은 추가로 막는다.
    return (isinstance(value, str) and bool(value) and value.strip() == value
            and value.isprintable() and '://' not in value and '@' not in value)


def packet(job):
    raw = job['packet_json']
    if not isinstance(raw, str):
        raise DetailError('invalid_input')
    if len(raw.encode('utf-8')) > MAX_PACKET_BYTES:
        raise DetailError('input_too_large')
    if (job['policy_version'] != VERSION or not _matches(r'[a-f0-9]{32}', job['subject_key'])
            or not valid_job(job['job_id']) or not _matches(r'[a-f0-9]{64}', job['focus_hash'])
            or digest(raw) != job['evidence_hash'] or job['cache_key'] != cache_key(
                job['subject_key'], job['job_id'], job['focus_hash'], job['evidence_hash'])):
        raise DetailError('invalid_input')
    try:
        obj = strict_json(raw)
        _check_packet(obj)
    except (KeyError, TypeError, ValueError, OverflowError, RecursionError):
        raise DetailError('invalid_input') from None
    return obj


def _check_packet(obj):
    if (not isinstance(obj, dict) or set(obj) != {'schema', 'profileId', 'profileSha', 'analyzedAt',
                                                 'availability', 'documents', 'evidence'}
            or obj['schema'] != 'posting-detail-input/1' or not _matches(UUID, obj['profileId'])
            or not _matches(r'[a-f0-9]{64}', obj['profileSha']) or not isinstance(obj['analyzedAt'], str)
            or obj['availability'] not in ('available', 'partial') or not isinstance(obj['documents'], list)
            or not isinstance(obj['evidence'], list) or not obj['evidence']):
        raise ValueError
    refs = set()
    for doc in obj['documents']:
        if (not isinstance(doc, dict) or set(doc) != {'documentId', 'runId'}
                or not all(_matches(UUID, v) for v in doc.values())):
            raise ValueError
        ref = (doc['documentId'], doc['runId'])
        if ref in refs:
            raise ValueError
        refs.add(ref)
    ids = set()
    for row in obj['evidence']:
        if (not isinstance(row, dict) or set(row) != {'id', 'kind', 'category', 'label', 'value', 'unit', 'level'}
                or not _matches(r'e[0-9]{4,}', row['id']) or row['id'] in ids or row['kind'] not in KINDS
                or row['category'] not in tuple('LOBEDFA') or not _safe_label(row['label'])
                or not _safe_label(row['unit']) or not _number(row['value'])
                or (row['level'] is not None and not (_number(row['level']) and row['level'] <= 5))
                or (row['kind'] == 'document_claim' and
                    (not refs or row['value'] != 1 or row['unit'] != '건' or row['level'] is not None))):
            raise ValueError
        ids.add(row['id'])
    if not any(row['kind'] != 'document_claim' for row in obj['evidence']):
        raise ValueError


def result(obj, focus, evidence):
    allowed = {e['id']: e['kind'] for e in evidence}
    if not isinstance(obj, dict) or set(obj) != {'items'} or not isinstance(obj['items'], list):
        raise DetailError('invalid_result')
    expected = {r['seq'] for r in focus}
    for row in obj['items']:
        if not isinstance(row, dict) or set(row) != {'seq', 'score', 'coverage', 'evidenceIds', 'gaps'}:
            raise DetailError('invalid_result')
        seq, score, coverage = row['seq'], row['score'], row['coverage']
        ids, gaps = row['evidenceIds'], row['gaps']
        if (type(seq) is not int or seq not in expected or type(score) is not int or not 0 <= score <= 100
                or coverage not in ('none', 'partial', 'full') or not isinstance(ids, list)
                or any(not isinstance(x, str) or x not in allowed for x in ids) or len(set(ids)) != len(ids)
                or not isinstance(gaps, list) or any(g not in GAPS for g in gaps)
                or (score > 0 and not ids) or (score == 100 and (coverage != 'full' or gaps))
                or (coverage == 'none') != (score == 0)
                or (coverage == 'full' and all(allowed[x] == 'document_claim' for x in ids))):
            raise DetailError('invalid_result')
        expected.remove(seq)
    if expected:
        raise DetailError('invalid_result')
    return {'items': sorted(obj['items'], key=lambda row: row['seq'])}
