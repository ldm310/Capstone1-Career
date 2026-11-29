# LV 관리자 회원별 근거 보정

## 사용자 결정

관리자는 한 회원의 분석에서 확인하지 못한 근거를 모아 보고, 카테고리별 변수 규칙을 열어 근거를 연결한다. 같은 근거가 후속 분석에 나타나면 그 판정을 다시 사용한다. 회원은 현재 확인된 LV를 계속 본다.

구현은 기존 S5의 근거와 계산기를 사용한다. 관리자가 템플릿의 의미를 판단하고, 필요한 경우 메서드·경로·제공자처럼 **무엇을 셀지** 지정한다. 작업자가 해당 회원의 단위를 세어 점수를 계산한다. 최초 적용 범위에 백엔드·프론트엔드 앱·AI를 포함한다. 전체 7개 카테고리에서 변수와 미확인 사유를 조회한다. 아래 저장·API 방식은 구현 제안이다.

## 화면

- 스테이징 관리자 홈의 **회원별 미확인 근거**에서 `/admin?tab=lv-review`를 연다. 회원 별칭과 최근 게시된 분석 시각을 보고 회원을 고른다. 분석 계정이 바뀌었거나 같은 회원이 새 분석을 시작하면 이전 선택을 재검사한다.
- 상세에서 근거의 출처·분석 시점·작성 범위·관련 단위·미확인 사유를 확인한다. 공개 소스의 해당 커밋과 안전한 줄 범위를 개별로 열어 볼 수 있다. 화면의 근거 요약은 정해진 필드로 조립한다. 규칙을 선택하면 필요 근거, 인정 단위, 중복 기준, 판정에 필요한 입력이 나타난다.
- **인정**, **기준 미충족**, **대상 제외**, **근거 필요**는 각각 단위 인정, 적용 범위 안의 실패, 분모 제외, 미확정이다. 템플릿에서 허용하는 선택만 보인다. 연결은 저장됐지만 증명이 부족하면 ‘근거 필요’로 남는다. 지원 자료가 잘렸거나 기술 계산이 멈췄으면 해당 사유와 ‘재분석’을 보여 준다.
- 판정 저장 후에는 ‘재분석 대기’, 이번 근거가 새 프로필에서 실제 반영된 뒤에는 ‘적용 완료’를 표시한다. 기존 판정·자동 적용·취소 이력을 볼 수 있다. 취소한 규칙은 현재 회원의 재분석과 다른 회원의 다음 분석에 반영된다. 다른 회원의 분석을 일괄 실행하지 않는다.
- 이전 프로필에 상세가 없으면 ‘상세 근거를 보려면 재분석이 필요합니다’와 실제 요약만 표시한다. 카테고리의 모름 수는 변수·하위 항목 수다. 개별 근거 목록은 새 분석에서 수집한 관측만으로 만든다. 회원 응답 계약은 [회원 응답 설계](2026-11-29-lv-member-responses.md)를 따른다.

## 작업자가 수집하는 근거

`s2/s2_final.py:final`은 지금 `vars-*.json`의 S5 대상 중 `trace != no_trace`를 남기고 모듈의 `finalize(person,data,{})`를 호출한다. 대상에는 변수와 템플릿이 대개 이미 있다. `target_id`는 한 분석 안의 참조로만 쓴다. 카테고리 요약·기술별 null을 모두 ‘S5 후보’로 간주하면 안 된다. 추출·마무리 실패, 작성자 미확인, 미지원 측정기, 대상 생략과 2단계 시간 상한은 발생 지점에서 별도 사유로 기록한다.

