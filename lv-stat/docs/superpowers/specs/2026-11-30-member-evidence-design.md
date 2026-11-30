# 회원 역량 근거 — 선택·상세형

## 사용자 결정과 목적

2026-11-30 사용자는 다섯 화면 중 ⑤ 선택·상세형을 고르고 개발을 지시했다. 비교 카드 오른쪽 위의 **역량 근거**를 누르면, 일곱 카테고리 각각의 실제 LV가 나온 측정값과 근거를 확인한다. 기존 Career 화면의 단순한 스타일을 유지한다.

카테고리 탭 아래 왼쪽에는 계산에 반영된 항목·단계·측정값, 오른쪽에는 선택한 항목의 측정 근거·계산 기준·저장소 내역을 표시한다. 예시의 Python 3.3, 120회, 8,000줄, 90일은 제품 데이터가 아니다. 실제 저장된 본인 결과만 사용한다.

## 접근과 화면

기본 목록·접기·표·짧은 설명·선택 상세 다섯 후보 중 사용자가 선택 상세를 선택했다. 구현은 기존 Next.js 페이지와 Python 분석 결과에 추가한다. 계산 정책을 바꾸거나 새 디자인 체계를 만들지 않는다.

- 기존 `SavedLevelRadar`는 회원 LV_STAT 비교일 때만 오른쪽 위 링크를 받는다. 체험/합성/RDS 비교에는 새 링크를 자동 노출하지 않는다. 빈 축 상태에도 본인 분석 근거 링크가 있다.
- 경로 `/comparison/evidence`; 선택한 공고가 있으면 `?job=<jobId>`를 전달한다. 복귀는 검증한 공고 번호로 만든 `/jobs?job=…&view=stats`, 그 외 `/comparison`이다. 임의 외부 return URL을 받지 않는다.
- 실제 FeatureShell, Header, Pretendard, 연회색 배경, 흰 패널, 얇은 테두리, 남색 밑줄 탭을 사용한다. 헤더 `역량 근거`, 설명 `분석에 반영된 활동을 확인하세요.`, 복귀 `← 비교 화면으로`.
- 탭 순서는 L 프로그래밍 활용, O 운영 배포, B 백엔드 개발, E 데이터 엔지니어, D 데이터베이스, F 프론트엔드 앱, A AI 기술이다. 키보드 선택과 작은 화면에서도 접근 가능해야 한다.
- 각 탭은 개인 카테고리 LV 0~5를 보여준다. 공고 레이더는 공고 요건 평균 0~100이므로 이를 동일한 계산이라고 표현하지 않는다. 짧게 `내 카테고리 LV · 5점 기준`을 표시한다.
- L은 실제 최고 언어가 기본이며 다른 실제 언어도 고를 수 있다. 선택 언어의 LV와 해당 언어 지표를 함께 표시한다.
- 미확인 진단/모름 개수/LLM 단계/관리자 내부 설명을 회원 화면에 싣지 않는다. 값 0은 실제 값으로 유지하고 없는 값은 0으로 바꾸지 않는다. 분석 없음·오류·이전 상세 미보관을 구별한다.
- 분석일과 분석한 저장소 수를 패널 아래 표시한다. 실제 저장소 출처가 있을 때만 링크를 제공하며 존재하지 않는 커밋 이력 링크는 만들지 않는다.

## 계산과 근거

기존 `s2/calc.py`와 `s2/subset.py`가 산출한 프로필을 권위로 삼는다. 전체 LV와 기술별 공고 점수를 재정의하지 않는다.

- L: 언어별 커밋 수/변경 줄 수/활동 기간의 단계 평균, 전체는 최고 언어.
- O: 배포 저장소 수/배포 기간 단계 평균.
- E: DAG 수/활동 기간 단계 평균.
- D: 데이터베이스 깊이/설계 테이블 수/활동 기간 평균.
- F: API 연동/데이터 송수신/이벤트 처리 단계 평균.
- A: AI 연동/기법/기능 단계 평균. 기법은 LLM·ML 각각 단계를 계산한 뒤 높은 단계이며 합계에 한 사다리를 적용하지 않는다.
- B: 게이트 통과 시 로그인·보안/WAS/API/로그/DB 깊이/운영 배포 LV 여섯 성분 평균. 게이트는 평균 성분이 아니다. 게이트 0 확정이면 0.0, 미확정이면 null이다. 백엔드 성분은 단계가 아니라 0~5 점수이며 득점/만점·상한·본인 점수 규칙을 실제 저장된 경우만 설명한다.
- 백엔드 성분은 이미 Python round로 반올림된 저장 점수를 쓰며 카테고리 평균의 HALF_UP과 혼동하지 않는다. 본인점수0 플래그는 실제 생산자가 기록한 경우만 사용한다. 0점으로 플래그를 추정하지 않는다.
- 기존 프로필의 허용된 변수만 투영해 바로 측정값과 계산 기준을 제공한다. 계산 설명이 실제 LV와 일치하지 않으면 수식을 지어내지 않고 저장된 LV와 확인 가능한 항목을 분리한다. ROUND_HALF_UP 소수 한 자리 및 알려진 성분만 평균하는 기존 규칙을 보존한다.
- 신규 분석은 관리자 보정이 적용된 final 자료에서 회원용 최소 스냅샷을 만든다. 합계·최댓값·중복 제거·기간 합집합·평균을 구분한다. 저장소별 기간/중복 제거 개수는 단순 합산 기여라고 쓰지 않는다. 백엔드 전체 점수의 저장소별 배분을 만들지 않고 실제 하위 확인 항목과 그 저장소를 연결한다.

## 생산자 계약

