"""deploy_worker.sh 시험: 가짜 HOME·가짜 sudo/systemctl 로만 돈다(실제 서비스·EC2·GitHub 는 안 건드림).

스크립트가 PATH 로 찾아 부르는 외부 명령(TRACED·STUBS)은 기록용 껍데기를 거친다. 껍데기는 인자를 argv.log 에
적고, 자기 환경에 시험용 비밀값(GitHub 토큰·Anthropic 키, SECRETS)이 있으면 ENV-LEAK 를 적은 뒤 진짜 명령(또는 가짜
동작)을 부른다. run_script 는 돌릴 때마다 비밀값이 출력·외부 명령의 인자·외부 명령의 환경에 없는지 본다. 목록에 없는
명령과 절대 경로로 부르는 명령(/usr/bin/printf 등)은 이 방법으로 보지 못한다.
가짜 journalctl·systemctl status 는 합성 작업자 로그를 내놓는다. 출력은 공개 CI 로그가 되므로 run_script 는
그 로그가 출력에 나오지 않는지도 본다.
가짜 systemctl 은 systemd 처럼 서비스 파일을 daemon-reload 때 읽고, restart 때 current 가 가리키는 판을 켠다.
그 판에 CRASH_LOOP 표시가 있으면 물을 때마다 active 라고 답하지만 NRestarts 가 는다(확인하는 사이 죽었다가 다시 켜짐).
LLM venv 시험은 합성 꾸러미(진짜 SDK 가 아닌 anthropic 0.0.1 의 wheel·sdist)를 만들어 그 폴더를 LV_PIP_FIND_LINKS 로
준다(pip 이 --no-index 로 그 폴더만 본다, 네트워크 없음). venv 는 PATH 의 진짜 python3 로 만드므로 그 python3 에
ensurepip 이 있어야 한다. python3 껍데기는 STUB_DIR/no-ensurepip 가 있으면 -m venv 를 python3-venv 가 없는 Ubuntu
처럼 실패시킨다.
"""
import base64
import hashlib
import io
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tarfile
import tempfile
import time
import unittest
import zipfile

SCRIPT = Path(__file__).resolve().parents[1] / 'deploy_worker.sh'
SVC = 'career-lv-worker-staging'
TOKEN = 'ghp_' + 'Fake0Token1Value2For3Tests4Only5xyz'   # 시험용 가짜 값
FAILED_TOKEN = 'ghp_' + 'Second0Fake1Token2' * 2        # 시험용 가짜 값(실패해 되돌린 배포가 가져온 토큰)
ROTATED_TOKEN = 'ghp_' + 'Third0Fake1Token3' * 2        # 시험용 가짜 값(바꾼 토큰)
# Anthropic 키도 시험용 가짜 값이다(비밀 스캐너가 진짜 키로 보지 않게 나눠 씀)
KEY = 'sk-ant-' + 'api03-' + 'Fake0Key1For2Tests3Only4xyz'
ROTATED_KEY = 'sk-ant-' + 'api03-' + 'Second0Fake1Key2' * 2   # 바꾼 키
SECRETS = (TOKEN, FAILED_TOKEN, ROTATED_TOKEN, KEY, ROTATED_KEY)
# 작업자 로그(journal)의 합성 예: 지난 작업자가 분석한 계정·레포 이름이 남는다. 공개 CI 로그에 옮기면 안 된다
WORKER_LOG_LOGIN = 'synthetic-login-q7z'
WORKER_LOG = (f'lv-worker[4242]: job 7f3c failed: {WORKER_LOG_LOGIN}/synthetic-repo-q7z\n'
              f'lv-worker[4242]: Traceback: work/7f3c/{WORKER_LOG_LOGIN}/synthetic-repo-q7z/README.md\n')
FAKE_GIT_VERSION = '2.99.0.synthetic'   # 가짜 git 이 알려 주는 판
PATH0 = os.environ['PATH']
BASH = shutil.which('bash', path=PATH0)
GIT = shutil.which('git', path=PATH0)
# 기록용 껍데기를 씌울 외부 명령: 스크립트가 쓰는 것과, 고치다가 토큰을 인자로 넘기기 쉬운 것
TRACED = ('awk', 'basename', 'bash', 'cat', 'chmod', 'cmp', 'cp', 'curl', 'cut', 'date', 'dd', 'df', 'dirname',
          'env', 'expr', 'find', 'free', 'grep', 'head', 'id', 'install', 'ln', 'ls', 'mkdir', 'mktemp', 'mv',
          'printf', 'python3', 'readlink', 'realpath', 'rm', 'sed', 'seq', 'sh', 'sort', 'stat', 'tail', 'tee',
          'timeout', 'touch', 'tr', 'wc', 'xargs')


def traced(name):
    """기록 줄(sh). 찾을 비밀값(SECRETS)은 needles 파일에서 읽는다(이 프로세스의 인자·환경에 올리지 않음)."""
    return ('#!/bin/sh\n'
            f'printf "%s\\n" "{name} $*" >> "$STUB_DIR/argv.log"\n'
            'exported=$(export -p)\n'
            'while IFS= read -r needle; do\n'
            f'  case "$exported" in *"$needle"*) printf "%s\\n" "ENV-LEAK {name}" >> "$STUB_DIR/argv.log" ;; esac\n'
            'done < "$STUB_DIR/needles"\n')


STUBS = {
    'sudo': '[ "$1" = -n ] && shift\nexec "$@"\n',
    'systemctl': 'flag=no; [ -n "${LV_GITHUB_TOKEN+x}" ] && flag=yes\n'
                 'echo "$* token-env=$flag" >> "$STUB_DIR/systemctl.log"\n'
                 # NRestarts: systemd 가 서비스를 스스로 다시 켠 횟수
                 'n=0; [ -f "$STUB_DIR/nrestarts" ] && read -r n < "$STUB_DIR/nrestarts"\n'
                 'case "$1" in\n'
                 # 계속 죽는 판: 물을 때마다 active 지만, 지난번 물은 뒤로 죽었다가 한 번 더 다시 켜져 있다
                 '  is-active) loop=no; [ -f "$STUB_DIR/crash-loop" ] && read -r loop < "$STUB_DIR/crash-loop"\n'
                 '    [ "$loop" = yes ] && echo $((n + 1)) > "$STUB_DIR/nrestarts"\n'
                 '    [ "$(cat "$STUB_DIR/active")" = yes ] && exit 0; exit 3 ;;\n'
                 # show -p … --value 은 NRestarts 숫자, 그 밖은 멈춘 서비스의 상태 줄
                 '  show) case " $* " in *" --value "*) echo "$n" ;;\n'
                 '    *) printf "ActiveState=failed\\nSubState=failed\\nResult=exit-code\\nExecMainStatus=1\\nNRestarts=%s\\n" "$n" ;; esac ;;\n'
                 # 진짜 systemctl status 처럼 -n 0 이 아니면 작업자 로그 끝부분도 보여 준다
                 '  status) case " $* " in *" -n 0 "*|*" -n0 "*|*" --lines=0 "*) ;; *) cat "$STUB_DIR/journal" ;; esac ;;\n'
                 # systemd 처럼: 서비스 파일은 daemon-reload 때 읽고, restart 는 그때 읽어 둔 설정으로 켠다
                 f'  daemon-reload) mm=none; u="$LV_UNIT_DIR/{SVC}.service"\n'
                 '    if [ -f "$u" ]; then while IFS= read -r l; do case "$l" in MemoryMax=*) mm=$l ;; esac; done < "$u"; fi\n'
                 '    echo "$mm" > "$STUB_DIR/loaded" ;;\n'
                 '  restart) mm=none; [ -f "$STUB_DIR/loaded" ] && read -r mm < "$STUB_DIR/loaded"\n'
                 '    echo "$mm" >> "$STUB_DIR/restarts.log"\n'
                 # ExecStart 처럼 current 가 가리키는 판을 켠다. 그 판이 계속 죽는 판(CRASH_LOOP)인지 적어 둔다
                 '    loop=no; [ -f "$HOME/lv-stat/staging/current/service/CRASH_LOOP" ] && loop=yes\n'
                 '    echo "$loop" > "$STUB_DIR/crash-loop" ;;\n'
                 'esac\nexit 0\n',
    'journalctl': 'cat "$STUB_DIR/journal"\n',
    'sleep': 'exit 0\n',
    'git': f'[ "$1" = --version ] && {{ echo "git version {FAKE_GIT_VERSION}"; exit 0; }}\n'
           + (f'exec "{GIT}" "$@"\n' if GIT else 'exit 127\n'),
}
# python3 껍데기에만 넣는 줄: 표시가 있으면 python3 [-I] -m venv 가 ensurepip 이 없는 서버(Ubuntu 에 python3-venv 없음)처럼 실패한다
PY_NO_ENSUREPIP = ('case " $* " in *" -m venv "*) if [ -f "$STUB_DIR/no-ensurepip" ]; then echo "The virtual environment '
                   'was not created successfully because ensurepip is not available." >&2; exit 1; fi ;; esac\n')

