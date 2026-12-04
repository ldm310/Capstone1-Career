# GitHub Haiku 보충 활성화 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** GitHub URL 분석의 미결 근거를 Haiku로 평가해 실제 LV·근거에 반영하고, 승인 누계 안에서 자동 사용한다.
**Architecture:** 타입별 고정 근거 패킷과 독립 유료 호출·영구 장부를 만든다. 기존 review 적용기로 검증 결과를 반영하고 워커·배포 환경에 연결한다.
**Tech Stack:** Python 3.12/3.10, 기존 Anthropic SDK 1.17.0, SQLite, 기존 Next.js/TypeScript, GitHub Actions.
**Spec:** `lv-stat/docs/superpowers/specs/2026-12-04-github-haiku-design.md`

## Global Constraints

- 모델 `claude-haiku-5-5`만 사용하며 다른 모델로 자동 전환하지 않는다.
- 공개 레포·검증된 본인 근거만 읽는다. 받은 레포를 실행·빌드·설치·시험하지 않는다.
- .env/키 파일을 열거나 출력하지 않는다. 공개 코드·커밋·로그에 비밀·실제 계정/레포/공고 원문을 넣지 않는다.
- 팀 DB 읽기 전용, EC2 직접 접속 금지, main·workflow_dispatch·git stash 금지. 의존성을 추가하지 않는다.
- 유료 호출은 승인 누계가 확정된 후 root만 수행한다. 담당은 합성 client로만 시험한다.
- Python 3.12와 3.10 시험을 동시에 실행하지 않는다. root가 시험 실행권을 배분한다.
- 관리자 결정을 우선하고 모델 출처는 `llm`으로 구분한다. 값·레포별 단위·근거의 일치를 보존한다.

## Review Focus

- 워커 중단 직후 재개: 전송 전 예약이 남으면 같은 요청을 다시 보내지 않는다(Task 1/3).
- 관리자 우선·백엔드 게이트 확장: 번호가 밀린 새 후보에 과거 답을 잘못 붙이지 않는다(Task 2/3).
- 기술별 가상 사람: 전체 근거를 정확히 재결속하며 추가 과금·다른 범위 혼입이 없다(Task 3).
- 응답 JSON은 유효하지만 의미·인용이 틀림: 숫자나 완료 상태에 반영하지 않는다(Task 2/3).
- 기능 ON이지만 예산·키·SDK·장부가 없음: 유료 호출은 0회, 기본 분석은 완료한다(Task 1/3/4).

---

### Task 1: Haiku 요청과 영구 비용 장부

**Files:** Create `lv-stat/service/github_llm_client.py`, `github_llm_store.py`, `tests/test_github_llm_client.py`, `tests/test_github_llm_store.py`.
**Interfaces:**
- `github_llm_client.Request` frozen dataclass: `kwargs: dict`, `input_bound: int`, `bound_usd: Decimal`, `digest: str`.
- `make_request(system: str, content: dict, schema: dict) -> Request`; fixed model/output/structured format, max total bytes+FRAME 90000; raise safe `GithubLLMError(code)` on invalid input.
- `open_client(env: Mapping) -> (client|None, Decimal, str|None)`; enabled/budget/key/SDK checks, fixed host, no redirects or SDK retries.
- `github_llm_store.execute(root: Path, request_id: str, request: Request, budget: Decimal, client, validate: Callable[[str],dict]) -> dict` with keys `state`, `answer`, `reason`, `reused`. States `confirmed`, `unavailable`, `uncertain`; answer is validated normalized dict or null. `request_id` is SHA256 of caller's job/context identity; exact request digest must also match.
- `github_llm_store.summary(root: Path) -> dict` contains only counts/tokens/confirmed+reserved USD.

- [ ] Write failing synthetic tests for ON/OFF, invalid budget/no key, fixed model/host/retries, input/output bounds, positive usage validation.
- [ ] Write failing store tests: concurrent reservation respects shared cap; crash reservation never resends; same key/body returns stored answer; key/body mismatch refuses reuse; valid usage+answer commit atomically; malformed usage/timeout retains hold; bad output settles usage and preserves failure; corrupt/symlink ledger refuses calls without leaking exception text.
- [ ] Implement only these client/store files. Use Decimal and SQLite immediate transactions; store no model raw text, prompts, keys or source. SDK response model/usage/stop reason must match expectations. No cache or server tools.
- [ ] Run new tests on the Python version root grants; report command/result and TDD evidence. Root runs other version serially.
- [ ] Commit Korean `feat(lv-stat): …`, write task report with interfaces and limitations. No push or paid request.

### Task 2: 타입별 안전 근거 패킷과 판정 검증

**Files:** Create `lv-stat/service/github_llm_packet.py`, `github_llm_material.py`, `tests/test_github_llm_packet.py`, `tests/test_github_llm_material.py`. Read existing review contract/catalog/evidence and frozen probe as reference; do not modify them in this task.
**Interfaces:**
- `build_packet(home: Path, person, category: str, data: dict, item: dict, target: dict, *, extension: int=0) -> Packet` or safe `GithubLLMError(code)`.
- Packet exposes `request: github_llm_client.Request`, `context_key: str` (job/account/category/target semantic/source+definition+prompt digests), `decode(text: str) -> dict`, `needs_more(answer: dict) -> bool`.
- Decoded result contains `status` (`accepted` or `needs_evidence`), `choice` (normalized current-unit apply_reviews choice with source `llm`, or null), `need` (verified file aliases only), `reason` (safe code). No raw response/prompt storage.
- `extensions=(0,35,100)` adds only existing allowed source windows. If no novel source, do not produce a different chargeable request.

