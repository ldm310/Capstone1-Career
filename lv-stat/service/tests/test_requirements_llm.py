"""requirements-llm.lock(LLM 모듈의 꾸러미, 해시 고정) 모양 시험. 표준 라이브러리만 쓴다.

- 이 파일 이름은 test_llm으로 시작하지 않는다. 그래서 SDK가 없는 plain 3.10 실행(CI)에도 든다.
- lock은 uv pip compile이 만든다(손으로 고치지 않는다). 작업자 배포가 pip --require-hashes --only-binary=:all: --no-deps로
  설치하므로 하위 꾸러미까지 모두 '이름==판'과 sha256 해시가 있어야 한다. 해시가 wheel과 맞는지는 받아 보는 단계(계획 A11
  Step 4)가 본다. 이 시험은 네트워크를 쓰지 않는다.
"""
import os
import re
import shutil
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SERVICE = os.path.realpath(os.path.join(HERE, '..'))
LOCK = os.path.join(SERVICE, 'requirements-llm.lock')
IN = os.path.join(SERVICE, 'requirements-llm.in')

LINE = r'^[A-Za-z0-9][A-Za-z0-9._-]*==[0-9][^ ;]*( ; [^\\]+)?( --hash=sha256:[0-9a-f]{64})+$'
BAD = ('-e ', '--index-url', '--extra-index-url', '--find-links', '--trusted-host', '://', 'git+')


def logical_lines(path):
    """요구 줄 목록: 끝 '\\'로 이은 줄을 한 줄로 붙이고(조각마다 앞뒤 공백을 지우고 공백 하나로 잇는다), 주석(#로 시작)·빈 줄을
    뺀다."""
    with open(path, encoding='utf-8') as f:
        raw = f.read().splitlines()
    out, parts = [], []
    for line in raw:
        text = line.strip()
        if not parts and (not text or text.startswith('#')):
            continue
        cont = text.endswith('\\')
        parts.append(text[:-1].strip() if cont else text)
        if not cont:
            out.append(' '.join(p for p in parts if p))
            parts = []
    if parts:
        out.append(' '.join(p for p in parts if p))
    return out


def pep503(name):
    """꾸러미 이름의 정규형(PEP 503): '-_.'가 이어진 곳을 '-' 하나로, 소문자로."""
    return re.sub(r'[-_.]+', '-', name).lower()


class LockShapeTest(unittest.TestCase):
    def test_lock_shape(self):
        reqs = logical_lines(LOCK)
        self.assertTrue(reqs)
        for r in reqs:
            self.assertRegex(r, LINE, r)
            for bad in BAD:
                self.assertNotIn(bad, r)
        names = [pep503(r.split('==')[0]) for r in reqs]
        self.assertEqual(len(names), len(set(names)))
        self.assertIn('httpx2', names)
        self.assertTrue(any(r.startswith('anthropic==1.') for r in reqs))

    def test_in_file(self):
        self.assertEqual(logical_lines(IN), ['anthropic>=1,<2'])

    def test_logical_lines(self):   # 이은 줄·주석·빈 줄·marker
        tmp = tempfile.mkdtemp(prefix='lv-lock-')
        self.addCleanup(shutil.rmtree, tmp, True)
        path = os.path.join(tmp, 'sample.lock')
        sample = ('# 머리 주석\n\nfoo==1.0 \\\n    --hash=sha256:' + 'a' * 64 + ' \\\n    --hash=sha256:' + 'b' * 64 +
                  '\n    # via bar\nbaz==2.0 ; python_full_version < \'3.11\' \\\n    --hash=sha256:' + 'c' * 64 + '\n')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(sample)
        self.assertEqual(logical_lines(path), [
            'foo==1.0 --hash=sha256:' + 'a' * 64 + ' --hash=sha256:' + 'b' * 64,
            "baz==2.0 ; python_full_version < '3.11' --hash=sha256:" + 'c' * 64])
        for r in logical_lines(path):
            self.assertRegex(r, LINE)
        self.assertEqual(pep503('Typing_Extensions'), 'typing-extensions')
        self.assertEqual(pep503('zope..interface'), 'zope-interface')


if __name__ == '__main__':
    unittest.main()