# 가짜 작업자: 자체 점검이면 진짜처럼 결과(OK·실패 이유)는 stdout에, 로그는 stderr에 쓴다. 로그에 git 판을 넣어
# 스크립트가 stderr를 CI 로그에 옮기면 test_server_summary_leaves_out_git_version 이 잡게 한다.
# 자체 점검을 돌린 python3(sys.executable)와 그 python3 가 anthropic 을 불러오는지는 selfcheck-python.txt 에 적는다.
# 자체 점검의 환경에 토큰이 있는지는 selfcheck-env.txt, 키·LLM 스위치가 있는지는 selfcheck-key.txt 에 적는다
SELF_CHECK_LOG = f'INFO worker: 자체 점검(가짜): git version {FAKE_GIT_VERSION}'
FAKE_WORKER = f'''import os, sys
here = os.path.dirname(os.path.abspath(__file__))
if '--self-check' in sys.argv:
    data = sys.argv[sys.argv.index('--data-dir') + 1]
    os.makedirs(data, exist_ok=True)
    with open(os.path.join(data, 'selfcheck-env.txt'), 'w') as f:
        f.write('token-present' if 'LV_GITHUB_TOKEN' in os.environ else 'token-absent')
    with open(os.path.join(data, 'selfcheck-key.txt'), 'w') as f:
        f.write(('key-present' if ('ANTHROPIC_API_KEY' in os.environ or 'LV_ANTHROPIC_API_KEY' in os.environ) else 'key-absent')
                + (' llm-present' if 'LV_LLM_ENABLED' in os.environ else ' llm-absent'))
    try:
        import anthropic
        llm = 'anthropic yes'
    except ImportError:
        llm = 'anthropic no'
    with open(os.path.join(data, 'selfcheck-python.txt'), 'w') as f:
        f.write(sys.executable + '\\n' + llm + '\\n')
    sys.stderr.write({SELF_CHECK_LOG!r} + '\\n')
    if os.path.exists(os.path.join(here, 'FAIL_SELF_CHECK')):
        print('자체 점검 실패: 가짜 이유'); sys.exit(1)
    print('OK'); sys.exit(0)
'''


def sha(n):
    return f'{n:040x}'


def write_exe(path, body):
    path.write_text(body)
    path.chmod(0o755)


def build_package(folder, sdist=False, init=b'SYNTHETIC = True\n'):
    """합성 꾸러미 anthropic 0.0.1(진짜 SDK 아님)을 folder 에 만들고 그 파일의 sha256(16진수)을 돌려준다.
    wheel 은 py3-none-any(RECORD 에 파일마다 sha256, anthropic/__init__.py 는 init), sdist(sdist=True)는 PKG-INFO 만 든
    tar.gz 다."""
    folder.mkdir(parents=True, exist_ok=True)
    metadata = b'Metadata-Version: 2.1\nName: anthropic\nVersion: 0.0.1\nSummary: synthetic test package, not the SDK\n'
    if sdist:
        path = folder / 'anthropic-0.0.1.tar.gz'
        with tarfile.open(path, 'w:gz') as tar:
            info = tarfile.TarInfo('anthropic-0.0.1/PKG-INFO')
            info.size = len(metadata)
            tar.addfile(info, io.BytesIO(metadata))
    else:
        path = folder / 'anthropic-0.0.1-py3-none-any.whl'
        files = {'anthropic/__init__.py': init,
                 'anthropic-0.0.1.dist-info/METADATA': metadata,
                 'anthropic-0.0.1.dist-info/WHEEL': b'Wheel-Version: 1.0\nGenerator: lv-stat-tests\n'
                                                    b'Root-Is-Purelib: true\nTag: py3-none-any\n'}
        record = ''
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as whl:
            for name, data in files.items():
                whl.writestr(name, data)
                digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b'=').decode()
                record += f'{name},sha256={digest},{len(data)}\n'
            whl.writestr('anthropic-0.0.1.dist-info/RECORD', record + 'anthropic-0.0.1.dist-info/RECORD,,\n')
    return hashlib.sha256(path.read_bytes()).hexdigest()


def lock_line(digest):
    """requirements-llm.lock 의 해시 고정 줄(pip --require-hashes 꼴)"""
    return f'anthropic==0.0.1 \\\n    --hash=sha256:{digest}\n'


class DeployWorkerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 껍데기·가짜 명령은 한 번만 만든다(macOS 는 새 실행 파일을 처음 돌릴 때 느림). 기록은 시험마다 따로(STUB_DIR)
        cls.bin_temp = tempfile.TemporaryDirectory()
        cls.bin = Path(cls.bin_temp.name).resolve()
        for name in TRACED:
            real = shutil.which(name, path=PATH0)
            if real:   # 이 컴퓨터에 없는 명령(macOS 의 free·timeout 등)은 없는 그대로 둔다
                write_exe(cls.bin / name, traced(name) + (PY_NO_ENSUREPIP if name == 'python3' else '')
                          + f'exec "{real}" "$@"\n')
        for name, body in STUBS.items():
            write_exe(cls.bin / name, traced(name) + body)

    @classmethod
    def tearDownClass(cls):
        cls.bin_temp.cleanup()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name).resolve()
        self.home, self.units, self.stub = root / 'home', root / 'units', root / 'stub'
        for d in (self.home, self.units, self.stub):
            d.mkdir()
        (self.stub / 'needles').write_text(''.join(s + '\n' for s in SECRETS))
        (self.stub / 'journal').write_text(WORKER_LOG)
        self.set_active(True)
        self.src = self.make_source(root / 'src')
        self.base = self.home / 'lv-stat' / 'staging'
        self.envfile = self.home / 'career-data-staging' / 'lv-worker.env'
        self.unit = self.units / f'{SVC}.service'

    def tearDown(self):
        self.temp.cleanup()

    def make_source(self, path, fail=False, crash_loop=False, lock=None):
        path.mkdir(parents=True)
        (path / 'worker.py').write_text(FAKE_WORKER, encoding='utf-8')
        (path / '__pycache__').mkdir()
        (path / '__pycache__' / 'junk.pyc').write_bytes(b'x')
        if fail:
            (path / 'FAIL_SELF_CHECK').write_text('1')
        if crash_loop:   # 자체 점검은 통과하지만, 켜 두면 계속 죽고 systemd 가 다시 켜는 판(가짜 systemctl 이 봄)
            (path / 'CRASH_LOOP').write_text('1')
        if lock is not None:   # 줄 분류 LLM 의 꾸러미 목록(A11 의 lock 자리). 배포가 이것으로 판의 venv 를 만든다
            (path / 'requirements-llm.lock').write_text(lock, encoding='utf-8')
        return path

    def set_active(self, active):
        (self.stub / 'active').write_text('yes' if active else 'no')

    def read_stub(self, name):
        p = self.stub / name
        return p.read_text() if p.exists() else ''

    def log(self):
        return self.read_stub('systemctl.log')

    def loaded_at_restart(self):
        """restart 할 때마다 systemd(가짜)가 읽어 두었던 서비스 설정의 MemoryMax 줄"""
        return self.read_stub('restarts.log').splitlines()

    def exec_line(self):
        """서비스 파일의 ExecStart= 줄"""
        return next(l for l in self.unit.read_text().splitlines() if l.startswith('ExecStart='))

    def selfcheck_python(self):
        """(자체 점검을 돌린 python3 의 sys.executable, 'anthropic yes' 또는 'anthropic no')"""
        return tuple((self.home / 'career-data-staging/lv-stat/selfcheck-python.txt').read_text(encoding='utf-8').splitlines())

    def llm_venv_lines(self, r):
        """CI 로그(stdout)의 LLM venv 줄(D8 이 grep 으로 읽는다): 배포마다 정확히 하나"""
        return [l for l in r.stdout.splitlines() if 'LLM venv' in l]

    def holders(self, secret):
        """HOME 아래에서 그 값을 담은 파일(링크 제외)"""
        return [p for p in self.home.rglob('*') if p.is_file() and not p.is_symlink() and secret.encode() in p.read_bytes()]

    def env_text(self, token=None, key=None, llm='off', rest=''):
        """작업자 환경 파일의 기대 글: 토큰·키(있을 때만), LLM 스위치(늘), 그 밖의 줄."""
        return ((f'LV_GITHUB_TOKEN={token}\n' if token else '') + (f'ANTHROPIC_API_KEY={key}\n' if key else '')
                + f'LV_LLM_ENABLED={llm}\n' + rest)

    def run_script(self, commit, src=None, token=None, key=None, llm=None, shell_env=None, **extra):
        """token·key·llm: 배포 잡이 주는 LV_GITHUB_TOKEN·LV_ANTHROPIC_API_KEY·LV_LLM_ENABLED(None 이면 주지 않음).
        이 프로세스가 물려받은 같은 이름(과 작업자가 읽는 ANTHROPIC_API_KEY)은 지운다.
        shell_env: 부르는 쪽이 export 한 것처럼 자식 환경에 더할 이름·값. 스크립트의 셸 변수와 같은 이름(token 등)을
        주려고 따로 둔다(token= 은 이미 LV_GITHUB_TOKEN 값을 주는 인자 이름이다)."""
        env = {k: v for k, v in os.environ.items()
               if k not in ('LV_GITHUB_TOKEN', 'ANTHROPIC_API_KEY', 'LV_ANTHROPIC_API_KEY', 'LV_LLM_ENABLED',
                            'LV_DETAIL_ENABLED', 'LV_DETAIL_BUDGET_USD', 'LV_GITHUB_LLM_ENABLED', 'LV_GITHUB_LLM_BUDGET_USD',
                            'TARGET', 'DEPLOY_ENV', 'CAREER_ENV')}
        env.update(HOME=str(self.home), PATH=f'{self.bin}:{PATH0}', STUB_DIR=str(self.stub),
                   GITHUB_REF_NAME='develop', LV_UNIT_DIR=str(self.units), LV_CHECK_ROUNDS='2')
        if token is not None:
            env['LV_GITHUB_TOKEN'] = token
        if key is not None:
            env['LV_ANTHROPIC_API_KEY'] = key
        if llm is not None:
            env['LV_LLM_ENABLED'] = llm
        env.update(shell_env or {})
        env.update(extra)
        r = subprocess.run([BASH, str(SCRIPT), commit, str(src or self.src)], env=env,
                           capture_output=True, text=True, timeout=120)
        self.assert_nothing_leaks(r)
        return r

    def assert_nothing_leaks(self, r):
        """비밀값(토큰·키)은 셸 변수로만 든다: 출력·외부 명령의 인자·외부 명령의 환경 어디에도 없다.
        출력(CI 로그, 공개)에는 작업자 로그도 옮기지 않는다. 실패하면 걸린 줄만 보여 준다."""
        out, argv = (r.stdout + r.stderr).splitlines(), self.read_stub('argv.log').splitlines()
        self.assertEqual([l for l in out if any(s in l for s in SECRETS)], [], '토큰 값이 출력에 나옴')
        self.assertEqual([l for l in argv if any(s in l for s in SECRETS)], [], '토큰 값이 외부 명령의 인자에 나옴')
        self.assertEqual([l for l in argv if l.startswith('ENV-LEAK')], [], '토큰 값이 외부 명령의 환경에 나옴')
        self.assertEqual([l for l in out if WORKER_LOG_LOGIN in l], [], '작업자 로그가 CI 로그에 나옴')

    def current(self):
        link = self.base / 'current'
        return Path(os.path.realpath(link)).name if link.is_symlink() else None

    def switch_current(self, commit):
        """README '되돌리기' 처럼 손으로 current 를 그 판으로 바꾼다(ln -sfn … current.new && mv -Tf current.new current)"""
        new = self.base / 'current.new'
        os.symlink(self.base / 'releases' / commit, new)
        os.replace(new, self.base / 'current')

    def releases(self):
        return sorted(p.name for p in (self.base / 'releases').iterdir())

    def assert_untouched(self, result):
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertFalse((self.home / 'lv-stat').exists())
        self.assertFalse((self.home / 'career-data-staging').exists())
        self.assertEqual(list(self.units.iterdir()), [])
        self.assertEqual(self.log(), '')

    # --- 운영 거부 --------------------------------------------------------------
    def test_refuses_anything_but_develop(self):
        for ref in ('main', '', 'feature/lv-stat'):
            with self.subTest(ref=ref):
                self.assert_untouched(self.run_script(sha(1), GITHUB_REF_NAME=ref))

    def test_refuses_production_target_even_on_develop(self):
        for key in ('TARGET', 'DEPLOY_ENV', 'CAREER_ENV'):
            with self.subTest(key=key):
                self.assert_untouched(self.run_script(sha(1), **{key: 'production'}))

    def test_refuses_malformed_commit(self):
        self.assert_untouched(self.run_script('production'))
        self.assert_untouched(self.run_script('abc123'))

    # --- 작업자 환경 파일(토큰) ----------------------------------------------------
    def test_token_file_is_owner_only_and_value_never_printed_or_inherited(self):
        r = self.run_script(sha(1), token=f'  {TOKEN}\n')        # 출력·인자·자식 환경은 run_script 가 본다
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.envfile.read_text(), self.env_text(token=TOKEN))
        self.assertEqual(stat.S_IMODE(self.envfile.stat().st_mode), 0o600)
        self.assertNotIn('token-env=yes', self.log())             # sudo·systemctl 에 안 넘김
        self.assertEqual((self.home / 'career-data-staging/lv-stat/selfcheck-env.txt').read_text(), 'token-absent')
        self.assertEqual(self.holders(TOKEN), [self.envfile])     # 사본·임시 파일이 남지 않음
        self.assertNotIn(TOKEN, self.unit.read_text())

    def test_new_token_replaces_old_and_leaves_no_copy_of_old(self):
        self.assertEqual(self.run_script(sha(1), token=TOKEN).returncode, 0)
        r = self.run_script(sha(2), token=ROTATED_TOKEN)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.current(), sha(2))
        self.assertEqual(self.envfile.read_text(), self.env_text(token=ROTATED_TOKEN))
        self.assertEqual(stat.S_IMODE(self.envfile.stat().st_mode), 0o600)
        self.assertEqual(self.holders(ROTATED_TOKEN), [self.envfile])
        self.assertEqual(self.holders(TOKEN), [])                 # 옛 토큰의 사본(되돌리기용)도 남지 않음
        self.assertFalse((self.base / 'lv-worker.env.prev').exists())

    def test_empty_secret_keeps_existing_token_file(self):
        self.envfile.parent.mkdir(parents=True)
        self.envfile.write_text('LV_GITHUB_TOKEN=kept\n')
        self.envfile.chmod(0o644)
        r = self.run_script(sha(1), token='')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.envfile.read_text(), self.env_text(token='kept'))
        self.assertEqual(stat.S_IMODE(self.envfile.stat().st_mode), 0o600)

    def test_empty_secrets_without_a_file_write_only_the_llm_switch(self):   # 1판 test_empty_secret_without_file_creates_nothing 을 바꿈
        r = self.run_script(sha(1))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.envfile.read_text(), self.env_text())
        self.assertEqual(stat.S_IMODE(self.envfile.stat().st_mode), 0o600)
        self.assertIn(f'EnvironmentFile=-{self.envfile}', self.unit.read_text())

    def test_malformed_token_is_refused_without_echo(self):
        bad = 'ghp_bad value with spaces'
        r = self.run_script(sha(1), token=bad)
        self.assertEqual(r.returncode, 2)
        self.assertNotIn(bad, r.stdout + r.stderr)
        self.assertNotIn('bad value', r.stdout + r.stderr)
        self.assertFalse(self.envfile.exists())
        self.assertEqual(self.log(), '')

    def test_secret_shell_variable_is_not_exported_even_if_the_caller_exported_one_by_that_name(self):
        exported = {n: 'inherited-not-a-secret' for n in ('token', 'key', 't', 'k', 'old_t', 'old_k', 'rest', 'line')}
        r = self.run_script(sha(1), token=TOKEN, key=KEY, shell_env=exported)
        self.assertEqual(r.returncode, 0, r.stderr)                     # 자식 환경 검사는 run_script 가 한다
        self.assertEqual(self.envfile.read_text(), self.env_text(token=TOKEN, key=KEY))
        # Secret 이 빈 배포는 서버 파일의 값을 셸 변수(old_t·old_k·rest)로 읽는다: 그 값도 자식 환경에 없다
        other = f'LV_EXTRA_SECRET={ROTATED_KEY}\n'                     # 그 밖의 줄에 든 비밀(손으로 더한 줄)
        with self.envfile.open('a') as f:
            f.write(other)
        r = self.run_script(sha(2), shell_env=exported)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.envfile.read_text(), self.env_text(token=TOKEN, key=KEY, rest=other))

    def test_an_inherited_allexport_does_not_export_the_secrets(self):
        """부르는 쪽이 set -a 를 켜고 SHELLOPTS 를 export 했으면 bash 는 allexport 로 시작한다. 그래도 스크립트가 첫머리에서
        끄므로(set +a) 비밀을 담는 셸 변수가 자식 환경에 가지 않는다(자식 환경 검사는 run_script 가 한다)."""
        r = self.run_script(sha(1), token=TOKEN, key=KEY, shell_env={'SHELLOPTS': 'allexport'})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.envfile.read_text(), self.env_text(token=TOKEN, key=KEY))
        r = self.run_script(sha(2), shell_env={'SHELLOPTS': 'allexport'})   # 서버 파일에서 읽은 옛 값(old_t·old_k)도
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.envfile.read_text(), self.env_text(token=TOKEN, key=KEY))

    # --- 작업자 환경 파일(Anthropic 키·LLM 스위치) ----------------------------------------
    def test_anthropic_key_goes_to_the_worker_env_file_only(self):
        r = self.run_script(sha(1), token=TOKEN, key=f' {KEY}\n')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.envfile.read_text(), self.env_text(token=TOKEN, key=KEY))
        self.assertEqual(stat.S_IMODE(self.envfile.stat().st_mode), 0o600)
        self.assertEqual(self.holders(KEY), [self.envfile])
        self.assertNotIn(KEY, self.unit.read_text())
        self.assertEqual((self.home / 'career-data-staging/lv-stat/selfcheck-key.txt').read_text(), 'key-absent llm-absent')
        self.assertIn('GitHub 토큰 있음, Anthropic 키 있음)', r.stdout)
        self.assertIn('LLM 스위치: off', r.stdout.splitlines())

    def test_llm_switch_comes_from_the_variable_and_defaults_to_off(self):   # R2, R29
        for value, want in ((None, 'off'), ('', 'off'), ('off', 'off'), ('on', 'on')):
            with self.subTest(value=value):
                r = self.run_script(sha(1), token=TOKEN, key=KEY, llm=value)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(self.envfile.read_text(), self.env_text(token=TOKEN, key=KEY, llm=want))
                # 환경 파일을 썼든 그대로든 스위치 줄은 한 번(R29: 다시 돌린 배포가 변수 값을 받았는지 본다)
                self.assertEqual([l for l in r.stdout.splitlines() if l.startswith('LLM 스위치:')], [f'LLM 스위치: {want}'])
                self.assertNotIn('LV_LLM_ENABLED', self.unit.read_text())
                # 배포 입력(키·스위치)은 자체 점검(자식 python3)의 환경에 가지 않는다
                self.assertEqual((self.home / 'career-data-staging/lv-stat/selfcheck-key.txt').read_text(), 'key-absent llm-absent')

    def test_llm_switch_rejects_anything_but_on_or_off_without_changes(self):
        self.envfile.parent.mkdir(parents=True)
        self.envfile.write_text(self.env_text(token=TOKEN))
        for bad in ('yes', 'ON', 'true', ' on'):
            with self.subTest(bad=bad):
                r = self.run_script(sha(1), llm=bad)
                self.assertEqual(r.returncode, 2)
                self.assertIn('STAGING_LV_LLM 은 on 또는 off', r.stderr)
                self.assertEqual(self.envfile.read_text(), self.env_text(token=TOKEN))
                self.assertEqual(self.log(), '')

    def test_detail_config_is_independent_and_rolls_back_invalid_values(self):
        self.assertEqual(self.run_script(sha(1)).returncode, 0)
        unit = self.unit.read_text()
        self.assertIn('Environment=LV_DETAIL_ENABLED=off\n', unit)
        self.assertIn('Environment=LV_DETAIL_BUDGET_USD=0\n', unit)
        self.assertIn('Environment=LV_DETAIL_WEB_URL=http://127.0.0.1:3001\n', unit)
        for options in (dict(LV_DETAIL_ENABLED='typo'), dict(LV_DETAIL_BUDGET_USD='-1'),
                        dict(LV_DETAIL_BUDGET_USD='inf'), dict(LV_DETAIL_BUDGET_USD='0\nother')):
            self.assertEqual(self.run_script(sha(2), **options).returncode, 2)
            self.assertEqual(self.unit.read_text(), unit)
            self.assertEqual(self.current(), sha(1))
        old = self.envfile.read_text()
        self.envfile.write_text(old + 'LV_DETAIL_ENABLED=on\nLV_DETAIL_WEB_URL=http://example.invalid\n')
        self.assertEqual(self.run_script(sha(2), LV_DETAIL_BUDGET_USD='0.25').returncode, 0)
        self.assertEqual(self.envfile.read_text(), old)
        self.assertIn('Environment=LV_DETAIL_BUDGET_USD=0.25\n', self.unit.read_text())

    def test_detail_paid_config_requires_sdk_and_key_before_switching_release(self):
        self.assertEqual(self.run_script(sha(1)).returncode, 0)
        before = self.log()
        options = dict(LV_DETAIL_ENABLED='on', LV_DETAIL_BUDGET_USD='0.01')
        self.assertNotEqual(self.run_script(sha(2), key=KEY, **options).returncode, 0)
        self.assertEqual(self.current(), sha(1))
        self.assertEqual(self.log(), before)
        wheels = Path(self.temp.name).resolve() / 'wheels'
        src = self.make_source(Path(self.temp.name).resolve() / 'llm', lock=lock_line(build_package(wheels)))
        options['LV_PIP_FIND_LINKS'] = str(wheels)
        self.assertNotEqual(self.run_script(sha(3), src=src, **options).returncode, 0)
        self.assertEqual(self.current(), sha(1))
        self.assertEqual(self.log(), before)
        self.assertEqual(self.run_script(sha(3), src=src, key=KEY, **options).returncode, 0)
        self.assertIn('Environment=LV_DETAIL_ENABLED=on\n', self.unit.read_text())
        self.assertIn('LV_LLM_ENABLED=off\n', self.envfile.read_text())

    def test_github_llm_defaults_to_off_and_rejects_invalid_approval_before_restart(self):
        r = self.run_script(sha(1), LV_DETAIL_BUDGET_USD='0.25')
        self.assertEqual(r.returncode, 0, r.stderr)
        unit = self.unit.read_text()
        self.assertIn('Environment=LV_GITHUB_LLM_ENABLED=off\n', unit)
        self.assertIn('Environment=LV_GITHUB_LLM_BUDGET_USD=0\n', unit)
        before = self.log()
        for flag, amount in (('yes', '1'), ('on', ''), ('on', '0.000'), ('off', '-2'),
                             ('on', 'NaN'), ('on', '1e2'), ('on', '1\nEXTRA=1')):
            with self.subTest(flag=flag, amount=amount):
                r = self.run_script(sha(2), LV_GITHUB_LLM_ENABLED=flag, LV_GITHUB_LLM_BUDGET_USD=amount)
                self.assertEqual(r.returncode, 2)
                self.assertIn('GitHub 보충', r.stderr)
                self.assertEqual(self.log(), before)
                self.assertEqual(self.current(), sha(1))
                self.assertEqual(self.unit.read_text(), unit)

    def test_github_llm_needs_the_shared_sdk_key_and_fixed_model(self):
        self.assertEqual(self.run_script(sha(1)).returncode, 0)
        before = self.log()
        options = dict(LV_GITHUB_LLM_ENABLED='on', LV_GITHUB_LLM_BUDGET_USD='0.015')
        missing_sdk = self.run_script(sha(2), key=KEY, **options)
        self.assertEqual(missing_sdk.returncode, 2)
        self.assertIn('SDK', missing_sdk.stderr)
        wheels = Path(self.temp.name) / 'wheels'
        src = self.make_source(Path(self.temp.name) / 'llm', lock=lock_line(build_package(wheels)))
        model_file = src / 'github_llm_client.py'
        model_file.write_text("MODEL = 'synthetic-other-model'\n")
        options.update(src=src, LV_PIP_FIND_LINKS=str(wheels))
        wrong_model = self.run_script(sha(3), key=KEY, **options)
        self.assertEqual(wrong_model.returncode, 2)
        self.assertIn('모델', wrong_model.stderr)
        model_file.write_text("MODEL = 'claude-haiku-5-5'\n")
        missing_key = self.run_script(sha(4), **options)
        self.assertEqual(missing_key.returncode, 2)
        self.assertIn('키', missing_key.stderr)
        self.assertEqual(self.log(), before)
        self.assertEqual(self.current(), sha(1))

        self.envfile.write_text(self.env_text(key=KEY, rest='LV_GITHUB_LLM_ENABLED=off\nLV_GITHUB_LLM_BUDGET_USD=0\n'))
        r = self.run_script(sha(4), LV_DETAIL_BUDGET_USD='0.25', **options)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('GitHub 보충 on (claude-haiku-5-5)', r.stdout.splitlines())
        self.assertIn('Anthropic 키 있음', r.stdout)
        self.assertIn('LLM 스위치: off', r.stdout.splitlines())
        self.assertEqual(self.envfile.read_text(), self.env_text(key=KEY))
        unit = self.unit.read_text()
        for setting in ('LV_GITHUB_LLM_ENABLED=on', 'LV_GITHUB_LLM_BUDGET_USD=0.015',
                        'LV_DETAIL_ENABLED=off', 'LV_DETAIL_BUDGET_USD=0.25'):
            self.assertIn(f'Environment={setting}\n', unit)
        lvdata = self.home / 'career-data-staging/lv-stat'
        self.assertTrue(self.exec_line().endswith(f'--data-dir {lvdata}'))
        ledger_dir = lvdata / 'github-llm'
        self.assertEqual(stat.S_IMODE(ledger_dir.stat().st_mode), 0o700)
        marker = ledger_dir / 'synthetic-reservation'
        marker.write_text('held')
        r = self.run_script(sha(5))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('GitHub 보충 off', r.stdout.splitlines())
        self.assertEqual(marker.read_text(), 'held')

    def test_an_empty_secret_keeps_that_line_from_the_server_file(self):
        self.envfile.parent.mkdir(parents=True)
        self.envfile.write_text(f'LV_GITHUB_TOKEN={TOKEN}\nANTHROPIC_API_KEY={KEY}\nLV_LLM_ENABLED=on\nLV_EXTRA=1\n')
        # 키 Secret 이 빔: 서버 키 그대로. 스위치는 변수(없음 → off)가 서버 값(on)을 덮는다
        self.assertEqual(self.run_script(sha(1), token=ROTATED_TOKEN).returncode, 0)
        self.assertEqual(self.envfile.read_text(), self.env_text(token=ROTATED_TOKEN, key=KEY, rest='LV_EXTRA=1\n'))
        self.assertEqual(self.run_script(sha(2), key=ROTATED_KEY, llm='on').returncode, 0)   # 토큰 Secret 이 빔: 서버 토큰 그대로
        self.assertEqual(self.envfile.read_text(),
                         self.env_text(token=ROTATED_TOKEN, key=ROTATED_KEY, llm='on', rest='LV_EXTRA=1\n'))
        self.assertEqual(self.holders(KEY), [])
        self.assertEqual(stat.S_IMODE(self.envfile.stat().st_mode), 0o600)

    def test_switch_on_without_a_key_warns_that_it_runs_rules_only(self):   # Review Focus 4(배포 쪽)
        r = self.run_script(sha(1), token=TOKEN, llm='on')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.envfile.read_text(), self.env_text(token=TOKEN, llm='on'))
        self.assertIn('Anthropic 키 없음)', r.stdout)
        self.assertIn('LLM 스위치: on', r.stdout.splitlines())
        self.assertIn('::warning::LLM 스위치가 on 인데 Anthropic 키가 없습니다', r.stdout)

    def test_malformed_key_is_refused_without_echo(self):
        for bad in ('sk-ant-' + 'bad value with spaces', TOKEN):                 # 빈칸, GitHub 토큰을 잘못 넣음
            with self.subTest(bad=bad[:6]):
                r = self.run_script(sha(1), key=bad)
                self.assertEqual(r.returncode, 2)
                self.assertNotIn('bad value', r.stdout + r.stderr)
                self.assertIn('STAGING_LV_ANTHROPIC_API_KEY 형식이', r.stderr)
                self.assertFalse(self.envfile.exists())
                self.assertEqual(self.log(), '')

    def test_a_failed_deploy_puts_the_old_key_and_switch_back(self):
        self.assertEqual(self.run_script(sha(1), token=TOKEN, key=KEY).returncode, 0)
        self.set_active(False)
        r = self.run_script(sha(2), token=TOKEN, key=ROTATED_KEY, llm='on')
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.envfile.read_text(), self.env_text(token=TOKEN, key=KEY))   # 스위치도 옛 값(off)
        self.assertEqual(self.holders(ROTATED_KEY), [])
        self.assertNotIn('LLM 스위치:', r.stdout)                                       # 실패한 배포는 스위치 줄을 찍지 않는다(R29)

    # --- 데이터 폴더 --------------------------------------------------------------
    def test_data_folder_is_owner_only(self):
        lvdata = self.home / 'career-data-staging' / 'lv-stat'
        self.assertEqual(self.run_script(sha(1)).returncode, 0)
        self.assertEqual(stat.S_IMODE(lvdata.stat().st_mode), 0o700)
        lvdata.chmod(0o755)                                             # 1판 배포가 러너의 umask 로 만든 폴더
        self.assertEqual(self.run_script(sha(2)).returncode, 0)
        self.assertEqual(stat.S_IMODE(lvdata.stat().st_mode), 0o700)

    # --- 서비스 파일·멱등 ----------------------------------------------------------
    def test_unit_file_contents(self):
        r = self.run_script(sha(1))
        self.assertEqual(r.returncode, 0, r.stderr)
        text = self.unit.read_text()
        lines = text.splitlines()
        self.assertIn(f'User={subprocess.check_output(["id", "-un"], text=True).strip()}', lines)
        self.assertIn(f'WorkingDirectory={self.base}/current', lines)
        exec_line = self.exec_line()
        python = exec_line.split('=', 1)[1].split()[0]
        self.assertTrue(os.path.isabs(python), exec_line)
        self.assertTrue(exec_line.endswith(f'-I -u {self.base}/current/service/worker.py --data-dir {self.home}/career-data-staging/lv-stat'), exec_line)
        # OOMPolicy=continue: 메모리 한도(MemoryMax)로 자식(색인 등) 하나가 죽어도 유닛 전체를 멈추지 않는다(그 단계만 실패 메모)
        # SuccessExitStatus=143: systemctl stop 의 SIGTERM 에 작업자는 정리한 뒤 143 으로 끝난다. 성공으로 봐야 유닛이
        #   failed 가 아니라 inactive 로 남는다
        for want in ('Restart=on-failure', 'Nice=10', 'IOSchedulingClass=idle', 'CPUQuota=100%', 'MemoryHigh=400M',
                     'MemoryMax=512M', 'OOMPolicy=continue', 'SuccessExitStatus=143', f'EnvironmentFile=-{self.envfile}',
                     'Environment=LV_BACKEND_URL=http://127.0.0.1:18081'):
            self.assertIn(want, lines)
        # 메모리 한도 줄은 이 둘뿐이다(같은 이름이 또 있으면 systemd 는 뒤의 값을 쓴다)
        self.assertEqual([l for l in lines if l.startswith('Memory')], ['MemoryHigh=400M', 'MemoryMax=512M'])
        self.assertIn('「Claude 임시값」', text)
        self.assertEqual(self.current(), sha(1))
        self.assertFalse((self.base / 'releases' / sha(1) / 'service' / '__pycache__').exists())
        for call in ('daemon-reload', f'enable --quiet {SVC}', f'restart {SVC}'):
            self.assertIn(call, self.log())

    def test_same_commit_twice_changes_nothing_but_restarts(self):
        self.assertEqual(self.run_script(sha(1), token=TOKEN).returncode, 0)
        release = self.base / 'releases' / sha(1)
        release_inode = release.stat().st_ino
        os.utime(release / 'service' / 'worker.py', (1, 1))
        os.utime(self.unit, (1, 1))
        os.utime(self.envfile, (1, 1))
        self.envfile.chmod(0o644)                               # 손으로 권한을 바꾼 파일(내용은 같음)
        unit_before = self.unit.read_text()
        r = self.run_script(sha(1), token=TOKEN)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(release.stat().st_ino, release_inode)                      # 도는 판의 폴더를 지우고 새로 만들지 않음
        self.assertEqual((release / 'service' / 'worker.py').stat().st_mtime, 1)    # 판을 다시 복사하지 않음
        self.assertEqual(self.unit.stat().st_mtime, 1)          # 서비스 파일을 다시 쓰지 않음
        self.assertEqual(self.envfile.stat().st_mtime, 1)       # 같은 내용이면 파일을 다시 쓰지 않음
        self.assertEqual(stat.S_IMODE(self.envfile.stat().st_mode), 0o600)   # 권한은 소유자만으로 되돌림
        self.assertIn(f'작업자 환경 파일 그대로(같은 내용; GitHub 토큰 있음, Anthropic 키 없음): {self.envfile}', r.stdout.splitlines())
        self.assertEqual(self.unit.read_text(), unit_before)
        self.assertEqual(self.log().count(f'restart {SVC}'), 2)
        self.assertEqual(self.releases(), [sha(1)])
        self.assertEqual(self.current(), sha(1))

    # --- 되돌리기 ---------------------------------------------------------------
    def test_rolls_back_release_unit_and_token_when_new_release_is_not_active(self):
        self.assertEqual(self.run_script(sha(1), token=TOKEN).returncode, 0)
        old_unit = self.unit.read_text().replace('MemoryMax=512M', 'MemoryMax=999M')    # 옛 배포가 쓴 다른 설정
        self.unit.write_text(old_unit)
        self.set_active(False)
        r = self.run_script(sha(2), token=FAILED_TOKEN)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.current(), sha(1))
        self.assertEqual(self.unit.read_text(), old_unit)                    # 서비스 설정도 옛 것으로
        # restart 마다 systemd 가 읽어 둔 설정: 1판, 2판(새 설정), 되돌린 1판(옛 설정을 다시 읽은 뒤)
        self.assertEqual(self.loaded_at_restart(), ['MemoryMax=512M', 'MemoryMax=512M', 'MemoryMax=999M'])
        self.assertEqual(self.envfile.read_text(), self.env_text(token=TOKEN))
        self.assertEqual(stat.S_IMODE(self.envfile.stat().st_mode), 0o600)
        self.assertFalse((self.base / 'lv-worker.env.prev').exists())

    def test_rolls_back_when_new_release_restarts_between_checks(self):
        """물을 때마다 active 여도, 확인하는 사이 systemd 가 다시 켠 적(NRestarts 증가)이 있으면 실패로 보고 되돌린다."""
        self.assertEqual(self.run_script(sha(1), token=TOKEN).returncode, 0)   # 다시 켜지지 않는 판은 통과
        looping = self.make_source(Path(self.temp.name).resolve() / 'looping', crash_loop=True)
        r = self.run_script(sha(2), src=looping, token=FAILED_TOKEN)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertEqual(self.current(), sha(1))
        self.assertEqual(self.envfile.read_text(), self.env_text(token=TOKEN))

    def test_rollback_reports_systemd_state_not_worker_log(self):
        """CI 로그는 공개된다. 되돌릴 때는 systemd 가 알려 주는 상태만 남기고 작업자 로그(분석한 계정·레포)는 옮기지 않는다."""
        self.assertEqual(self.run_script(sha(1)).returncode, 0)
        self.set_active(False)
        r = self.run_script(sha(2))
        self.assertEqual(r.returncode, 1)
        self.assertNotIn(WORKER_LOG_LOGIN, r.stdout + r.stderr)
        for want in ('Result=exit-code', 'ExecMainStatus=1'):   # 왜 멈췄는지(종료 코드·메모리 초과 등)는 남긴다
            self.assertIn(want, r.stderr)

    def test_server_summary_leaves_out_git_version(self):
        """받은 레포를 여는 git 의 판은 공개 CI 로그에 남기지 않는다(그 판에 맞는 약점을 고르기 쉬움).
        가짜 git 의 판도, 자체 점검이 stderr(로그)에 쓴 git 판도 나오지 않는다. 자체 점검 결과(stdout 의 OK)는 남긴다."""
        r = self.run_script(sha(1))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn(FAKE_GIT_VERSION, r.stdout + r.stderr)
        self.assertIn('OK', r.stdout.splitlines())

    def test_self_check_log_stays_on_server_owner_only(self):
        """자체 점검의 stderr(로그)는 CI 로그 대신 서버 파일(판 폴더 위, 소유자만 읽음)에 남긴다. 배포마다 새로 쓴다."""
        log_file = self.base / 'self-check.log'
        log_file.parent.mkdir(parents=True)
        log_file.write_text('지난 배포의 로그\n')
        log_file.chmod(0o644)
        r = self.run_script(sha(1))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(log_file.read_text(encoding='utf-8'), SELF_CHECK_LOG + '\n')
        self.assertEqual(stat.S_IMODE(log_file.stat().st_mode), 0o600)
        log_file.unlink()
        self.assertEqual(self.run_script(sha(2)).returncode, 0)   # 없던 파일도 소유자만 읽게 만든다
        self.assertEqual(stat.S_IMODE(log_file.stat().st_mode), 0o600)
        self.assertEqual(log_file.read_text(encoding='utf-8'), SELF_CHECK_LOG + '\n')

    def test_first_deploy_failure_removes_service(self):
        self.set_active(False)
        r = self.run_script(sha(1), token=TOKEN)
        self.assertEqual(r.returncode, 1)
        self.assertFalse(self.unit.exists())
        self.assertIsNone(self.current())
        self.assertFalse(self.envfile.exists())                   # 새로 만든 작업자 환경 파일도 되돌림
        self.assertIn(f'stop {SVC}', self.log())
        self.assertIn(f'disable --quiet {SVC}', self.log())

    def test_self_check_failure_leaves_running_worker_alone(self):
        self.assertEqual(self.run_script(sha(1)).returncode, 0)
        (self.stub / 'systemctl.log').unlink()
        bad = self.make_source(Path(self.temp.name).resolve() / 'bad', fail=True)
        r = self.run_script(sha(2), src=bad, token=TOKEN)
        self.assertEqual(r.returncode, 1)
        self.assertIn('자체 점검 실패: 가짜 이유', r.stderr.splitlines())   # 실패 이유(stdout)는 CI 로그에
        self.assertNotIn(FAKE_GIT_VERSION, r.stdout + r.stderr)            # 로그(stderr)는 서버 파일에만
        self.assertEqual((self.base / 'self-check.log').read_text(encoding='utf-8'), SELF_CHECK_LOG + '\n')
        self.assertEqual(self.current(), sha(1))
        self.assertEqual(self.log(), '')
        self.assertEqual(self.envfile.read_text(), self.env_text())   # 첫 배포가 스위치만 썼고, 실패한 배포는 바꾸지 않음

    def test_keeps_five_most_recent_releases(self):
        t0 = time.time() - 10_000
        for n in range(1, 8):
            self.assertEqual(self.run_script(sha(n)).returncode, 0)
            marker = self.base / 'releases' / sha(n) / '.ready'
            os.utime(marker, (t0 + n, t0 + n))                    # 같은 초에 돌아도 순서가 정해지게
        self.assertEqual(self.releases(), [sha(n) for n in range(3, 8)])
        self.assertEqual(self.current(), sha(7))

    def test_prune_keeps_previous_release_even_when_it_is_the_oldest(self):
        """손으로 가장 오래된 판으로 되돌린 뒤 새로 배포해도, 그때까지 돌던 그 판(바로 전 판)은 지우지 않는다."""
        t0 = time.time() - 10_000
        for n in range(1, 6):
            self.assertEqual(self.run_script(sha(n)).returncode, 0)
            os.utime(self.base / 'releases' / sha(n) / '.ready', (t0 + n, t0 + n))
        self.switch_current(sha(1))
        self.assertEqual(self.run_script(sha(6)).returncode, 0)
        self.assertEqual(self.current(), sha(6))
        self.assertEqual(self.releases(), [sha(n) for n in range(1, 7)])   # 1판은 최근 순 여섯째(5개 밖)지만 바로 전 판이라 남김

    def test_prune_keeps_current_release_even_when_its_marker_looks_oldest(self):
        """시계가 뒤로 가 방금 배포한 판의 표시가 가장 오래돼 보여도, 지금 도는 판은 지우지 않는다."""
        ahead = time.time() + 10_000                                       # 앞서 가던 시계로 배포한 판들
        for n in range(1, 6):
            self.assertEqual(self.run_script(sha(n)).returncode, 0)
            os.utime(self.base / 'releases' / sha(n) / '.ready', (ahead + n, ahead + n))
        self.assertEqual(self.run_script(sha(6)).returncode, 0)
        self.assertEqual(self.current(), sha(6))
        self.assertEqual(self.releases(), [sha(n) for n in range(1, 7)])
        self.assertTrue((self.base / 'current' / 'service' / 'worker.py').is_file())   # 도는 판의 코드가 남아 있음

    def test_failed_release_does_not_take_a_slot(self):
        t0 = time.time() - 10_000
        for n in range(1, 6):
            self.assertEqual(self.run_script(sha(n)).returncode, 0)
            os.utime(self.base / 'releases' / sha(n) / '.ready', (t0 + n, t0 + n))
        self.set_active(False)
        self.assertEqual(self.run_script(sha(6)).returncode, 1)
        self.assertFalse((self.base / 'releases' / sha(6) / '.ready').exists())
        self.set_active(True)
        self.assertEqual(self.run_script(sha(7)).returncode, 0)
        self.assertEqual(self.releases(), [sha(n) for n in (2, 3, 4, 5, 7)])
        self.assertEqual(self.current(), sha(7))

    def test_self_check_failure_does_not_take_a_slot_and_the_commit_is_copied_again(self):
        self.assertEqual(self.run_script(sha(1)).returncode, 0)
        bad = self.make_source(Path(self.temp.name).resolve() / 'bad', fail=True)
        self.assertEqual(self.run_script(sha(2), src=bad).returncode, 1)
        self.assertFalse((self.base / 'releases' / sha(2) / '.ready').exists())
        self.assertEqual(self.run_script(sha(2)).returncode, 0)           # 같은 커밋을 다시: 새로 복사한다
        self.assertFalse((self.base / 'releases' / sha(2) / 'service' / 'FAIL_SELF_CHECK').exists())
        self.assertEqual(self.current(), sha(2))
        self.assertEqual(self.releases(), [sha(1), sha(2)])

    def test_self_check_failure_on_the_running_release_keeps_its_marker(self):
        """같은 커밋을 다시 배포했다가 자체 점검이 실패해도 도는 판의 표시는 지우지 않는다(지우면 다음 배포가 도는 판을 지우고 새로 복사)."""
        self.assertEqual(self.run_script(sha(1)).returncode, 0)
        release = self.base / 'releases' / sha(1)
        release_inode = release.stat().st_ino
        (release / 'service' / 'FAIL_SELF_CHECK').write_text('1')       # 도는 판의 자체 점검이 실패함(데이터 폴더를 못 쓰는 등)
        self.assertEqual(self.run_script(sha(1)).returncode, 1)
        self.assertTrue((release / '.ready').exists())
        (release / 'service' / 'FAIL_SELF_CHECK').unlink()
        self.assertEqual(self.run_script(sha(1)).returncode, 0)
        self.assertEqual(release.stat().st_ino, release_inode)           # 도는 판의 폴더를 지우고 새로 만들지 않음
        self.assertEqual(self.current(), sha(1))

    def test_rollback_of_the_same_commit_keeps_its_marker(self):
        """같은 커밋을 다시 배포했다가 되돌려도, 그 판은 되돌린 뒤에도 도는 판(바로 전 판)이라 표시를 지우지 않는다."""
        self.assertEqual(self.run_script(sha(1)).returncode, 0)
        release = self.base / 'releases' / sha(1)
        release_inode = release.stat().st_ino
        self.set_active(False)
        self.assertEqual(self.run_script(sha(1)).returncode, 1)
        self.assertTrue((release / '.ready').exists())
        self.set_active(True)
        self.assertEqual(self.run_script(sha(1)).returncode, 0)
        self.assertEqual(release.stat().st_ino, release_inode)           # 도는 판의 폴더를 지우고 새로 만들지 않음
        self.assertEqual(self.current(), sha(1))

    # --- LLM venv(줄 분류 LLM 의 anthropic, 해시 고정) -------------------------------------------
    def test_llm_venv_is_built_from_the_lock_and_the_worker_runs_in_it(self):
        wheels = Path(self.temp.name).resolve() / 'wheels'
        src = self.make_source(Path(self.temp.name).resolve() / 'llm', lock=lock_line(build_package(wheels)))
        r = self.run_script(sha(1), src=src, LV_PIP_FIND_LINKS=str(wheels))
        self.assertEqual(r.returncode, 0, r.stderr)
        venv = self.base / 'releases' / sha(1) / 'venv'
        self.assertTrue((venv / '.lv-ready').is_file())
        got = subprocess.run([str(venv / 'bin/python3'), '-I', '-c', 'import anthropic; print(anthropic.SYNTHETIC)'],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(got.stdout.strip(), 'True', got.stderr)
        self.assertEqual(self.exec_line(), f'ExecStart={self.base}/current/venv/bin/python3 -I -u {self.base}/current/service/worker.py'
                                           f' --data-dir {self.home}/career-data-staging/lv-stat')
        self.assertEqual(self.selfcheck_python(), (str(venv / 'bin/python3'), 'anthropic yes'))
        self.assertIn('LLM venv: anthropic 0.0.1', r.stdout.splitlines())
        self.assertEqual(len(self.llm_venv_lines(r)), 1, r.stdout)
        log = self.base / 'venv-build.log'
        self.assertEqual(stat.S_IMODE(log.stat().st_mode), 0o600)
        self.assertNotIn('Successfully installed', r.stdout + r.stderr)       # pip 출력은 서버 파일에만
        self.assertIn('Successfully installed', log.read_text(encoding='utf-8'))

    def test_a_lock_whose_hash_does_not_match_leaves_no_venv_and_warns(self):   # Review Focus 4(배포 쪽)
        wheels = Path(self.temp.name).resolve() / 'wheels'
        build_package(wheels)
        src = self.make_source(Path(self.temp.name).resolve() / 'llm', lock=lock_line('0' * 64))
        r = self.run_script(sha(1), src=src, LV_PIP_FIND_LINKS=str(wheels))
        self.assertEqual(r.returncode, 0, r.stderr)                           # LLM 없이 규칙만으로 돈다
        self.assertFalse((self.base / 'releases' / sha(1) / 'venv').exists())
        self.assertNotIn('/venv/', self.exec_line())
        self.assertIn('::warning::LLM venv 를 만들지 못해 LLM 없이 돕니다(규칙만)', r.stdout)
        self.assertEqual(len(self.llm_venv_lines(r)), 1, r.stdout)
        self.assertNotIn('HASHES', r.stdout + r.stderr)
        self.assertIn('HASHES', (self.base / 'venv-build.log').read_text(encoding='utf-8'))

    def test_a_lock_line_without_a_hash_is_refused(self):
        """해시가 없는 lock 으로는 venv 를 만들지 않는다(--require-hashes).
        lock 에 해시가 하나라도 있으면 pip 이 스스로 해시 검사를 켜므로 위 시험은 이 깃발 없이도 지난다. 해시가 하나도 없는
        lock 은 이 깃발만 막는다."""
        wheels = Path(self.temp.name).resolve() / 'wheels'
        build_package(wheels)
        src = self.make_source(Path(self.temp.name).resolve() / 'llm', lock='anthropic==0.0.1\n')
        r = self.run_script(sha(1), src=src, LV_PIP_FIND_LINKS=str(wheels))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.base / 'releases' / sha(1) / 'venv').exists())
        self.assertNotIn('/venv/', self.exec_line())
        self.assertIn('::warning::LLM venv 를 만들지 못해 LLM 없이 돕니다(규칙만)', r.stdout)

    def test_an_sdist_is_never_installed(self):          # --only-binary=:all:: 설치 중에 꾸러미 코드가 돌지 않게
        sdists = Path(self.temp.name).resolve() / 'sdists'
        src = self.make_source(Path(self.temp.name).resolve() / 'llm', lock=lock_line(build_package(sdists, sdist=True)))
        r = self.run_script(sha(1), src=src, LV_PIP_FIND_LINKS=str(sdists))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.base / 'releases' / sha(1) / 'venv').exists())
        self.assertIn('::warning::LLM venv 를 만들지 못해', r.stdout)
        # pip 은 sdist 를 후보로도 보지 않는다. 이 깃발이 없으면 sdist 를 풀어 만들어 보려 하고(이 합성 sdist 는 그래도 실패),
        # 그때 기록에는 이 줄 대신 'Processing …tar.gz' 가 남는다
        self.assertIn('No matching distribution found for anthropic', (self.base / 'venv-build.log').read_text(encoding='utf-8'))

    def test_a_venv_whose_anthropic_does_not_import_is_not_used(self):
        """--no-deps 라 lock 에서 의존 꾸러미가 빠져도 pip 은 설치에 성공한다. 그런 venv 는 import 확인에서 걸러 쓰지 않는다."""
        wheels = Path(self.temp.name).resolve() / 'wheels'
        digest = build_package(wheels, init=b'import synthetic_dependency_missing_from_the_lock\n')
        src = self.make_source(Path(self.temp.name).resolve() / 'llm', lock=lock_line(digest))
        r = self.run_script(sha(1), src=src, LV_PIP_FIND_LINKS=str(wheels))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.base / 'releases' / sha(1) / 'venv').exists())
        self.assertNotIn('/venv/', self.exec_line())
        self.assertIn('::warning::LLM venv 를 만들지 못해 LLM 없이 돕니다(규칙만)', r.stdout)
        self.assertIn('synthetic_dependency_missing_from_the_lock', (self.base / 'venv-build.log').read_text(encoding='utf-8'))

    def test_without_ensurepip_on_the_server_it_warns_and_runs_on_system_python(self):
        (self.stub / 'no-ensurepip').write_text('1')
        wheels = Path(self.temp.name).resolve() / 'wheels'
        src = self.make_source(Path(self.temp.name).resolve() / 'llm', lock=lock_line(build_package(wheels)))
        r = self.run_script(sha(1), src=src, LV_PIP_FIND_LINKS=str(wheels))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('python3-venv', r.stdout)
        self.assertIn('ensurepip', (self.base / 'venv-build.log').read_text(encoding='utf-8'))
        self.assertNotIn('/venv/', self.exec_line())
        self.assertNotIn('/venv/', self.selfcheck_python()[0])

    def test_the_same_commit_reuses_its_venv_and_retries_one_that_failed(self):
        root = Path(self.temp.name).resolve()
        wheels, empty = root / 'wheels', root / 'empty'
        empty.mkdir()
        src = self.make_source(root / 'llm', lock=lock_line(build_package(wheels)))
        self.assertEqual(self.run_script(sha(1), src=src, LV_PIP_FIND_LINKS=str(empty)).returncode, 0)    # 받을 꾸러미 없음
        self.assertNotIn('/venv/', self.exec_line())
        self.assertEqual(self.run_script(sha(1), src=src, LV_PIP_FIND_LINKS=str(wheels)).returncode, 0)   # 같은 커밋: 다시 만듦
        ready = self.base / 'releases' / sha(1) / 'venv' / '.lv-ready'
        self.assertTrue(ready.is_file())
        self.assertIn('/current/venv/bin/python3 ', self.exec_line())
        # 기록은 만들 때마다 새로 쓴다: 앞서 실패한 만들기의 까닭이 남지 않는다
        self.assertNotIn('No matching distribution', (self.base / 'venv-build.log').read_text(encoding='utf-8'))
        os.utime(ready, (1, 1))
        r = self.run_script(sha(1), src=src, LV_PIP_FIND_LINKS=str(empty))                                # 만든 venv를 그대로
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(ready.stat().st_mtime, 1)
        self.assertIn('LLM venv: anthropic 0.0.1', r.stdout.splitlines())

    def test_every_python3_call_of_the_script_is_isolated(self):
        """스크립트가 PATH 의 python3 를 부르는 곳(서버 요약·venv 만들기·current 바꾸기·venv 없는 자체 점검)은 모두 -I 다:
        PYTHON* 환경 변수·사용자 site-packages·지금 폴더를 보지 않는다. venv 를 만드는 배포와 venv 없는 배포를 둘 다 본다."""
        wheels = Path(self.temp.name).resolve() / 'wheels'
        src = self.make_source(Path(self.temp.name).resolve() / 'llm', lock=lock_line(build_package(wheels)))
        self.assertEqual(self.run_script(sha(1), src=src, LV_PIP_FIND_LINKS=str(wheels)).returncode, 0)
        self.assertEqual(self.run_script(sha(2)).returncode, 0)                 # lock 없음: 시스템 python3 로 자체 점검
        calls = [l for l in self.read_stub('argv.log').splitlines() if l.startswith('python3 ')]
        self.assertTrue(any(' -m venv ' in l for l in calls), calls)
        self.assertTrue(any('--self-check' in l for l in calls), calls)
        self.assertEqual([l for l in calls if not l.startswith('python3 -I ')], [])

    def test_without_a_lock_there_is_no_venv(self):
        r = self.run_script(sha(1))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.base / 'releases' / sha(1) / 'venv').exists())
        self.assertIn('requirements-llm.lock 이 없어 LLM venv 없이 돕니다(규칙만)', r.stdout)
        self.assertEqual(len(self.llm_venv_lines(r)), 1, r.stdout)


if __name__ == '__main__':
    unittest.main()