기존 프로필 1/2 읽기를 유지하면서 2판에 선택적 `memberEvidence`만 추가한다. 생성/실패는 기존 점수를 변경하지 않는다. 웹은 원시 작업 디렉터리를 읽지 않는다.

`memberEvidence`는 다음 allowlist JSON이다. 모든 수는 유한한 0 이상 수, repo name은 공개 분석 목록의 검증된 `owner/repo`이며 index key를 역변환하지 않는다.

```ts
type Snapshot = {
  schema: "lv-stat-member-evidence/1";
  jobId: string; analyzedAt: string;
  variables: Record<string, {
    aggregation: "sum" | "union" | "period" | "average" | "maximum" | "score" | "gate";
    availability: "available" | "partial" | "unavailable";
    repositories: { name: string; value: number }[];
    parts?: { llm: number; ml: number };
    score?: {
      earned: number; max: number; cap: number | null; ownPointsZero: boolean | null;
      checks: { id: string; points: number; repositories: { name: string }[] }[];
    };
  }>;
};
```

원문, 코드, 파일 경로, 커밋 본문, 미해결 후보, 자유문 로그는 포함하지 않는다. 스냅샷은 같은 jobId/analyzedAt 프로필에만 사용한다. 잘못되거나 오래된 추가 칸을 버리더라도 기존 LV는 읽을 수 있다.

## 회원 API 계약

`GET /api/lv-stat/evidence`는 본인만 읽는다. 기능 off는 404, 익명/guest는 401, 공유 demo는 200 `{evidence:null}`이며 파일을 읽지 않는다. 회원은 서버의 namespace+id로 프로필을 읽는다. 임의 subject/job 지정으로 타인을 조회하지 못한다. 관리자도 이 엔드포인트에서는 같은 안전 투영만 받는다. no-store.

공개 타입은 `frontend/types/lv-evidence.ts`에 둔다.

```ts
type LvEvidenceSource = { name: string; value: number; unit: string; href: string };
type LvEvidenceDetail = { label: string; value: string };
type LvEvidenceItem = {
  id: string; label: string; value: number | null; unit: string;
  level: number | null; included: boolean; explanation: string;
  thresholds?: number[]; sources: LvEvidenceSource[];
  sourceNote: string; details: LvEvidenceDetail[];
  checks?: { label: string; points: number; repositories: { name: string; href: string }[] }[];
};
type LvEvidenceCategory = {
  code: LvCategoryCode; name: string; lv: number | null;
  status: "available" | "partial" | "unavailable";
  summary: string; items: LvEvidenceItem[];
  languages?: { name: string; lv: number; items: LvEvidenceItem[]; summary: string }[];
  bestLanguage?: string | null;
};
type LvMemberEvidence = {
  analyzedAt: string; repositoriesAnalyzed: number; categories: LvEvidenceCategory[];
};
type LvEvidenceResponse = { evidence: LvMemberEvidence | null };
```

자유문은 구현에 정의된 고정 설명만 사용한다. 변수와 추가 snapshot을 엄격히 검증하고 여분 키나 raw profile을 spread하지 않는다. 저장소 링크는 검증한 name으로 `https://github.com/…`를 만든다. 길이/개수에 방어적 상한을 두고 잘못된 날짜·NaN·음수·범위 밖 단계를 검사한다. 상한으로 일부 내역을 생략하더라도 합계는 바꾸지 않고 일부 내역임을 표시한다.

백엔드 하위 점수의 이름 전용 출처는 `checks`로 전달한다. `sources`의 숫자를 임의의 0/1로 채워 저장소별 점수처럼 표시하지 않는다. 원자료의 by_repo 존재만으로 긍정 기여를 단정하지 않고 실제 선택된 항목의 확인 결과/점수와 연결한다.

카테고리 이름과 지표 설명은 고정 목록, 언어는 생산자가 지원하는 이름 목록과 변수 suffix를 검증한다(C#/C++ 보존). 잘못된 best는 유효 언어 중 실제 최고 값으로 대체한다. 프로필이 없을 때 본인 최신 작업이 done이면 조회 실패로 응답하여 정상 분석 없음과 구별한다. 정상 저장 결과가 있다면 더 최신 요청의 실패가 이를 가리지 않는다.

## Global Constraints

- 실제 저장된 본인 프로필만 표시한다. 점수·계산 정책·공고별 점수는 변경하지 않는다.
- 회원에게 모름 개수, 관리자 진단, 원시 코드/로그/파일 경로/비밀값을 노출하지 않는다.
- `.env`·키 파일 금지, 팀 DB 읽기 전용, 받은 코드 실행 금지, 유료 API 호출 금지, EC2 접속 금지, main/workflow_dispatch/stash 금지.
- 실제 공고·지인 계정·레포 자료를 공개 파일/커밋에 넣지 않는다. 시험은 합성 자료만 사용한다.
- 패키지를 추가/변경하지 않는다. Python 3.12→3.10 직렬, 브라우저 3000 포트 소유 확인, 다른 프로세스 종료 금지.
- 모든 담당은 gpt-6.2-astra / ultra / fork_turns:none. 작업별 독립 리뷰 후 최종 전체 리뷰, 스테이징 배포까지 기존 승인 범위에서 진행한다.

## 검증

일곱 카테고리 실제 합성 생산자→프로필→API→화면을 검사한다. 예시 L 120/8000/90은 단계3/4/3과 LV3.3, B6성분/게이트/상한/본인점수0, AI기법 높은 단계, null/0 차이, legacy snapshot 없음, 잘못된/오래된 snapshot, 권한과 타인 경로, 실제 공고 진입·복귀, 언어 변경, 클릭·키보드·모바일을 포함한다. 기존 API 계약과 서비스 시험은 관련 변경 범위에 맞게 재검사한다.