1. 후보마다 분석 실행에 묶인 item ID, 변수, 템플릿, 근거의 역할과 관계, 로컬 단위, 소스 판, 본인 귀속 조건, 자료가 빠졌는지를 기록한다. 기존 코드가 가리키는 공개 소스의 **해당 커밋에서 실제로 읽은** 줄과 관련 설정·호출의 범위만 사용한다. 기존 단계가 보관한 자료로 이 연결을 확정할 수 없으면 누락으로 표시한다.
2. 비공개 운영 자료에는 안전한 요약과 고정 출처의 위치·다이제스트를 둔다. repo의 숫자 ID, 커밋, 검사한 상대 경로·줄 또는 해당 커밋 식별 등 출처 종류별 자료만 허용한다. 공개 여부와 허용 경로를 확인한 뒤 관리자에게만 GitHub 링크를 구성한다. 임의 URL·로컬 경로·최신 브랜치 링크는 받지 않는다. 원본 코드/설정·PR 본문·원문 설명은 복제하지 않는다. 금지된 파일·민감값이 든 자료를 열어 보거나 로그·링크·의미 입력으로 보관하지 않는다. 안전한 근거가 남지 않으면 ‘근거 필요’다. 외부 링크는 저장된 계정 자격 증명을 전달하지 않는다.
3. 개인 사례에는 원래 pinned 출처를 보관한다. 공통 비교 재료에는 템플릿, 측정기/정의/근거 형식 판, 근거의 역할·정확한 내용 다이제스트·범위·관계, 판정에 사용한 설정·참조 문맥, 확인한 작성자 범위와 분석 범위 종류를 포함한다. 정규 순서의 JSON을 SHA-256으로 색인하고 적용 때 비교 재료 전체도 대조한다. 새 회원의 각 출처도 고정 판에서 독립적으로 수집한다. 계정·로컬 unit ID는 새 관측에서 다시 결속한다. 같은 뜻이라도 실제 근거 내용이나 적용 문맥이 다르면 자동 적용되지 않을 수 있다.
4. 작성자를 확인하지 못했거나, 부분 파일밖에 없는데 전체 라우트·전체 설정을 묻거나, 동적 참조·수정 가능한 PR 글을 고정해 대조할 수 없으면 공통 판정의 완전성을 보장하기 어렵다. 이때 검증한 현재 사례에만 적용할 수 있으면 `individual`, 그것도 부족하면 `needsEvidence`다. 같은 파일의 해시나 기술명, 사람이 찍은 yes만으로 공통 판정을 만들지 않는다.

## 변수와 계산

변수 목록은 작업자가 발행한다. L은 언어별 커밋·바꾼 줄·기간, O는 배포 레포·기간, B는 게이트·로그인·WAS·API·로그와 연동되는 DB 깊이·배포, E는 DAG·기간, D는 깊이·테이블·기간, F는 API·송수신·이벤트, A는 연동·기법·기능이다. 기술 기록과 부가 자료는 실제 용도를 표시한다. `calc.FIXED/SPEC/calc_person`, `subset.variables/ai_tool`과 각 추출기의 기존 단계식·귀속·합집합 단위를 사용한다. 아래 ‘선택’은 관리자 입력에서 기존 자료에 결속한 값이다.

