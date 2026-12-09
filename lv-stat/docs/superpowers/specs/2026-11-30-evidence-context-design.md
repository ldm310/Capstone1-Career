# 개인 분석과 공고별 역량 근거 분리

## 승인된 목적

사용자는 기존 선택·상세형 역량 근거 디자인을 유지하면서 두 용도를 구분하라고 승인했다.
자료 분석 완료 카드 오른쪽 아래의 `역량 근거`는 공고와 관계없이 본인 코드의 전체 7개 카테고리 LV와 근거를 보여준다.
공고별 LV 비교의 `역량 근거`는 선택한 공고의 요구사항이 어떤 카테고리·기술로 매핑되고 본인 분석 결과의 어떤 값으로 점수를 받았는지 보여준다.

## 구현 방향

기존 개인 근거 컴포넌트와 API를 재사용한다. 개인 화면의 정식 경로는 `/analysis/evidence`, 공고 화면은 기존 버튼 주소 `/comparison/evidence?job=...`다.
공고가 없는 이전 근거 주소는 `/analysis/evidence`로 보낸다. 유효한 공고가 있는 기존 주소는 이제 그 공고의 근거를 보여준다.
`from` 쿼리로 하나의 개인 화면을 재사용하는 대안도 검토했으나 두 화면의 목적과 복귀 경로가 분명한 별도 경로를 택했다(구현 담당 판단).
새 분석·재분류·유료 호출 없이 저장된 프로필/줄 기록과 현재 공개 공고의 원문을 읽는다. 점수 규칙은 변경하지 않는다.

## 개인 분석 근거

- 기존 완료 결과 카드에 오른쪽 정렬한 버튼. 해당 카드가 보일 때만 표시하고 `/analysis/evidence`로 연결한다.
- L/O/B/E/D/F/A 순서의 전체 7개 카테고리, 0인 카테고리도 포함한다. 기존 언어 선택·변수·단계·산식·저장소 근거를 유지한다.
- 제목 `역량 근거`, 분석 경로 breadcrumb, `분석 결과로` 복귀 링크를 사용한다.
- 현재 API `/api/lv-stat/evidence`의 회원 격리, 오래된 분석의 정직한 상세 부재, focus 재검증 동작을 유지한다.

## 공고별 근거

- 제목 `공고별 역량 근거`, 같은 공고 비교 화면으로 복귀. 기존 실제 회원 LV_STAT 레이더의 버튼 조건을 유지한다.
- 현재 공고에서 점수를 계산할 수 있는 카테고리만 탭으로 표시한다. 0점도 유효한 값이다.
- 탭에 카테고리 점수(100점 기준), 반영 문장 수, 문장별 해당 카테고리 점수의 평균과 반올림 계산을 표시한다.
- 왼쪽 목록은 해당 축에 반영된 요구사항, 오른쪽 선택 상세는 원문·필수/우대 구분·매핑 기술/분야·내 분석값·적용 규칙·해당 축에 반영된 점수를 표시한다.
- 여러 카테고리를 가진 문장의 전체 점수와 현재 축에 반영된 점수는 구별한다. 주 값은 현재 축 점수이며, 전체 문장 점수는 상세에서 명확히 이름을 붙인다.
- 이름 기반 규칙, 예시 기술의 같은 종류 대안, 분야/종류 기반 규칙, 카테고리 및 하위 값 중 최고, AI 도구의 검증 PR 단계/확인된 흔적 규칙을 실제 계산대로 설명한다.
- 선택되지 않은 후보도 알려진 숫자인 경우 보여주되 어떤 후보가 최고로 선택됐는지 표시한다. 같은 최댓값은 모두 표시할 수 있다.
- 기술별 프로필에는 원시 변수/코드/저장소명까지 보관되지 않았다. 개인 전체 카테고리의 코드 근거를 특정 기술의 근거라고 꾸미지 않는다. 별도의 `내 전체 역량 근거` 링크로 개인 페이지에 연결한다.
- 원문은 요청한 공개 공고의 회원에게 보이는 모집 단위에서 필수·우대 항목의 원래 text를 해시로 조인한다. 단위 접두사를 붙인 표시용 문장을 해시하지 않는다. 같은 문장은 한 번만 점수에 반영하고 필수/우대 구분은 합친다.
- 원문 변경·삭제·숨겨진 모집 단위의 경우 이미 계산된 행과 점수는 유지하되 text=null, `현재 공고에서 원문을 확인할 수 없습니다.`를 표시한다. 다른 공고의 원문으로 대체하지 않는다.

## 데이터 계약

`frontend/types/lv-posting-evidence.ts`에서 다음 공개 DTO를 정의한다.