- [ ] Test protected paths before reads, fixed Git SHA/blob/authorship, branch mismatch, source/metadata secrets and identity aliasing, prompt instructions treated as data.
- [ ] Test category schemas against synthetic existing review fixtures: B gate/SEC4/API4/API7, O kind, E DAG/extra/SQL, D table/depth, F HTTP/BaaS/data/events, A integration/method/feature/PR. Empty/unsupported values cannot fabricate units.
- [ ] Build constrained schema from the selected review catalog option and current facts. Provide criteria and sanitized source with aliases; use `validate_link` plus local unit binding to accept choices. No model-declared confidence bypasses code validation. Admin/auto identities are not fabricated.
- [ ] Test unknown/missing fact/wrong semantic/foreign ownership/unsupported source/JSON errors return explicit safe failures; fact selection and semantic anchors survive source aliasing; citations must refer to actual provided evidence. Validate accepted answers using product contract, not just JSON shape.
- [ ] Run tests only with root's allocated Python test slot, commit, and report. Do not call paid API or alter unrelated files.

### Task 3: 분석·재개·근거에 모델 결과 반영

**Files:** Create `lv-stat/service/github_supplement.py` and focused tests. Modify as needed `analyze.py`, `worker.py`, `review_pipeline.py`, `review_evidence.py`, `s2/s2_final.py`, `s2/review_backend.py`, `s2/review_frontend.py`, `s2/review_data.py`, `s2/review_ai.py`, `member_evidence.py`, `phase2.py`, `CONTRACT.md`, and affected frontend evidence/review types/server readers/renderers/tests. Preserve team FE changes.
**Interfaces:** consume Task 1 Request/execute and Task 2 Packet. Produce `github_supplement.run(home, env, progress=None, *, store_root) -> dict` count/status summary, trusted current-job verdict file outside `out/P01`, and pure helpers for full/subset `source=llm` choices. The worker supplies `store_root = Path(dirs.root) / 'github-llm'`; never infer the permanent cost directory from a temporary job directory or add another path environment variable. Existing public routes remain compatible.

- [ ] Add failing integration test: synthetic public Git repo → mocked Haiku → validated local units → overall/category+by-repo values → personal evidence and posting subset agree.
- [ ] Add lifecycle tests: extraction child gets no Anthropic key; only dedicated trusted call boundary gets credentials; full job replay reuses paid record despite out/P01 rebuild; interrupted/ambiguous request not resent; subset scopes never call SDK; verdict file digest binds phase2 checkpoint.
- [ ] Apply admin decisions first, then missing LLM choices through existing typed apply_reviews. Reobserve B gate expansion and newly created B candidates with stable semantic keys. Keep old/changed sources separate. Add `llm` provenance explicitly to shared validators and evidence; keep administrative command ledger independent.
- [ ] Persist validated decisions and safe reasons only. Publish actual model applications separately from administrator decisions; remove only applied units from pending, leave unknown/blocked/partially applied targets visible to admin. Preserve member/admin access controls and manual override/revoke semantics.
- [ ] Handle off/no key/no budget/API errors without failing completed rules or inventing scores. Propagate counts/status through existing progress stages and actual profile policy labels. No new unrelated UI.
- [ ] Run affected category/evidence/recovery/worker/frontend tests, both Python versions serially, then commit/report.

### Task 4: 배포 연결과 활성화 검증

**Files:** Modify `.github/workflows/cd.yml`, `deploy/lv-stat/deploy_worker.sh`, related deploy tests/docs; create/update focused activation tests only as needed.
**Interfaces:** Actions `STAGING_LV_GITHUB_LLM`/`STAGING_LV_GITHUB_LLM_BUDGET_USD` → service `LV_GITHUB_LLM_ENABLED`/`LV_GITHUB_LLM_BUDGET_USD`; permanent data directory for Task 1 store; existing Anthropic secret and SDK reused.

- [ ] Add failing deployment tests for independent feature flags/budget validation/secret non-output/persistent store path and unchanged existing services.
- [ ] Implement dedicated configuration forwarding. Preserve Airflow removal, existing line classification OFF, detail evaluation budget, and main. Log only enabled/model/key-present status and aggregate usage.
- [ ] Run deployment tests and complete service/targeted frontend checks. Prepare feature commit/PR to develop; do not use workflow_dispatch.
- [ ] Root confirms user-selected cumulative budget, sets only new nonsecret Actions variables, pushes/merges after CI passes, monitors automatic CD and merged CI.
- [ ] Verify deployed flag/model and minimum approved paid request path without source/key leakage; record actual usage and errors. No direct EC2 or team DB write. Report active setting and remaining limitations only after evidence.
