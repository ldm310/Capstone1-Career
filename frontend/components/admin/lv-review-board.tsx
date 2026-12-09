"use client";

import { sensitiveReviewPart } from "@/lib/lv-review-sensitive";

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import type {
  ReviewCatalog,
  ReviewChoice,
  ReviewCommand,
  ReviewHistoryEvent,
  ReviewHistoryPage,
  ReviewItemDetail,
  ReviewItemPage,
  ReviewItemState,
  ReviewMember,
  ReviewMemberPage,
  ReviewOption,
  ReviewReason,
  ReviewReceipt,
  ReviewReceiptCode,
  ReviewSemantic,
  ReviewState,
  ReviewSemanticField,
  ReviewVariable,
  ReviewVerdict,
} from "@/types/lv-review";

const base = "/api/lv-stat/admin/review/";
const control =
  "w-full max-w-full min-w-0 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm";
const label = "grid min-w-0 gap-1 text-sm font-medium";
const card = "career-panel grid min-w-0 gap-4 p-4";
const secondary = "review-compare-button";
const states: Record<ReviewState | ReviewItemState, string> = {
  received: "접수 완료",
  saved: "판정 저장됨",
  queued: "재분석 대기",
  applied: "적용 완료",
  needsEvidence: "근거 필요",
  needsReanalysis: "재분석 필요",
  conflict: "변경 충돌",
  failed: "처리 실패",
  open: "미확인",
  pending: "처리 대기",
};
const reasons: Record<ReviewReason, string> = {
  s5_pending: "규칙으로 확인하지 못한 근거",
  source_missing: "고정된 출처 누락",
  authorship_unverified: "작성자 미확인",
  unsupported_meter: "지원하지 않는 측정 방식",
  candidate_omitted: "일부 후보 수집 생략",
  extract_failed: "근거 추출 실패",
  finalize_failed: "분석 마무리 실패",
  phase2_cut: "기술별 계산 시간 초과",
  context_incomplete: "관련 문맥 부족",
  evidence_changed: "재분석에서 근거 변경",
  legacy_profile: "이전 형식의 분석",
  unsupported_template: "지원하지 않는 규칙",
  sensitive_source: "보호 대상 출처",
};
const verdicts: Record<ReviewVerdict, string> = {
  accept: "인정",
  fail: "기준 미충족",
  exempt: "대상 제외",
  needs_evidence: "근거 필요",
};
const scopes = {
  common: "동일 근거·문맥에 공통 적용 가능",
  individual: "이 회원의 검증된 근거에만 적용 가능",
  unavailable: "귀속 또는 출처 근거 필요",
};
const receiptCodes: Record<ReviewReceiptCode, string> = {
  common_rule_conflict:
    "같은 근거에 공통 판정이 있습니다. 새로 판정하려면 기존 판정을 먼저 취소해 주세요.",
  stale_rule_revision: "다른 관리자가 규칙을 변경했습니다.",
  stale_observation: "선택한 근거가 변경됐습니다.",
  stale_catalog: "변수 규칙이 변경됐습니다.",
  account_changed: "분석 계정이 바뀌었습니다.",
  job_changed: "새 분석이 게시됐습니다.",
  queue_full: "분석 대기열이 가득 찼습니다.",
  job_failed: "재분석에 실패했습니다.",
  evidence_changed: "재분석에서 같은 근거를 확인하지 못했습니다.",
  decision_inactive: "이미 취소된 판정입니다.",
  invalid_command: "요청 형식을 확인해 주세요.",
  invalid_evidence: "유효한 출처가 필요합니다.",
  invalid_selection: "선택한 근거를 확인해 주세요.",
  invalid_semantic: "입력한 단위를 확인해 주세요.",
  incompatible_option: "호환되는 변수를 선택해 주세요.",
  insufficient_evidence: "판정에 필요한 근거가 부족합니다.",
  unrelated_evidence: "같은 범위의 근거를 선택해 주세요.",
  duplicate_unit: "같은 단위를 두 번 선택했습니다.",
  unbound_unit: "현재 분석의 단위에 연결되지 않았습니다.",
  inconsistent_verdict: "선택한 사실과 판정 결과가 일치하지 않습니다.",
  write_failed: "판정을 기록하지 못했습니다.",
  request_conflict: "같은 접수 번호로 다른 요청이 처리됐습니다.",
};
const names: Record<string, string> = {
  active_config: "활성 설정",
  active_use: "실제 사용",
  ai_activity: "AI 활동",
  assertion: "검증문",
  auth_check: "인증 검사",
  auth_flow: "인증 흐름",
  authored_backend: "본인 작성 백엔드",
  bugfix: "버그 수정",
  cache: "캐시",
  cause: "원인",
  component: "구성 요소",
  cookie_auth: "쿠키 인증",
  cors_config: "CORS 설정",
  credential_field: "인증정보 필드",
  credential_input: "인증정보 입력",
  credential_storage: "인증정보 보관",
  dag: "DAG",
  db_access: "DB 접근",
  db_write: "DB 쓰기",
  deployment: "배포",
  entrypoint: "진입점",
  error_ui: "사용자 오류 안내",
  event: "이벤트",
  exception_handler: "예외 처리",
  formatter: "포맷터",
  handler: "처리기",
  input: "입력",
  list_query: "목록 조회",
  loading: "로딩 표시",
  log_call: "로깅 호출",
  log_level: "로그 수준",
  logout: "로그아웃",
  merged_commit: "병합 커밋",
  other_user_request: "다른 사용자의 요청",
  owner_api: "소유자 확인 API",
  pull_request: "풀 리퀘스트",
  regression: "회귀 시험",
  request_id: "요청 식별자",
  request_input: "요청 입력",
  request_log: "요청 로그",
  retention: "보존 기간",
  role_check: "역할 확인",
  sensitive_field: "민감 필드",
  session_lifetime: "세션 수명",
  sql_execution: "SQL 실행",
  sql_use: "SQL 사용",
  stack: "기술 스택",
  storage_call: "저장소 호출",
  table: "테이블",
  technique: "기법",
  transaction: "트랜잭션",
  unsafe_config: "보호가 필요한 설정",
  validation: "유효성 검사",
  write_routes: "쓰기 경로",
  "operations.criterion": "DB 동작 기준",
  body: "본문",
  query: "쿼리",
  compare: "소유자 비교",
  owner_query: "소유자 조건 조회",
  guard: "접근 검사",
  preauthorize: "사전 권한 검사",
  owned: "소유 자원",
  self: "본인 자원",
  admin: "관리자",
  password_only: "비밀번호만 확인",
  connection: "연결",
  table_design: "테이블 설계",
  index: "색인",
  method: "HTTP 메서드",
  path: "정규 경로",
  sdk: "SDK",
  collection: "테이블·컬렉션 또는 서비스 대상",
  operation: "SDK 동작",
  provider: "제공자",
  kind: "종류",
  criterion: "인정 기준",
  shape: "응답 형태",
  cacheType: "캐시 종류",
  callType: "호출 종류",
  timeout: "시간 제한",
  failureHandling: "실패 처리",
  owner_check: "소유자 확인",
  target_in: "대상 위치",
  causeWhere: "원인 기록 위치",
  purpose: "목적",
  technology: "기술",
  routes: "HTTP 요청",
  baas: "BaaS 요청",
  units: "적용 단위",
  integrations: "AI 호출",
  operations: "DB 동작",
  deployments: "배포",
  handlers: "처리기",
  features: "사용자 진입점",
  requests: "요청",
  events: "이벤트",
  prs: "풀 리퀘스트",
  dags: "DAG",
  techniques: "기법",
  tables: "테이블",
  request: "요청 호출",
  ai_call: "AI 호출",
  external_call: "외부 호출",
  internal_destination: "내부 대상",
  timeout_absent: "시간 제한 미설정 확인",
  failure_absent: "실패 처리 부재 확인",
  failure_handler: "실패 처리",
  activation: "활성화",
  expiry: "만료",
  invalidation: "무효화",
  scope_coverage: "전체 범위 검토",
  tuning: "튜닝",
  counterexample: "반례",
  response: "응답",
  db_operation: "DB 동작",
  fields: "필드 지정 응답",
  model: "모델 직접 반환",
  no_db: "DB 결과 없음",
  yes: "확인",
  no: "미충족",
  unknown: "미확인",
  external: "외부",
  internal: "내부",
  db: "자체 DB",
  none: "없음",
};
const named = (key: string) => names[key] ?? key;
const choiceLabel = (field: string, key: string) =>
  field === "integrations" && key === "kind" ? "호출 종류" : named(key);
