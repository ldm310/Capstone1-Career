"""호출 전과 결과 게시 전, 같은 현행 공고·본인 분석·PDF인지 확인한다."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat

from detail_protocol import DetailError, UUID, digest, focus_digest, focus_rows


def read_regular(path):
    if path.parent.is_symlink():
        raise ValueError
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError
        return stream.read()


# PDF 추출기의 고정 skill과 공고 평가 카테고리. SQL은 L/D 양쪽에 속한다.
DOCUMENT_CATEGORIES = {
    'REST API': 'B', 'Java': 'L', 'Spring Boot': 'B', 'Node.js': 'B', 'PostgreSQL': 'D', 'Python': 'L',
    'Docker': 'O', 'LangGraph': 'A', 'LangChain': 'A', 'RAG': 'A', 'MCP': 'A', 'SQL': 'LD', 'PyTorch': 'A',
    'Airflow': 'E', 'Spark': 'E', 'AWS': 'O', 'Kubernetes': 'O',
}


def current_documents(path, subject, inputs):
    if not path.is_file() or any(Path(str(path) + s).is_symlink() for s in ('', '-wal', '-shm', '-journal')):
        return False
    # 한 SQLite 스냅샷에서 소유 PDF와 워크스페이스의 현행 run을 맞춘다. 경로·원문은 읽지 않는다.
    markers = ','.join('?' for _ in DOCUMENT_CATEGORIES)
    query = f"""
        SELECT d.id, json_extract(r.value,'$.id'),
               (SELECT json_group_array(json_extract(f.value,'$.skill')) FROM json_each(r.value,'$.findings') f
                 WHERE f.type='object' AND json_extract(f.value,'$.skill') IN ({markers}))
          FROM workspaces w, json_each(w.data,'$.runs') r
          JOIN documents d ON d.id=substr(json_extract(r.value,'$.sourceId'),10) AND d.user_id=w.user_id
         WHERE w.user_id=? AND d.mime='application/pdf' AND r.type='object'
           AND json_extract(r.value,'$.sourceId')='document:'||d.id
           AND json_type(r.value,'$.findings')='array'
           AND (json_type(r.value,'$.simulated') IS NULL OR json_type(r.value,'$.simulated')='false')
           AND EXISTS (SELECT 1 FROM json_each(w.data,'$.documents') m
                        WHERE m.type='object' AND json_extract(m.value,'$.id')=d.id)
         ORDER BY r.key
    """
    docs, refs, claims = set(), set(), set()
    with closing(sqlite3.connect(path.absolute().as_uri() + '?mode=ro', uri=True, timeout=3)) as db:
        for doc, run, skills_json in db.execute(query, (*DOCUMENT_CATEGORIES, subject)):
            if doc in docs or not all(isinstance(x, str) and UUID.fullmatch(x) for x in (doc, run)):
                continue
            docs.add(doc)
            skills = json.loads(skills_json)
            if skills:
                refs.add((doc, run))
            for skill in skills:
                label = 'Apache Airflow' if skill == 'Airflow' else skill
                claims.update((category, label) for category in DOCUMENT_CATEGORIES[skill])
    expected_refs = {(d['documentId'], d['runId']) for d in inputs['documents']}
    expected_claims = {(row['category'], row['label']) for row in inputs['evidence'] if row['kind'] == 'document_claim'}
    return refs == expected_refs and claims == expected_claims


def current_context(root, job, inputs, get_focus):
    focus = focus_rows(get_focus(job['job_id']))
    if not focus or focus_digest(focus) != job['focus_hash']:
        raise DetailError('stale')
    try:
        subject_key = job['subject_key']
        filename = subject_key + '.json'
        raw = read_regular(root / 'profiles' / filename)
        if hashlib.sha256(raw).hexdigest() != inputs['profileSha']:
            raise ValueError
        profile = json.loads(raw)
        subject = profile['subjectId']
        if (not isinstance(subject, str) or not subject or not isinstance(profile['namespace'], str)
                or digest(profile['namespace'] + ':' + subject)[:32] != subject_key
                or profile['schema'] != 'lv-stat-profile/2' or profile['jobId'] != inputs['profileId']
                or profile['analyzedAt'] != inputs['analyzedAt']):
            raise ValueError
        try:
            removal = json.loads(read_regular(root / 'deleted' / filename))
            if removal['profileId'] == profile['jobId']:
                raise ValueError
        except FileNotFoundError:
            pass
        if not current_documents(root.parent / 'career.sqlite', subject, inputs):
            raise ValueError
    except (KeyError, TypeError, ValueError, OSError, sqlite3.Error, RecursionError):
        raise DetailError('stale') from None
    return focus
