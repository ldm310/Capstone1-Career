"""CD·CI 워크플로 글 시험: LV 작업자 배포·시험이 언제 도는지 글로 본다(test_web_lv_switch.py 와 같은 방식).
배포 README 의 손으로 돌리는 명령(매핑만 돌리기·되돌리기)도 글로 읽어 작업자 유닛·순서와 맞는지 본다."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
CD, CI = ROOT / '.github/workflows/cd.yml', ROOT / '.github/workflows/ci.yml'
README, SCRIPT = ROOT / 'deploy/lv-stat/README.md', ROOT / 'deploy/lv-stat/deploy_worker.sh'
# 작업자 유닛의 자원 한도·보호 설정(이름). 손으로 돌리는 매핑(systemd-run)도 같은 값을 -p 로 받는다
UNIT_LIMITS = ('Nice', 'IOSchedulingClass', 'CPUQuota', 'MemoryHigh', 'MemoryMax', 'NoNewPrivileges', 'PrivateTmp',
               'ProtectSystem', 'UMask')


def diff_step(text):
    start = text.index('- id: diff')
    return text[start:text.index('\n\n', start)]


def outputs(step):
    """출력 이름 → 그 출력을 참으로 만드는 grep -qE '…' 패턴들(echo "<이름>=$v" 앞에 나온 것)."""
    found, pending = {}, []
    for line in step.splitlines():
        pending += re.findall(r"grep -qE '([^']+)'", line)
        m = re.search(r'echo "(\w+)=\$v"', line)
        if m:
            found[m.group(1)], pending = pending, []
    return found


def fallback(step):
    """비교할 커밋이 없을 때 쓰는 '모두 배포' 경로 목록(1판 갈래)."""
    return re.search(r"files=\$\(printf '([^']*)'\)", step).group(1).split('\\n')


def runs(patterns, files):
    return any(re.search(p, f) for p in patterns for f in files if f)


def section(text, heading):
    """마크다운 '## <heading>' 절의 글(다음 '## ' 앞까지)."""
    start = text.index(f'\n## {heading}\n')
    end = text.find('\n## ', start + 1)
    return text[start:end if end != -1 else len(text)]


def commands_in(text):
    """마크다운 글의 코드 울타리(```) 안의 줄만, 적힌 차례로."""
    return [l for i, part in enumerate(text.split('```')) if i % 2 for l in part.splitlines() if l.strip()]


def job_block(text, name):
    """'  <name>:' 잡의 글. 다음 잡 이름(두 칸 들여쓴 키) 앞에서 끊는다."""
    start = text.index(f'\n  {name}:')
    nxt = re.compile(r'\n  [\w-]+:').search(text, start + 1)
    return text[start:nxt.start() if nxt else len(text)]


PIP_FLAG = re.compile(r'--(isolated|no-input|disable-pip-version-check|require-hashes|only-binary=:all:|no-deps)(?=[\s\\]|$)')


def pip_flags(text):
    """pip 을 부르는 곳(-m pip 부터 -r 앞까지)의 플래그만. 주석이나 다른 줄에 적힌 플래그는 세지 않는다."""
    start = text.index('-m pip')
    return set(PIP_FLAG.findall(text[start:text.index('-r ', start)]))


def drop_flag(text, flag):
    """플래그를 주석이 아닌 첫 줄(pip 을 부르는 줄)에서만 지운 사본. 주석에 같은 플래그가 있어도 그대로 둔다."""
    lines = text.split('\n')
    i = next(i for i, l in enumerate(lines) if flag in l and not l.lstrip().startswith('#'))
    lines[i] = lines[i].replace(flag + ' ', '', 1)
    return '\n'.join(lines)


class WorkflowWiringTest(unittest.TestCase):
    def setUp(self):
        self.cd = CD.read_text(encoding='utf-8')
        self.step = diff_step(self.cd)
        self.out = outputs(self.step)

    def test_worker_redeploys_only_for_its_code_its_deploy_script_or_cd(self):
        lv = self.out['lv_worker']
        for path in ('lv-stat/service/worker.py', 'lv-stat/service/defs/techs.json', 'lv-stat/service/requirements-llm.lock',
                     'lv-stat/service/CONTRACT.md',          # R29: 문서만 바꾼 커밋으로도 새 작업자 배포를 부를 수 있다
                     'deploy/lv-stat/deploy_worker.sh', '.github/workflows/cd.yml'):
            self.assertTrue(runs(lv, [path]), path)
        for path in ('lv-stat/CLAUDE.md', 'lv-stat/docs/superpowers/plans/x.md', 'lv-stat/pipeline/extract.py',
                     'frontend/app/page.tsx', 'deploy/web/deploy.sh'):
            self.assertFalse(runs(lv, [path]), path)
        line = re.search(r'\n(\s*if [^\n]*)\n\s*echo "lv_worker=\$v"', self.step).group(1)
        self.assertIn('[ "$GITHUB_REF_NAME" = develop ]', line)

    def test_worker_deploy_job_has_time_to_build_the_venv(self):
        job = self.cd[self.cd.index('\n  staging-lv-worker:'):self.cd.index('\n  rds-migrate:')]
        self.assertIn('timeout-minutes: 15', job)

    def test_web_waits_for_worker_deploy_when_it_runs(self):
        job = self.cd[self.cd.index('\n  web:'):self.cd.index('\n  staging-lv-worker:')]
        self.assertIn('needs: [changes, staging-backend-build, staging-backend, staging-lv-worker]', job)
        self.assertIn("(needs.staging-lv-worker.result == 'success' || needs.staging-lv-worker.result == 'skipped')", job)

    def test_worker_deploy_gets_the_secrets_and_the_llm_variable_by_name_and_no_other_job_does(self):
        job = self.cd[self.cd.index('\n  staging-lv-worker:'):self.cd.index('\n  rds-migrate:')]
        self.assertIn('LV_GITHUB_TOKEN: ${{ secrets.STAGING_LV_GITHUB_TOKEN }}', job)
        self.assertIn('LV_ANTHROPIC_API_KEY: ${{ secrets.STAGING_LV_ANTHROPIC_API_KEY }}', job)
        self.assertIn('LV_LLM_ENABLED: ${{ vars.STAGING_LV_LLM }}', job)
        for name in ('STAGING_LV_ANTHROPIC_API_KEY', 'STAGING_LV_LLM'):
            self.assertEqual(self.cd.count(name), 1, name)
        self.assertIn("github.ref_name == 'develop'", job)
        self.assertNotIn('\n    name:', job)   # R29: 다시 돌리기는 잡 이름 staging-lv-worker 로 잡을 찾는다

    def test_only_the_staging_worker_receives_github_analysis_llm_configuration(self):
        job = job_block(self.cd, 'staging-lv-worker')
        for setting, variable in (('LV_GITHUB_LLM_ENABLED', 'STAGING_LV_GITHUB_LLM'),
                                  ('LV_GITHUB_LLM_BUDGET_USD', 'STAGING_LV_GITHUB_LLM_BUDGET_USD'),
                                  ('LV_DETAIL_ENABLED', 'STAGING_LV_DETAIL'),
                                  ('LV_DETAIL_BUDGET_USD', 'STAGING_LV_DETAIL_BUDGET_USD')):
            binding = f'{setting}: ${{{{ vars.{variable} }}}}'
            self.assertIn(binding, job)
            self.assertEqual(self.cd.count(f'vars.{variable} }}}}'), 1)

    def test_the_deploy_everything_list_still_deploys_every_part(self):
        every = fallback(self.step)
        for name in ('job_skill', 'web', 'staging_backend', 'lv_worker'):
            self.assertTrue(runs(self.out[name], every), name)

    def test_lv_stat_ci_runs_when_either_workflow_changes(self):
        lv = outputs(diff_step(CI.read_text(encoding='utf-8')))['lv_stat']
        for path in ('.github/workflows/cd.yml', '.github/workflows/ci.yml', 'deploy/lv-stat/tests/test_workflow_wiring.py',
                     'lv-stat/service/worker.py', 'deploy/web/deploy.sh'):
            self.assertTrue(runs(lv, [path]), path)

    def lv_stat_job(self):
        return job_block(CI.read_text(encoding='utf-8'), 'lv-stat')

    def test_lv_stat_job_text_stops_at_the_next_job(self):
        ci = CI.read_text(encoding='utf-8')
        later = ci + '\n  later-job:\n    runs-on: ubuntu-latest\n    timeout-minutes: 15\n'
        self.assertNotIn('later-job', job_block(later, 'lv-stat'))
        self.assertEqual(job_block(later, 'lv-stat'), job_block(ci, 'lv-stat'))
        self.assertEqual(self.lv_stat_job(), job_block(ci, 'lv-stat'))

    def test_lv_stat_ci_builds_the_llm_venv_from_the_lock_and_runs_llm_tests_strictly(self):
        job = self.lv_stat_job()
        self.assertIn("python-version: '3.10'", job)
        self.assertIn('run: python -m unittest discover -s lv-stat/service/tests -v', job)   # 표준 라이브러리만
        self.assertIn('-r lv-stat/service/requirements-llm.lock', job)
        self.assertIn("LV_REQUIRE_LLM: '1'", job)
        self.assertIn("-m unittest discover -s lv-stat/service/tests -p 'test_llm_*.py' -v", job)
        self.assertIn('set -o pipefail', job[job.index('LLM 모듈 시험'):])
        self.assertIn('timeout-minutes: 15', job)

    def test_llm_test_guard_fails_when_no_test_ran_or_any_was_skipped(self):   # R6
        step = self.lv_stat_job()[self.lv_stat_job().index('LLM 모듈 시험'):]
        guards = [l.strip() for l in step.splitlines() if l.strip().startswith(('grep -Eq', 'if grep -Eq'))]
        self.assertEqual(len(guards), 2, guards)
        for log, ok in (('Ran 0 tests in 0.000s\n\nOK\n', False), ('Ran 2 tests in 0.1s\n\nOK (skipped=2)\n', False),
                        ('Ran 3 tests in 0.2s\n\nOK\n', True)):
            with self.subTest(log=log.splitlines()[0]), tempfile.TemporaryDirectory() as d:
                Path(d, 'llm-tests.log').write_text(log)
                r = subprocess.run(['bash', '-c', '\n'.join(guards).replace('$RUNNER_TEMP', d)],
                                   capture_output=True, text=True)
                self.assertEqual(r.returncode == 0, ok, r.stdout)

    def test_ci_and_deploy_install_the_llm_venv_with_the_same_pip_flags(self):
        script = (ROOT / 'deploy/lv-stat/deploy_worker.sh').read_text(encoding='utf-8')
        want = {'isolated', 'no-input', 'disable-pip-version-check', 'require-hashes', 'only-binary=:all:', 'no-deps'}
        for name, text in (('ci', self.lv_stat_job()), ('deploy', script)):
            with self.subTest(text=name):
                self.assertEqual(text.count('-m pip'), 1)   # pip 을 부르는 곳이 하나뿐이어야 그 플래그를 본다
                self.assertEqual(pip_flags(text), want)
            for gone in ('--only-binary=:all:', '--require-hashes'):   # 주석에 적힌 플래그로는 통과하지 않는다
                with self.subTest(text=name, gone=gone):
                    cut = drop_flag(text, gone)
                    self.assertNotEqual(cut, text)
                    self.assertNotEqual(pip_flags(cut), want)


class ReadmeTest(unittest.TestCase):
    def setUp(self):
        self.readme = README.read_text(encoding='utf-8')

    def test_manual_mapping_run_has_the_worker_units_limits_and_hardening(self):
        unit = {l.split('=', 1)[0]: l for l in SCRIPT.read_text(encoding='utf-8').splitlines()
                if l.split('=', 1)[0] in UNIT_LIMITS}
        self.assertEqual(sorted(unit), sorted(UNIT_LIMITS))                  # 유닛 글에 모두 있다(이 시험이 비지 않게)
        block = section(self.readme, '서버에서 매핑만 손으로 돌리기')
        start = block.index('sudo systemd-run')
        run = block[start:block.index('--map-postings', start)]   # 명령 하나(설명 글의 --map-postings 는 그 앞에 있다)
        for name, line in unit.items():
            with self.subTest(name=name):
                self.assertIn(f'-p {line} ', run)

    def test_rollback_fixes_the_service_file_before_the_restart(self):
        # venv 가 없는 판으로 되돌릴 때 서비스 파일의 ExecStart 를 바꾸고 daemon-reload 한 뒤에 다시 켠다(먼저 켜면 없는 venv 로 켬)
        commands = '\n'.join(commands_in(section(self.readme, '되돌리기')))   # 설명 글 말고 명령 줄만, 적힌 차례로
        at = [commands.index(cmd) for cmd in ('ln -sfn', 'sudo sed -i', 'sudo systemctl daemon-reload',
                                             'sudo systemctl restart career-lv-worker-staging')]
        self.assertEqual(at, sorted(at))
        self.assertEqual(commands.count('sudo systemctl restart career-lv-worker-staging'), 1)


if __name__ == '__main__':
    unittest.main()