const stamp = (value: string) => new Date(value).toLocaleString("ko-KR");
type PropsOfMember = Pick<ReviewMember, "memberId" | "jobId">;
const sameOwner = (a: PropsOfMember, b: PropsOfMember) =>
  a.memberId === b.memberId && a.jobId === b.jobId;
function query(route: string, params: Record<string, string | number>) {
  return (
    route +
    "?" +
    new URLSearchParams(
      Object.entries(params).map(([k, v]) => [k, String(v)]),
    ).toString()
  );
}
class RequestError extends Error {
  constructor(readonly status: number) {
    super(
      (
        {
          401: "로그인이 필요합니다.",
          403: "관리자 권한이 필요합니다.",
          404: "선택한 자료를 찾을 수 없습니다.",
          409: "분석이나 판정이 변경됐습니다. 최신 자료를 확인해 주세요.",
          422: "선택한 근거와 입력이 규칙에 맞는지 확인해 주세요.",
        } as Record<number, string>
      )[status] ?? "자료를 불러오지 못했습니다.",
    );
  }
}
async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(base + url, { cache: "no-store", ...init });
  if (!response.ok) throw new RequestError(response.status);
  return response.json();
}
function useRead<T>(url: string | null, version: number) {
  const [result, set] = useState<{
    url: string;
    version: number;
    data?: T;
    error?: string;
  }>();
  useEffect(() => {
    if (!url) return;
    const abort = new AbortController();
    request<T>(url, { signal: abort.signal })
      .then((data) => {
        if (!abort.signal.aborted) set({ url, version, data });
      })
      .catch((err: unknown) => {
        if (!abort.signal.aborted)
          set({
            url,
            version,
            error:
              err instanceof RequestError
                ? err.message
                : "자료를 불러오지 못했습니다.",
          });
      });
    return () => abort.abort();
  }, [url, version]);
  return {
    data: result?.url === url ? result?.data : undefined,
    error: result?.url === url ? result?.error : undefined,
    loading: Boolean(
      url && (result?.url !== url || result?.version !== version),
    ),
  };
}
type Attempt = {
  command: ReviewCommand;
  phase:
    "sending" | "retryPost" | "polling" | "retryPoll" | "done" | "rejected";
  receipt?: ReviewReceipt;
  error?: string;
};
const pending = (a?: Attempt) =>
  !!a && a.phase !== "done" && a.phase !== "rejected";
const running = (s: ReviewState) =>
  s === "received" || s === "saved" || s === "queued";