|근거|허용하는 의미 입력과 적용 결과|
|---|---|
|B 게이트·SEC·WAS|레포 단위 gate_db/other_stack에는 API→실제 DB 연결·규정 본인 줄·스택 정보를 확인한다. 게이트만 통과한 미지원 스택의 하위 점수는 미확인이다. SEC4는 API별 자원 유형·대상 위치·로그인 사용자와 소유자 검사·검사 형태, WAS5는 목적과 적용 API 단위, 나머지는 각 템플릿의 구체적인 사실을 확인한다. 상한은 연관된 설정/동작이 실제 범위에 적용될 때만 기록한다.|
|B API·LOG|예컨대 API4는 ‘필드 지정 응답 / 모델 직접 반환 / DB 결과 없는 응답’을 선택한다. 같은 API의 근거여야 한다. API3·4·7의 `_units`에 개인별 pass/fail/exempt를 넣어 기존 비율을 계산한다. LOG6는 같은 수정의 버그·원인·회귀 테스트, 상한은 근거 종류와 실제 연결이 필요하다. `cat_backend_a.combine/item_final/var_score`, `cat_backend_b.compute`로 재계산한다. 2단계 가상 사용자도 해당 단위만 다시 적용한다.|
|F API·송수신·이벤트|`fe.api_url/api_file`은 요청별 HTTP 메서드와 정규 경로를 지정한다. BaaS는 SDK·테이블/컬렉션·동작을 기존 구분대로 쓴다. URL의 호스트·쿼리·인증 자료는 보관하지 않는다. `fe.data_io`는 같은 API의 로딩 표시와 사용자에게 보이는 오류/재시도 근거, `fe.events_file`은 실제 함수/인라인 등록 단위가 필요하다. 프로젝트·단위별 중복 제거, 웹/모바일 키, 레포별 기여, 남은 대기를 모두 갱신한다. ‘파일에 이벤트 n개’처럼 임의 수치를 받지 않는다.|
|A 연동·기법·기능·도구|`ai.integration`은 실제 본인 호출과 정규 제공자/API 종류, `ai.technique.*`는 허용된 기법과 이를 행한 사실, `ai.feature`는 해당 호출 결과를 쓰는 사용자 진입점, `ai.pr/tool_trace`는 실제 귀속·활동 근거다. 개인과 레포별 `pairs_by_repo/techs_by_repo/features_by_repo` 및 PR 단계·trace를 함께 갱신한다.|
|O·E·D와 L|배포는 실제 활성·귀속이 확인된 배포 단위 및 기존 날짜, DAG는 실재하는 고유 DAG들, 테이블은 프로젝트 안의 정규화된 정의 단위, DB 깊이는 기존 판정 조건과 근거가 필요하다. 지원된 기존 템플릿은 같은 계약으로 적용한다. 언어 커밋·기간 등에서 날짜·작성 기록이 빠지면 재수집한다.|

각 어댑터는 `variableId + optionId(template) + verdict + facts + semantic`의 조합을 검사한다. 카테고리가 여러 개일 때도 단위와 집계기를 지원하는 호환 규칙만 확정 가능하다. 의미 입력은 기술 사전 enum, 검증된 정규 경로, 명시적 단위 목록, 템플릿별 제한된 필드다. 입력한 의미가 관리자에게 보였던 어느 근거로부터 왔는지 남긴다. 공유하는 출력은 템플릿에서 허용된 의미값/근거 역할이다. 다른 회원의 경로 키·PR 번호·레포별 개수·값은 복사하지 않는다.

기존 모듈의 ‘내용 없는 yes’를 그대로 호출하면 DB에 가상 테이블, AI에 가상 제공자, DE에 가상 DAG 하나가 생길 수 있다. 관리자 결과는 유효한 단위가 있을 때만 반영한다. 명시적 미충족·적용 제외는 그 후보만 닫는다. 확인 대기가 남아 있을 때 양수는 확인된 부분을 유지하고, 아직 확인하지 못한 0은 계산에서 제외한다. 기술별 집계·백엔드 분모와 상한을 전체 집계와 함께 다시 낸다. ‘LLM 추출’ 대신 `admin` 또는 `auto` 출처를 해당 판정에 붙인다.

## 파일과 JSON 계약

모든 pathname은 `<CAREER_DATA_DIR>/lv-stat/review/` 아래다. 디렉터리는 0700, 파일은 0600. `ns`는 서버 namespace의 SHA-256 hex, `memberId`는 현재 namespace에서 검증한 불투명한 32 hex 핸들(기존 profileKey), `jobId/requestId`는 표준 UUID v4, `itemId/factId/decisionId`는 서버가 검증하는 불투명 키다. 공개 alias는 회원을 구분할 정도의 문자만 표시한다. JSON의 `schema`는 아래 이름 앞에 `lv-review-`, 뒤에 `/1`을 붙인다. 합성 예시는 도메인 형태만 보여 준다.