```ts
type LvPostingEvidenceRule = 'ai_tool' | 'name' | 'branch' | 'kind' | 'highest';
interface LvPostingEvidenceInput { label: string; lv: number; selected: boolean }
interface LvPostingEvidenceItem {
  id: string; text: string | null; requirements: ('필수' | '우대')[];
  mapped: string[]; level: number; score: number; lineScore: number;
  rule: LvPostingEvidenceRule; ruleLabel: string;
  inputs: LvPostingEvidenceInput[];
}
interface LvPostingEvidenceCategory {
  code: LvCategoryCode; name: string; score: number; lines: number;
  items: LvPostingEvidenceItem[];
}
interface LvPostingEvidence {
  jobId: string; analyzedAt: string | null;
  status: 'ready' | 'no_profile' | 'not_mapped' | 'no_scores';
  categories: LvPostingEvidenceCategory[];
}
interface LvPostingEvidenceResponse { evidence: LvPostingEvidence }
```

`GET /api/lv-stat/posting-evidence?jobId=be:N`만 새로 추가한다. off=404, 익명/게스트=401, 데모=403, 잘못된/중복 jobId=400, 공개 접근 불가/없는 공고=404, 읽기 실패=502. 모든 응답 private,no-store. 요청의 다른 사용자 ID를 사용하지 않는다.
분석 없음은 status=no_profile, 아직 줄 매핑이 없으면 not_mapped, 유효 숫자 축이 없으면 no_scores. 빈 상태에서 가짜 0 그래프/예시 데이터를 만들지 않는다.
동일하게 로드한 프로필과 records로 기존 `lineRow`·`postingAxes` 및 설명을 만든다. 별도 설명용 계산식을 복제하지 않고 `lines.ts`의 선택 로직을 공유한다.
`categoryValues`의 정수 변환/반올림, 축 평균의 중복 제거, W1–W6 및 v1 동작을 보존한다. 기술별 재계산이 진행될 때 같은 jobId/analyzedAt에도 값이 달라질 수 있으므로 화면에는 현재 분석 결과 기준임을 밝히고 focus/재시도로 새 값을 읽는다.
공개 DTO에 unknown/모름 수, 관리자 판정/원시 프로필/경쟁자 개별 데이터/파일 경로를 내보내지 않는다. 후보 이름은 기존 안전한 언어/기술 정의 허용목록으로 제한하고, 알 수 없는 이름은 중립 라벨로 표시한다(계산된 값은 유지).

## 경계 및 화면 동작

- 새 페이지도 force-dynamic으로 런타임 feature flag를 적용한다. off 빌드 후 on 런타임에서 정상 로그인 경로가 나와야 한다.
- 잘못된 공고 쿼리는 공고 선택 안내로 처리하고 개인 근거로 가장하지 않는다. job 없는 주소만 개인 근거로 이동한다.
- 공고·회원 전환/focus 재검증 시 이전 개인 응답을 숨기고 오래된 요청을 취소/무시한다. 같은 응답이면 유효한 탭·선택·키보드 초점을 보존한다.
- 로딩·읽기 오류/재시도·분석 없음·매핑 없음·점수 없음·원문 부재를 구분한다. 기존 단순한 탭/선택 상세형 CSS와 색을 사용한다.
- 데스크톱 두 열, 작은 화면 한 열. 탭 키보드 탐색, 선택 상태, 320px 폭/390px 접근성 확인.

## 전역 제약

- 점수 규칙·임계치·매핑 정책을 변경하지 않는다. Python 작업자 변경 없음.
- 공고 원문/회사/제목/링크, 실제 계정·저장소 이름, 비밀값은 파일·로그·커밋·시험에 저장하지 않는다. 시험은 합성 자료만 사용한다.
- .env/키/금지 보관 폴더를 읽거나 복사하지 않는다. 팀 DB는 읽기 전용, EC2 접속 금지.
- 새 유료 API 호출 없음. STAGING_LV_LLM=off 유지. 받은 분석 대상 코드는 실행하지 않는다.
- 의존성 설치/변경 없음. 프런트 명령은 해당 frontend에서 실행하고 Playwright는 3000번 포트 소유권을 확인한다.
- 새 담당은 gpt-6.2-astra/ultra/fork_turns:none. 독립 파일 소유권과 worktree로 병렬화한다.
- commit/push/develop PR·병합/스테이징 배포는 기존 사용자 승인 범위. main/workflow_dispatch 금지.
- 기존 완료 작업은 다시 하지 않고 새 변경에 필요한 검증만 수행한다. 로컬 장부/보고서/worktree를 보존한다.

## 완료 기준

개인 분석 결과에서 전체 7개 카테고리 근거에 진입·복귀한다. 서로 다른 두 합성 공고는 각자 다른 요구사항/점수를 보여준다.
모든 공개 근거 점수는 같은 입력의 실제 my-levels/레이더 점수와 일치한다. 권한·진단정보 비노출·오류·모바일·실제 production flag 회귀를 통과한다.
독립 작업 리뷰와 최종 통합 리뷰, 변경 범위 검증/CI/CD를 통과하고 스테이징 접근을 확인한다.