function targetOf(command: ReviewCommand) {
  if (command.action === "link") return command.itemId;
  if (command.action === "revoke") return command.decisionId;
  return "";
}
function useCommands(selected: string, refresh: () => void) {
  // 회원을 바꿔도 응답 유실 시 처음 보낸 명령과 requestId를 그대로 복구한다.
  const live = useRef<Record<string, Attempt>>({});
  const [all, setAll] = useState<Record<string, Attempt>>({});
  const put = useCallback((a: Attempt) => {
    const next = { ...live.current, [a.command.requestId]: a };
    live.current = next;
    setAll(next);
  }, []);
  const attempts = Object.values(all).filter(
    (a) => a.command.memberId === selected,
  );
  const accept = useCallback(
    (command: ReviewCommand, r: ReviewReceipt) => {
      if (
        !sameOwner(command, r) ||
        r.requestId !== command.requestId ||
        !Object.hasOwn(states, r.state)
      )
        throw new Error("receipt mismatch");
      put({
        command,
        receipt: r,
        phase: running(r.state) ? "polling" : "done",
      });
    },
    [put],
  );
  const send = useCallback(
    async (command: ReviewCommand, retry = false) => {
      const previous = Object.values(live.current).find(
        (a) =>
          pending(a) &&
          sameOwner(a.command, command) &&
          a.command.action === command.action &&
          targetOf(a.command) === targetOf(command),
      );
      if (
        pending(previous) &&
        !(
          retry &&
          previous?.phase === "retryPost" &&
          previous.command === command
        )
      )
        return;
      put({ command, phase: "sending" });
      try {
        const r = await request<ReviewReceipt>("decisions", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(command),
        });
        accept(command, r);
        if (!running(r.state)) refresh();
      } catch (e) {
        const declined = e instanceof RequestError && e.status < 500;
        put({
          command,
          phase: declined ? "rejected" : "retryPost",
          error: declined ? e.message : "접수 결과를 확인하지 못했습니다.",
        });
        if (declined && (e.status === 409 || e.status === 404)) refresh();
      }
    },
    [put, accept, refresh],
  );
  const poll = useCallback(
    async (attempt: Attempt, signal: AbortSignal) => {
      const { command } = attempt;
      try {
        const receipt = await request<ReviewReceipt>(
          query("decisions", { requestId: command.requestId }),
          { signal },
        );
        if (signal.aborted) return;
        accept(command, receipt);
        if (receipt.state !== attempt.receipt?.state) refresh();
      } catch {
        if (!signal.aborted)
          put({
            ...attempt,
            phase: "retryPoll",
            error: "처리 상태를 조회하지 못했습니다.",
          });
      }
    },
    [put, accept, refresh],
  );
  return {
    attempts,
    send,
    poll,
    retry: (a: Attempt) => {
      if (a.phase === "retryPost") void send(a.command, true);
      else if (a.phase === "retryPoll")
        put({ ...a, phase: "polling", error: undefined });
    },
  };
}
function Notice({
  error,
  loading,
  retry,
}: {
  error?: string;
  loading?: boolean;
  retry: () => void;
}) {
  return error ? (
    <p role="alert">
      {error}{" "}
      <button type="button" className={secondary} onClick={retry}>
        다시 불러오기
      </button>
    </p>
  ) : loading ? (
    <p role="status">불러오는 중…</p>
  ) : null;
}
function Pager({
  name,
  page,
  move,
}: {
  name: string;
  page: { offset: number; pageSize: number; total: number };
  move: (offset: number) => void;
}) {
  if (page.total <= page.pageSize && !page.offset) return null;
  return (
    <nav
      aria-label={name + " 페이지"}
      className="flex flex-wrap items-center gap-3 text-sm"
    >
      <button
        className={secondary}
        disabled={!page.offset}
        onClick={() => move(Math.max(0, page.offset - page.pageSize))}
      >
        이전 {name}
      </button>
      <span>
        전체 {page.total}건 중 {Math.min(page.offset + 1, page.total)}–
        {Math.min(page.offset + page.pageSize, page.total)}
      </span>
      <button
        className={secondary}
        disabled={page.offset + page.pageSize >= page.total}
        onClick={() => move(page.offset + page.pageSize)}
      >
        다음 {name}
      </button>
    </nav>
  );
}
function Catalog({ catalog }: { catalog: ReviewCatalog }) {
  const [code, setCode] = useState(""),
    [variableId, setVariable] = useState("");
  const cat =
    catalog.categories.find((c) => c.code === code) ?? catalog.categories[0];
  const variable =
    cat?.variables.find((v) => v.id === variableId) ?? cat?.variables[0];
  if (!cat) return null;
  return (
    <section className={card} aria-label="변수 규칙">
      <h3>카테고리별 변수 규칙</h3>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className={label}>
          카테고리 선택
          <select
            className={control}
            value={cat.code}
            onChange={(e) => {
              setCode(e.target.value);
              setVariable("");
            }}
          >
            {catalog.categories.map((c) => (
              <option key={c.code} value={c.code}>
                {c.label}
              </option>
            ))}
          </select>
        </label>
        {variable && (
          <label className={label}>
            변수 선택
            <select
              className={control}
              value={variable.id}
              onChange={(e) => setVariable(e.target.value)}
            >
              {cat.variables.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.label}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      {variable && (
        <>
          <Rule variable={variable} />
          {variable.options.length > 0 ? (
            <ul className="grid gap-2">
              {variable.options.map((o) => (
                <li key={o.id}>
                  <strong>{o.label}</strong>
                  <p>필요 근거 · {o.requiredFactKinds.map(named).join(", ")}</p>
                  {o.semanticFields.length > 0 && (
                    <p>
                      판정 입력 ·{" "}
                      {o.semanticFields.map((f) => named(f.key)).join(", ")}
                    </p>
                  )}
                  {Object.entries(o.conditionalFactKinds ?? {}).map(
                    ([k, v]) => (
                      <p key={k}>
                        {k.split(":").map(named).join(" · ")} —{" "}
                        {v.map(named).join(", ")}
                      </p>
                    ),
                  )}
                </li>
              ))}
            </ul>
          ) : (
            <p>분석기가 계산하는 변수입니다.</p>
          )}
        </>
      )}
    </section>
  );
}
function Rule({ variable }: { variable: ReviewVariable }) {
  return (
    <div className="grid gap-1 text-sm">
      <p>{variable.description}</p>
      <p>
        용도 ·{" "}
        {
          {
            score: "LV 계산",
            gate: "계산 대상 확인",
            component: "세부 항목 판정",
            cap: "점수 상한",
            derived: "계산된 값",
            supplemental: "부가 근거",
            posting: "공고별 기술 판정",
          }[variable.usage]
        }
      </p>
      <p>인정 단위 · {variable.unit}</p>
      <p>중복 기준 · {variable.dedupe}</p>
    </div>
  );
}
function safeUrl(raw: string) {
  try {
    const u = new URL(raw);
    if (
      u.origin !== "https://github.com" ||
      u.username ||
      u.password ||
      u.search
    )
      return false;
    const ref =
      /^\/[\w.-]+\/[\w.-]+\/(commit|blob)\/[a-f0-9]{40}(?:\/(.+))?$/.exec(
        u.pathname,
      );
    if (!ref) return false;
    if (ref[1] === "commit") return !ref[2] && !u.hash;
    if (!ref[2] || !/^#L[1-9]\d*(?:-L[1-9]\d*)?$/.test(u.hash)) return false;
    return ref[2].split("/").every((encoded) => {
      const part = decodeURIComponent(encoded);
      return (
        part &&
        part !== "." &&
        part !== ".." &&
        !/[\\/:%?#]/.test(part) &&
        !/^(?:\.env|\.git$|\.ssh$|\.aws$|\.npmrc$|\.netrc$|\.pypirc$|id_rsa$|id_ed25519$)/i.test(
          part,
        ) &&
        !/\.(?:pem|key|p12|pfx|jks|keystore)$/i.test(part) &&
        !sensitiveReviewPart.test(part)
      );
    });
  } catch {
    return false;
  }
}

function History({
  events,
  catalog,
  canAct,
  revoking,
  revoke,
}: {
  events: ReviewHistoryEvent[];
  catalog: ReviewCatalog;
  canAct: boolean;
  revoking?: (id: string) => boolean;
  revoke?: (id: string) => void;
}) {
  if (!events.length) return <p>판정 이력이 없습니다.</p>;
  return (
    <ul className="grid gap-3">
      {events.map((event, i) => {
        const variable = catalog.categories
          .find((c) => c.code === event.category)
          ?.variables.find((v) => v.id === event.variableId);
        return (
          <li
            key={[
              event.decisionId,
              event.jobId,
              event.revision,
              event.source,
              i,
            ].join("/")}
            className="flex flex-wrap items-center gap-3"
          >
            <span>
              {variable?.label ?? event.variableId} ·{" "}
              {event.action === "apply"
                ? {
                    llm: "LLM 추출",
                    auto: "자동 근거 적용",
                    admin: "관리자 근거 적용",
                  }[event.source]
                : event.action === "revoke"
                  ? "판정 취소"
                  : "판정 저장"}{" "}
              · {states[event.state]}
            </span>
            <small>
              {stamp(event.at)}
              {event.source !== "llm" && ` · 규칙 ${event.revision}판`}
            </small>
            {event.canRevoke && revoke && (
              <button
                type="button"
                className={secondary}
                disabled={!canAct || revoking?.(event.decisionId)}
                onClick={() => revoke(event.decisionId)}
              >
                판정 취소
              </button>
            )}
          </li>
        );
      })}
    </ul>
  );
}
type Fact = ReviewItemDetail["facts"][number];
function factLabels(facts: Fact[]): Fact[] {
  return facts.map((f, i) => ({
    ...f,
    label:
      "관측 " +
      (i + 1) +
      " · " +
      (f.label === named(f.kind) ? f.label : f.label + " · " + named(f.kind)),
  }));
}
const fieldName = (...segments: string[]) => segments.join("/");
function Select({
  title,
  name,
  allowed,
}: {
  title: string;
  name: string;
  allowed: string[];
}) {
  return (
    <label className={label}>
      {title}
      <select
        name={name}
        className={control}
        aria-label={title}
        defaultValue=""
        required
      >
        <option value="" disabled>
          선택하세요
        </option>
        {allowed.map((v) => (
          <option key={v} value={v}>
            {named(v)}
          </option>
        ))}
      </select>
    </label>
  );
}
function BaasUnit({
  fact,
  name,
  groups,
}: {
  fact: Fact;
  name: string;
  groups: NonNullable<ReviewOption["sdkTargetOperations"]>;
}) {
  const [sdk, setSdk] = useState(""),
    [target, setTarget] = useState("");
  const group = groups[sdk],
    prefix = target.includes(":") ? target.split(":")[0] + ":" : target;
  const special = group && Object.hasOwn(group, prefix) ? group[prefix] : [];
  const ops =
    group && target
      ? [
          ...new Set([
            ...(target.includes(":") ? [] : group.collection),
            ...special,
          ]),
        ]
      : [];
  const operationName = fieldName(name, fact.id, "operation");
  return (
    <fieldset className="grid min-w-0 gap-2 rounded-md border border-slate-200 p-3">
      <legend>{fact.label}</legend>
      <label className={label}>
        SDK
        <select
          aria-label="SDK"
          className={control}
          required
          name={fieldName(name, fact.id, "sdk")}
          value={sdk}
          onChange={(e) => setSdk(e.target.value)}
        >
          <option value="" disabled>
            선택하세요
          </option>
          {Object.keys(groups).map((v) => (
            <option key={v} value={v}>
              {v}
            </option>
          ))}
        </select>
      </label>
      <label className={label}>
        {named("collection")}
        <input
          className={control}
          name={fieldName(name, fact.id, "collection")}
          value={target}
          onChange={(e) => setTarget(e.target.value)}
          required
          maxLength={97}
          autoComplete="off"
        />
      </label>
      {sdk === "supabase" && target === "auth" ? (
        <label className={label}>
          {named("operation")}
          <input
            className={control}
            name={operationName}
            list={operationName}
            required
            maxLength={48}
            autoComplete="off"
          />
          <datalist id={operationName}>
            {ops.map((v) => (
              <option key={v} value={v} />
            ))}
          </datalist>
          <small>고정 출처에서 확인한 인증 메서드를 입력하세요.</small>
        </label>
      ) : (
        <Select
          key={sdk + "/" + target}
          title={named("operation")}
          name={operationName}
          allowed={ops}
        />
      )}
    </fieldset>
  );
}
function SemanticInput({
  field,
  facts,
  option,
}: {
  field: ReviewSemanticField;
  facts: Fact[];
  option?: ReviewOption;
}) {
  const { key, allowed } = field;
  if (Array.isArray(allowed)) {
    if (field.type === "enum")
      return <Select title={named(key)} name={key} allowed={allowed} />;
    return (
      <fieldset className="grid gap-2">
        <legend>{named(key)}</legend>
        {allowed.map((v) =>
          field.type === "flags" ? (
            <Select
              key={v}
              title={named(v)}
              name={fieldName(key, v)}
              allowed={["yes", "no"]}
            />
          ) : (
            <label key={v}>
              <input type="checkbox" name={key} value={v} /> {named(v)}
            </label>
          ),
        )}
      </fieldset>
    );
  }
  const anchors = facts.filter((f) => f.kind === allowed.anchorKind);
  return (
    <fieldset className="grid min-w-0 gap-2">
      <legend>
        {named(key)} · {allowed.min}~{allowed.max}개
      </legend>
      {!anchors.length && (
        <p>위에서 {named(allowed.anchorKind)} 근거를 선택하세요.</p>
      )}
      {anchors.map((f) =>
        key === "baas" && option?.sdkTargetOperations ? (
          <BaasUnit
            key={f.id}
            fact={f}
            name={key}
            groups={option.sdkTargetOperations}
          />
        ) : (
          <fieldset
            key={f.id}
            className="grid min-w-0 gap-2 rounded-md border border-slate-200 p-3"
          >
            <legend>{f.label}</legend>
            {Object.entries(allowed.enums ?? {}).map(([k, values]) => {
              const name = fieldName(key, f.id, k);
              return allowed.boundEnums?.[k] ? (
                <label key={k} className={label}>
                  {choiceLabel(key, k)}
                  <input
                    className={control}
                    name={name}
                    list={name}
                    required
                    maxLength={48}
                    autoComplete="off"
                  />
                  <datalist id={name}>
                    {values.map((v) => (
                      <option key={v} value={v} />
                    ))}
                  </datalist>
                  <small>근거에서 확인한 실제 SDK 메서드를 입력하세요.</small>
                </label>
              ) : (
                <Select
                  key={k}
                  name={name}
                  title={choiceLabel(key, k)}
                  allowed={values}
                />
              );
            })}
            {(allowed.identifiers ?? []).map((k) => (
              <label key={k} className={label}>
                {choiceLabel(key, k)}
                <input
                  name={fieldName(key, f.id, k)}
                  className={control}
                  required
                  autoComplete="off"
                  maxLength={k === allowed.targetIdentifier ? 97 : 48}
                />
              </label>
            ))}
            {field.type === "routeList" && (
              <label className={label}>
                정규 경로
                <input
                  className={control}
                  name={fieldName(key, f.id, "path")}
                  placeholder="/items/{x}"
                  maxLength={240}
                  required
                  autoComplete="off"
                />
                <small>
                  호스트와 쿼리 문자열은 빼고, 변하는 구간은 {"{x}"}로 적으세요.
                </small>
              </label>
            )}
          </fieldset>
        ),
      )}
    </fieldset>
  );
}
function semanticValues(
  fields: ReviewSemanticField[],
  data: FormData,
  facts: Fact[],
) {
  const out: ReviewSemantic = {};
  for (const field of fields) {
    const { key, allowed } = field;
    if (
      !field.required &&
      data.get("unitMode") !== key &&
      !data.has("use/" + key)
    )
      continue;
    if (Array.isArray(allowed)) {
      if (field.type === "enum") out[key] = String(data.get(key) ?? "");
      else if (field.type === "enumList") {
        const selected = data.getAll(key).map(String);
        if (!selected.length)
          throw new Error(named(key) + " 항목을 선택하세요.");
        out[key] = selected;
      } else
        out[key] = Object.fromEntries(
          allowed.map((k) => [k, data.get(fieldName(key, k)) === "yes"]),
        );
      continue;
    }
    const anchors = facts.filter((f) => f.kind === allowed.anchorKind);
    if (anchors.length < allowed.min || anchors.length > allowed.max)
      throw new Error(
        named(allowed.anchorKind) +
          " 근거를 " +
          allowed.min +
          "~" +
          allowed.max +
          "개 선택하세요.",
      );
    const keys = [
      ...Object.keys(allowed.enums ?? {}),
      ...(allowed.identifiers ?? []),
      ...(field.type === "routeList" ? ["path"] : []),
    ];
    out[key] = anchors.map((f) => {
      const row: { anchorFactId: string; [key: string]: string } = {
        anchorFactId: f.id,
      };
      for (const k of keys)
        row[k] = String(data.get(fieldName(key, f.id, k)) ?? "").trim();
      return row;
    });
  }
  return out;
}
function SemanticEditor({
  fields,
  facts,
  option,
}: {
  fields: ReviewSemanticField[];
  facts: Fact[];
  option?: ReviewOption;
}) {
  const routes =
    fields.some((f) => f.key === "routes") &&
    fields.some((f) => f.key === "baas");
  const [mode, setMode] = useState("routes"),
    [optional, setOptional] = useState<string[]>([]);
  return (
    <div className="grid gap-3">
      {routes && (
        <label className={label}>
          인정 단위
          <select
            className={control}
            name="unitMode"
            value={mode}
            onChange={(e) => setMode(e.target.value)}
          >
            {fields.map((f) => (
              <option key={f.key} value={f.key}>
                {named(f.key)}
              </option>
            ))}
          </select>
        </label>
      )}
      {fields.map((f) => (
        <div key={f.key}>
          {!routes && !f.required && (
            <label>
              <input
                type="checkbox"
                name={"use/" + f.key}
                checked={optional.includes(f.key)}
                onChange={(e) =>
                  setOptional(
                    e.target.checked
                      ? [...optional, f.key]
                      : optional.filter((k) => k !== f.key),
                  )
                }
              />{" "}
              {named(f.key)} 입력
            </label>
          )}
          {(f.required ||
            (routes ? mode === f.key : optional.includes(f.key))) && (
            <SemanticInput field={f} facts={facts} option={option} />
          )}
        </div>
      ))}
    </div>
  );
}
function LinkForm({
  detail,
  catalog,
  blocked,
  send,
}: {
  detail: ReviewItemDetail;
  catalog: ReviewCatalog;
  blocked: boolean;
  send: (cmd: ReviewCommand) => void;
}) {
  const [chosen, setChoice] = useState(0);
  const variables =
    catalog.categories.find((c) => c.code === detail.category)?.variables ?? [];
  const rule = (choice: ReviewChoice) =>
    variables.find(
      (v) =>
        v.id === choice.variableId &&
        v.options.some((o) => o.id === choice.optionId),
    );
  const choice = detail.choices[chosen],
    variable = choice && rule(choice);
  if (!choice || !variable)
    return (
      <p>연결할 수 있는 변수 규칙이 없습니다. 근거를 다시 수집해 주세요.</p>
    );
  return (
    <div className="grid gap-3">
      <label className={label}>
        연결할 규칙
        <select
          className={control}
          value={chosen}
          onChange={(e) => setChoice(Number(e.target.value))}
        >
          {detail.choices.map((c, i) => {
            const v = rule(c);
            return (
              <option key={c.variableId + "/" + c.optionId} value={i}>
                {v?.label} ·{" "}
                {v?.options.find((o) => o.id === c.optionId)?.label ??
                  c.optionId}
              </option>
            );
          })}
        </select>
      </label>
      <Rule variable={variable} />
      <Decision
        key={choice.variableId + "/" + choice.optionId}
        choice={choice}
        detail={detail}
        variable={variable}
        blocked={blocked}
        send={send}
      />
    </div>
  );
}
function Decision({
  choice,
  detail,
  variable,
  blocked,
  send,
}: {
  choice: ReviewChoice;
  detail: ReviewItemDetail;
  variable: ReviewVariable;
  blocked: boolean;
  send: (cmd: ReviewCommand) => void;
}) {
  const [verdict, setVerdict] = useState<ReviewVerdict | "">(""),
    [ids, setIds] = useState<string[]>([]),
    [error, setError] = useState("");
  const opt = variable.options.find((o) => o.id === choice.optionId);
  const facts = factLabels(detail.facts).filter((f) =>
    choice.factIds.includes(f.id),
  );
  const selected = facts.filter((f) => ids.includes(f.id));
  const typed =
    verdict &&
    verdict !== "needs_evidence" &&
    (verdict !== "fail" ||
      ["API4.response_shape", "API7.external_call", "sec4_api"].includes(
        choice.optionId,
      ));
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError("");
    if (blocked || !detail.catalogRevision || !verdict) return;
    if (verdict !== "needs_evidence" && !selected.length) {
      setError("판정을 뒷받침하는 근거를 선택하세요.");
      return;
    }
    try {
      const semantic = typed
        ? semanticValues(
            choice.semanticFields,
            new FormData(e.currentTarget),
            selected,
          )
        : {};
      send({
        requestId: crypto.randomUUID(),
        action: "link",
        memberId: detail.memberId,
        jobId: detail.jobId,
        itemId: detail.itemId,
        expectedItemRevision: detail.itemRevision,
        expectedRuleRevision: detail.ruleRevision,
        catalogRevision: detail.catalogRevision,
        variableId: choice.variableId,
        optionId: choice.optionId,
        verdict,
        selectedFactIds: selected.map((f) => f.id),
        semantic,
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : "판정 입력을 확인하세요.");
    }
  }
  return (
    <form onSubmit={submit}>
      <fieldset className="grid min-w-0 gap-4" disabled={blocked}>
        {opt && (
          <p>필요 근거 · {opt.requiredFactKinds.map(named).join(", ")}</p>
        )}
        {choice.availability === "needsEvidence" && (
          <p>확정에 필요한 관측이 부족합니다.</p>
        )}
        <label className={label}>
          판정 결과
          <select
            className={control}
            value={verdict}
            required
            onChange={(e) => {
              setVerdict(e.target.value as ReviewVerdict);
              setError("");
            }}
          >
            <option value="" disabled>
              선택하세요
            </option>
            {choice.verdicts.map((v) => (
              <option key={v} value={v}>
                {verdicts[v]}
              </option>
            ))}
          </select>
        </label>
        <fieldset className="grid gap-2">
          <legend>판정 근거 선택</legend>
          {facts.map((f) => (
            <label key={f.id}>
              <input
                type="checkbox"
                checked={ids.includes(f.id)}
                onChange={(e) =>
                  setIds(
                    e.target.checked
                      ? [...ids, f.id]
                      : ids.filter((id) => id !== f.id),
                  )
                }
              />{" "}
              {f.label}
            </label>
          ))}
          {!facts.length && <p>선택할 관측이 없습니다.</p>}
        </fieldset>
        {typed && (
          <SemanticEditor
            key={verdict}
            option={opt}
            fields={choice.semanticFields}
            facts={selected}
          />
        )}
        {error && <p role="alert">{error}</p>}
        <button
          className={secondary + " justify-self-start"}
          type="submit"
          disabled={!verdict}
        >
          판정 저장
        </button>
      </fieldset>
    </form>
  );
}
function Detail({
  detail,
  catalog,
  blocked,
  send,
}: {
  detail: ReviewItemDetail;
  catalog: ReviewCatalog;
  blocked: boolean;
  send: (cmd: ReviewCommand) => void;
}) {
  const facts = factLabels(detail.facts);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    heading.current?.focus();
  }, [detail.itemId]);
  return (
    <section className={card} aria-label="근거 상세">
      <h3 ref={heading} tabIndex={-1}>
        {detail.title}
      </h3>
      <p>
        {states[detail.state]} · {reasons[detail.reason]}
      </p>
      <p>작성·적용 범위 · {scopes[detail.scope]}</p>
      {detail.facts.length > 0 && (
        <ul className="grid gap-2">
          {facts.map((f) => (
            <li key={f.id}>
              <span>{f.label}</span>
              {detail.sources
                .filter((s) => f.sourceRefIds.includes(s.id) && safeUrl(s.url))
                .map((s) => (
                  <a
                    className="ml-2 underline"
                    key={s.id}
                    href={s.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    referrerPolicy="no-referrer"
                  >
                    {s.label}
                  </a>
                ))}
            </li>
          ))}
        </ul>
      )}
      {detail.relations.length > 0 && (
        <ul aria-label="관측 관계">
          {detail.relations.map((r, i) => (
            <li key={i}>
              {facts.find((f) => f.id === r.from)?.label} ·{" "}
              {facts.find((f) => f.id === r.to)?.label} ·{" "}
              {r.kind === "same_context" ? "같은 문맥" : r.kind}
            </li>
          ))}
        </ul>
      )}
      {catalog.catalogRevision === detail.catalogRevision ? (
        <LinkForm
          detail={detail}
          catalog={catalog}
          blocked={blocked}
          send={send}
        />
      ) : (
        <p>변수 규칙이 변경됐습니다. 최신 근거를 다시 수집해 주세요.</p>
      )}
      {detail.history.length > 0 && (
        <details>
          <summary>이 근거의 판정 이력</summary>
          <History events={detail.history} catalog={catalog} canAct={false} />
        </details>
      )}
    </section>
  );
}
function Receipt({
  attempt,
  retry,
  poll,
  jobId,
  catalog,
}: {
  catalog?: ReviewCatalog;
  poll: (a: Attempt, signal: AbortSignal) => Promise<void>;
  attempt: Attempt;
  retry: () => void;
  jobId: string;
}) {
  useEffect(() => {
    if (attempt.phase !== "polling") return;
    const abort = new AbortController();
    const timer = window.setTimeout(
      () => void poll(attempt, abort.signal),
      1200,
    );
    return () => {
      abort.abort();
      window.clearTimeout(timer);
    };
  }, [attempt, poll]);
  const cmd = attempt.command;
  const option =
    cmd.action === "link"
      ? catalog?.categories
          .flatMap((c) => c.variables)
          .find(
            (v) =>
              v.id === cmd.variableId &&
              v.options.some((o) => o.id === cmd.optionId),
          )
          ?.options.find((o) => o.id === cmd.optionId)
      : undefined;
  const r = attempt.receipt;
  const action = { link: "판정", revoke: "판정 취소", reanalyse: "재분석" }[
    attempt.command.action
  ];
  const title =
    attempt.phase === "sending" ? "접수 중" : r ? states[r.state] : "";
  return (
    <div className="review-policy grid gap-2" role="status" aria-live="polite">
      <strong>
        {attempt.command.jobId !== jobId ? "이전 분석의 " : ""}
        {option ? option.label + " · " : ""}
        {action} {title}
      </strong>
      {r?.code && <span>{receiptCodes[r.code]}</span>}
      {attempt.error && <span>{attempt.error}</span>}
      {attempt.phase === "retryPost" && (
        <button className={secondary} onClick={retry}>
          같은 요청 다시 보내기
        </button>
      )}
      {attempt.phase === "retryPoll" && (
        <button className={secondary} onClick={retry}>
          처리 상태 다시 조회
        </button>
      )}
    </div>
  );
}
function Member({
  member,
  catalog,
  version,
  refresh,
  attempts,
  blocked,
  send,
}: {
  member: ReviewMember;
  catalog?: ReviewCatalog;
  attempts: Attempt[];
  version: number;
  refresh: () => void;
  blocked: boolean;
  send: (cmd: ReviewCommand) => void;
}) {
  const [offset, move] = useState(0),
    [historyOffset, moveHistory] = useState(0),
    [itemId, selectItem] = useState("");
  const owner = { memberId: member.memberId, jobId: member.jobId };
  const list = useRead<ReviewItemPage>(
    query("items", { ...owner, offset }),
    version,
  );
  const page = list.data && sameOwner(list.data, owner) ? list.data : undefined;
  const chosen = page?.items.find((i) => i.itemId === itemId);
  const detail = useRead<ReviewItemDetail>(
    chosen ? query("items", { ...owner, itemId }) : null,
    version,
  );
  const current =
    chosen &&
    detail.data &&
    sameOwner(detail.data, owner) &&
    detail.data.itemId === itemId &&
    detail.data.itemRevision === chosen.itemRevision &&
    detail.data.ruleRevision === page?.ruleRevision
      ? detail.data
      : undefined;
  const log = useRead<ReviewHistoryPage>(
    query("decisions", { memberId: member.memberId, offset: historyOffset }),
    version,
  );
  const history = log.data && sameOwner(log.data, owner) ? log.data : undefined;
  const lock = blocked || list.loading || !!list.error;
  const busy = (action: ReviewCommand["action"], target = "") =>
    attempts.some(
      (a) =>
        pending(a) &&
        sameOwner(a.command, member) &&
        a.command.action === action &&
        targetOf(a.command) === target,
    );
  const categoryName = (code: string) =>
    catalog?.categories.find((c) => c.code === code)?.label ?? code;
  return (
    <section className="grid min-w-0 gap-4" aria-label={member.label + " 분석"}>
      <div className={card}>
        <div>
          <h2>{member.label}의 분석</h2>
          <p>게시된 분석 · {stamp(member.analyzedAt)}</p>
          {member.newAnalysisPending && <p>새 분석 진행 중</p>}
        </div>
        <Notice {...list} retry={refresh} />
        {page && (
          <>
            <div>
              <h3>카테고리별 미확인 변수·하위 항목 수</h3>
              <ul className="mt-2 flex flex-wrap gap-2">
                {page.summary.map((s) => (
                  <li
                    className="rounded-md bg-slate-100 px-2 py-1 text-sm"
                    key={s.category}
                  >
                    {categoryName(s.category)} {s.unknown}개
                  </li>
                ))}
              </ul>
            </div>
            {page.detailAvailability === "needsReanalysis" ? (
              <p>상세 근거를 보려면 재분석이 필요합니다.</p>
            ) : (
              <>
                <h3>검토할 근거</h3>
                {page.items.length ? (
                  <ul className="grid gap-2">
                    {page.items.map((item) => (
                      <li
                        key={item.itemId}
                        className="flex flex-wrap items-center gap-2"
                      >
                        <button
                          className={secondary}
                          type="button"
                          aria-pressed={itemId === item.itemId}
                          onClick={() => selectItem(item.itemId)}
                        >
                          {item.title}
                        </button>
                        <small>
                          {categoryName(item.category)} · {states[item.state]} ·{" "}
                          {reasons[item.reason]}
                        </small>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p>수집된 개별 근거가 없습니다.</p>
                )}
                <Pager
                  name="근거"
                  page={page}
                  move={(n) => {
                    move(n);
                    selectItem("");
                  }}
                />
              </>
            )}
            <button
              className={secondary + " justify-self-start"}
              disabled={lock || busy("reanalyse")}
              onClick={() =>
                send({
                  ...owner,
                  requestId: crypto.randomUUID(),
                  action: "reanalyse",
                })
              }
            >
              재분석 요청
            </button>
          </>
        )}
      </div>
      {catalog && <Catalog catalog={catalog} />}
      {chosen && (
        <>
          <Notice {...detail} retry={refresh} />
          {current && catalog ? (
            <Detail
              key={[
                current.itemId,
                current.itemRevision,
                current.ruleRevision,
                current.catalogRevision,
              ].join("/")}
              detail={current}
              catalog={catalog}
              blocked={lock || detail.loading || busy("link", current.itemId)}
              send={send}
            />
          ) : detail.data && !detail.loading && !detail.error ? (
            <p>
              분석 정보가 바뀌었습니다.{" "}
              <button className={secondary} onClick={refresh}>
                최신 자료 조회
              </button>
            </p>
          ) : null}
        </>
      )}
      <section className={card} aria-label="회원 판정 이력">
        <h3>회원 판정 이력</h3>
        <Notice {...log} retry={refresh} />
        {history && catalog && (
          <>
            <History
              events={history.events}
              catalog={catalog}
              canAct={!lock && !log.loading && !!page}
              revoking={(id) => busy("revoke", id)}
              revoke={(decisionId) => {
                if (page)
                  send({
                    ...owner,
                    action: "revoke",
                    requestId: crypto.randomUUID(),
                    decisionId,
                    expectedRuleRevision: page.ruleRevision,
                  });
              }}
            />
            <Pager name="이력" page={history} move={moveHistory} />
          </>
        )}
      </section>
    </section>
  );
}
export function LvReviewBoard() {
  const [version, setVersion] = useState(0),
    [offset, move] = useState(0),
    [selected, select] = useState("");
  const refresh = useCallback(() => setVersion((v) => v + 1), []);
  const members = useRead<ReviewMemberPage>(
    query("members", { offset }),
    version,
  );
  const catalog = useRead<ReviewCatalog>("variables", version);
  const { attempts, send, retry, poll } = useCommands(selected, refresh);
  const member = members.data?.members.find((m) => m.memberId === selected);
  useEffect(() => {
    const focus = () => refresh();
    window.addEventListener("focus", focus);
    const interval = window.setInterval(() => {
      if (document.visibilityState === "visible") refresh();
    }, 30000);
    return () => {
      window.removeEventListener("focus", focus);
      window.clearInterval(interval);
    };
  }, [refresh]);
  return (
    <section className="extraction-review" aria-label="회원별 미확인 근거">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1>회원별 미확인 근거</h1>
          <p>게시된 분석에서 확인하지 못한 항목을 검토합니다.</p>
        </div>
        <button className={secondary} type="button" onClick={refresh}>
          새로고침
        </button>
      </header>
      <div className={card}>
        <h2>회원 선택</h2>
        <Notice {...members} retry={refresh} />
        {members.data && (
          <>
            {members.data.members.length ? (
              <ul className="grid gap-3 sm:grid-cols-2">
                {members.data.members.map((m) => (
                  <li
                    key={m.memberId}
                    className="grid min-w-0 gap-1 rounded-lg border border-slate-200 p-3"
                  >
                    <button
                      className={secondary + " justify-self-start"}
                      aria-pressed={m.memberId === selected}
                      onClick={() => select(m.memberId)}
                    >
                      {m.label}
                    </button>
                    <small>최근 분석 · {stamp(m.analyzedAt)}</small>
                    <small>
                      {Object.entries(m.counts)
                        .map(
                          ([k, v]) =>
                            states[k as ReviewItemState] +
                            " " +
                            (v === null ? "미수집" : v + "건"),
                        )
                        .join(" · ")}
                    </small>
                    {m.newAnalysisPending && <small>새 분석 진행 중</small>}
                  </li>
                ))}
              </ul>
            ) : (
              <p>게시된 회원 분석이 없습니다.</p>
            )}
            <Pager
              name="회원"
              page={members.data}
              move={(n) => {
                move(n);
                select("");
              }}
            />
          </>
        )}
      </div>
      {member && (
        <>
          {attempts.map((attempt) => (
            <Receipt
              key={attempt.command.requestId}
              catalog={catalog.data}
              attempt={attempt}
              jobId={member.jobId}
              retry={() => retry(attempt)}
              poll={poll}
            />
          ))}
          <Notice {...catalog} retry={refresh} />
          <Member
            key={member.memberId + "/" + member.jobId}
            member={member}
            catalog={catalog.data}
            version={version}
            refresh={refresh}
            attempts={attempts}
            blocked={members.loading || !!members.error || catalog.loading}
            send={send}
          />
        </>
      )}
    </section>
  );
}