|파일·작성자|필수 필드|
|---|---|
|`ns/catalog.json` · worker|`catalog`: catalogRevision, categories[{code,label,variables:[{id,label,description,unit,dedupe,options:[{id,label,verdicts,semanticFields,requiredFactKinds}]}]}]. 표시명은 정해진 사전 문구를 쓴다.|
|`ns/members/<memberId>/<jobId>.json` · worker|`observation`: memberId, jobId, analyzedAt, catalogRevision, ruleRevision, summary[{category,unknown}], items[{itemId,itemRevision,category,observedVariable,optionId,reason,facts,sourceRefs,context,scope,localUnits}]. 실행·소유자 검증 후 사용. 각 fact는 id, kind, role, relation 및 안전한 출처 참조를 가진다. 현재 프로필과 jobId가 다른 관측은 과거 기록이다.|
|`ns/requests/<requestId>.json` · web|`request`: requestId, actor(인증 세션에서 결정), namespaceKey, submittedAt, command. command는 아래 HTTP 쓰기 허용 목록이다. 원자적 create-if-absent로 멱등 발행한다.|
|`ns/ledger.json` · worker|`ledger`: revision, decisions, receipts. 결정은 decisionId, revision, requestId, actor, at, memberId, jobId, itemId, variableId, optionId, verdict, semantic, selectedFactIds, scope, matcher, active, supersedes를 보존한다. 취소는 새 이력으로 추가한다. receipt는 memberId, jobId, requestId, commandDigest, state, code, decisionId, revision, targetJobId, observedJobId를 가진다(해당 없으면 null). 규칙·이력·재분석 의도·요청 ID를 한 원자적 기록으로 확정한다. 분석 시작은 이 판의 활성 규칙 사본을 작업 폴더에 고정한다.|
|`ns/members/<memberId>/<jobId>.json`의 적용 결과 · worker|`applications:[{itemId,decisionId,revision,source:"admin"\|"auto",effect:"applied"\|"needsEvidence"}]`. 전체 프로필에는 작업자가 쓴 판과 필요한 추적 정보만 둔다. 웹은 공개용 허용 목록으로 응답한다.|

조회용 `scope`는 `common|individual|unavailable`, 판정 요청의 `verdict`는 `accept|fail|exempt|needs_evidence`. 처리 상태는 `received|saved|queued|applied|needsEvidence|needsReanalysis|conflict|failed`. 항목 표시 상태는 `open|pending|applied|needsEvidence|needsReanalysis`, 상세 자료 상태는 `available|needsReanalysis`다. 판정의 `revision`은 namespace 원장의 단조 증가 정수, `itemRevision`은 한 실행의 관측 판 정수, `catalogRevision`은 내용에 결속된 문자열이다. 원장의 `revision`은 판정 저장·취소 때만 올리며 접수·대기·완료 영수증 변경 시 유지한다. 조회용 `ruleRevision`은 이 원장 판이고 초기값은 0이다.

각 option의 `semanticFields[]`는 `{key,type,required,allowed?}` 꼴이고 type은 `enum|enumList|routeList|unitList|flags`다. enum·flags의 허용값, 선택 단위의 역할 및 개수 제한은 **해당 option**에서 확정한다. method/path는 경로 틀 목록의 `{anchorFactId,method,path}`, AI 연동은 호출 근거에 묶인 단위 목록의 `{anchorFactId,provider,kind}`이다. 규칙판이 고정하는 다른 단위도 허용한 필드만 받는다. 개인 단위의 의미입력은 선택 사실과 결속하고 공통 판정 저장 시 anchor의 **역할과 검토 문맥**으로 치환한다. 새 관측 안에서 유일하게 대응하지 않으면 자동 매칭하지 않는다. 웹과 워커가 공유하는 버전별 합성 JSON 자료로 허용 및 거절 사례를 고정한다.

