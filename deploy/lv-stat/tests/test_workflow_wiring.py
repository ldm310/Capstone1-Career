"""CD·CI 워크플로 글 시험: LV 작업자 배포·시험이 언제 도는지 글로 본다(test_web_lv_switch.py 와 같은 방식)."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
CD, CI = ROOT / '.github/workflows/cd.yml', ROOT / '.github/workflows/ci.yml'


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

    def test_worker_deploy_gets_the_secrets_and_the_llm_variable_by_name_and_no_other_job_does(self):
        job = self.cd[self.cd.index('\n  staging-lv-worker:'):self.cd.index('\n  rds-migrate:')]
        self.assertIn('LV_GITHUB_TOKEN: ${{ secrets.STAGING_LV_GITHUB_TOKEN }}', job)
        self.assertIn('LV_ANTHROPIC_API_KEY: ${{ secrets.STAGING_LV_ANTHROPIC_API_KEY }}', job)
        self.assertIn('LV_LLM_ENABLED: ${{ vars.STAGING_LV_LLM }}', job)
        for name in ('STAGING_LV_ANTHROPIC_API_KEY', 'STAGING_LV_LLM'):
            self.assertEqual(self.cd.count(name), 1, name)
        self.assertIn("github.ref_name == 'develop'", job)
        self.assertNotIn('\n    name:', job)   # R29: 다시 돌리기는 잡 이름 staging-lv-worker 로 잡을 찾는다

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
        ci = CI.read_text(encoding='utf-8')
        return ci[ci.index('\n  lv-stat:'):]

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
        flag = r'--(isolated|no-input|disable-pip-version-check|require-hashes|only-binary=:all:|no-deps)(?=[\s\\]|$)'
        script = (ROOT / 'deploy/lv-stat/deploy_worker.sh').read_text(encoding='utf-8')
        want = {'isolated', 'no-input', 'disable-pip-version-check', 'require-hashes', 'only-binary=:all:', 'no-deps'}
        self.assertEqual(set(re.findall(flag, self.lv_stat_job())), want)
        self.assertEqual(set(re.findall(flag, script)), want)


if __name__ == '__main__':
    unittest.main()