새 분석에서 같은 근거가 사라졌으면 `needsEvidence`와 `evidence_changed`를 반환한다. 정상 종료했더라도 어떤 항목이 어떻게 반영됐는지 application을 확인하지 못하면 ‘적용 완료’로 표시하지 않는다. 취소 시에는 새 프로필이 취소 이전 규칙을 미적용한 판으로 끝난 것을 확인한다. 개인 규칙은 같은 프로필 핸들·같은 분석 계정과, 재분석 때 확인 가능한 동일 관측/선택 근거에만 적용한다. 전체 공통 문맥을 특정할 수 없어도 개인 사례의 동일성·필요한 근거를 재확인할 수 있어야 한다.

## 관리자 HTTP 계약

기본 경로는 `/api/lv-stat/admin/review`이다. 모든 응답은 private, no-store. 스위치 off 404 → 미인증·게스트 401 → 일반 회원·데모 403을 검사한 다음 자료에 접근한다. POST는 기존 origin 검사도 한다. `memberRole`에 필요한 팀 DB 접근은 SELECT만 사용한다.

|메서드·경로|입력과 응답|
|---|---|
|GET `/members?offset`|offset 기본 0, 페이지 20. `{offset,pageSize,total,members:[{memberId,label,jobId,analyzedAt,newAnalysisPending,detailAvailability,counts}]}`. counts는 open/pending/needsEvidence/needsReanalysis, 알 수 없는 상세 수는 null이다. 실제 게시된 프로필을 namespace·소유자·파일 키와 대조한다.|
|GET `/variables`|현재 catalogRevision과 categories. 내부 규칙을 실행하거나 편집하는 입력은 없다.|
|GET `/items?memberId&jobId&offset` 또는 `&itemId`|목록은 memberId, jobId, catalogRevision, ruleRevision, detailAvailability, summary, offset, pageSize, total, items[{itemId,itemRevision,category,reason,state,title}]. 상세는 memberId, jobId, itemId, itemRevision, catalogRevision, ruleRevision, category, state, reason, title, scope, facts[{id,kind,label,sourceRefIds}], relations[{from,to,kind}], sources[{id,label,url}], choices[{variableId,optionId,availability,verdicts,semanticFields,factIds}], history. 원시 프로필이나 원장의 직렬화는 금지한다.|
|POST `/decisions`|연결 `{requestId,action:"link",memberId,jobId,itemId,expectedItemRevision,expectedRuleRevision,catalogRevision,variableId,optionId,verdict,selectedFactIds,semantic}`. 취소 `{requestId,action:"revoke",memberId,jobId,decisionId,expectedRuleRevision}`. 재수집 `{requestId,action:"reanalyse",memberId,jobId}`. 정상 접수 202로 아래 GET과 같은 영수증 DTO를 돌려준다.|
|GET `/decisions?requestId` 또는 `?memberId&offset`|처리 조회는 memberId, jobId, requestId, state, code, decisionId, revision, targetJobId, observedJobId. 이력은 memberId, jobId, offset/pageSize/total/events[{decisionId,revision,at,jobId,itemId,category,variableId,source,action,state,canRevoke}]. action은 판정 저장(link), 취소 사건(revoke), 실제 관측 적용(apply)을 구분한다. 취소 가능 여부만으로 취소 사건을 추측하지 않는다. 관리자 식별자와 원문 의미값은 투영하지 않는다.|

회원별 조회와 명령 접수 결과는 항상 `memberId, jobId`를 돌려준다. 이력 상단의 jobId는 조회 시의 게시된 실행, 이력 행의 jobId는 사건 당시 실행, 영수증의 jobId는 원래 명령이 지정한 실행이다. 초기 영수증의 `code,decisionId,revision,targetJobId,observedJobId`는 모두 null이다. `revision`은 해당 판정의 정수 판, 두 분석 ID는 UUID 또는 null이다. 관측 없는 옛 목록은 `catalogRevision:null,ruleRevision:<현재 정수>,detailAvailability:"needsReanalysis",items:[]`이며 상세 ID는 없다. 나열한 nullable 키는 응답에서 생략하지 않는다. 변수 목록의 catalogRevision은 항상 문자열이다. 공개 TypeScript DTO와 작업자 형식의 키·enum·nullable·실제 예제는 Task 1이 발행하는 `lv-stat/service/tests/fixtures/lv-review-contract.json`을 계약 기준으로 고정한다.

id 조합의 소유자 불일치·다른 namespace·없는 항목은 같은 404, 형식·추가 키는 400, 이전 판·동일 요청 키의 다른 본문은 409, 템플릿 비호환 의미/근거는 422, 접수 파일 쓰기 불가는 503이다. 후속 경합/실패는 영수증 상태와 제한된 사유로 준다. 같은 주체·requestId·같은 정규 명령의 재전송은 현재 판을 검사하기 전 원래 영수증을 돌려준다. 수신 시각은 멱등 비교에서 제외한다.

## 실행과 복구

1. worker가 기존 단일 작업자 잠금 안에서 요청을 확인한다. 기대 판·근거·소유권을 다시 검사하고 규칙, 이력, 영수증, 후속 분석 UUID를 원자 저장한다. 웹의 임시 파일 발행은 다른 요청을 덮어쓰지 않는다. 기록 교체는 동일 폴더 임시 파일의 fsync·replace를 사용한다. 재시작 시 처리 영수증을 기준으로 남은 재분석을 이어간다.
2. 현재 게시된 job과 회원이 선택한 최신 분석 계정을 검사한다. 최신 요청이 다른 계정으로 바뀌면 옛 근거로 새 분석을 만들지 않는다. 같은 계정에 진행 중인 작업이 이미 있으면 고정한 규칙 판이 맞을 때만 그 결과를 공유하고, 이전 판이면 이후 한 건만 예약한다. 규칙 변경을 합쳐 최종 활성 판으로 한 번 분석할 수 있다. 일반 웹의 `createJob`과 worker의 보정 재분석 enqueue는 같은 로컬 입장 잠금을 사용해 ‘회원당 진행 중 1, 전체 queued 20’과 파일 발행을 함께 보호한다. 용량이 차면 원장에는 saved로 남겨 다시 시도한다.
3. 잠금의 구현 제안은 전용 비공개 SQLite 파일의 짧은 `BEGIN IMMEDIATE`다. Node 내장 `node:sqlite`와 Python 표준 `sqlite3`로 큐 확인·파일 발행 동안만 잡고 정상/오류 때 연결을 닫는다. 실제 분석 작업·파일은 기존 jobs/worker가 담당한다. 결정에 저장한 고정 UUID를 사용해 큐 파일 발행 직후 중단돼도 같은 요청을 중복 생성하지 않는다.
4. 분석은 시작 시 고정한 활성 판을 phase 1, phase 2, 각 가상 사용자에 전달한다. 파생 결과를 새 jobId에 게시한 뒤에만 실제 적용을 기록한다. 옛 분석이 뒤늦게 새 프로필을 덮어쓸 수 없다. 보정 재분석이 실패하면 이전 확인값을 보존하고 사유를 보여 준다. 다른 회원은 다음 분석 때 새 판을 받는다. 공고의 본인 점수는 게시된 프로필로 계산하며 경쟁자 집계는 기존 60초 캐시를 따른다.

프로필 원본·work 보관 정책, 별도 공고 줄 매퍼의 writer와 잠금은 기존 계약을 따른다. 유료 LLM은 꺼 둔다. 테스트는 합성 자료와 로컬 임시 저장소로 실행하고 EC2 직접 접속·main 변경은 하지 않는다.
