"use client";

import { useEffect, useId, useRef, useState } from "react";
import Link from "next/link";
import { analysisEvidenceHref } from "@/lib/lv-evidence-navigation";
import {
  githubAccountHelp,
  parseGithubAccount,
  submissionIdHeader,
} from "@/lib/lv-stat/github-account";
import type { AnalysisProgressInput } from "@/lib/lv-stat/analysis-progress";
import { signInUrl } from "@/lib/login-destination";
import type { PublicProfile } from "@/types/lv-public";
import type { LvCategoryCode, LvJob, LvJobStatus } from "@/types/lv-stat";
import { BasicLvSummary } from "./basic-lv-summary";

// GitHub 계정 하나를 분석해 달라고 요청하고(POST /api/lv-stat/analysis), 진행과 결과 요약을 보여 준다.
// 공고마다의 LV는 공고 상세의 레이더 차트가 이 결과로 그린다. 로그인 여부는 GET의 401로 안다.
// 스테이징 스위치가 꺼진 서버(운영)는 GET이 404라 칸을 그리지 않는다. 첫 GET이 답하기 전에도 그리지 않는다
// (운영에서 칸이 잠깐 보였다 사라지지 않게).
// 읽기 규칙(CONTRACT '읽는 차례'): 결과를 기다리거나 2판 결과의 기술별 계산(phase2)을 기다리는 동안 401·404만 기다림을
// 끝내고, 그 밖의 실패한 읽기(200이 아닌 답, 모양이 맞지 않는 200, 연결 끊김)는 그 글을 보이며 더 읽는 횟수 하나로 센다. 분석
// 요청이 409(이미 분석 중)면 그 글을 보이고 곧바로 한 번 읽어 진행 중인 요청을 따라간다. 그 글은 그 요청이 끝나거나 실패한
// 읽기의 글이 보이면 지운다.

const route = "/api/lv-stat/analysis";
// 접수 여부, 진행 중인 작업, 완료 직후의 프로필은 이 간격으로 다시 읽는다.
const pollMs = 5000;
// 「Claude 임시값」 요청이 done인데 받은 결과가 그 요청의 것(profile.jobId가 같음)이 아니면 같은 간격으로 이만큼 더 읽는다.
// 작업자는 결과를 먼저 쓰므로 곧 온다. 그사이 실패한 읽기(401·404 말고)도 이만큼 중 하나로 센다. 다 써도 결과가 오지 않으면
// 읽기를 멈추고, 마지막 읽기가 실패였으면 그 글을, 아니면 resultLost를 보인다.
const extraReads = 3;
// 정상 GET 세 번에 접수 기록이 없으면 회원이 다시 요청하도록 한다.
const maxReceiptMisses = 3;
const unconfirmed = "분석 요청의 접수를 확인하지 못했어요. 다시 시도해 주세요.";
const resultLost = "분석 결과를 불러오지 못했어요.";
// 이전 작업자가 done 뒤에도 기술별 계산을 하던 2판 프로필의 갱신 횟수다.
// 새 작업은 기술별 계산까지 job이 running이고, 끝날 때까지 pollMs 간격으로 조회한다.
const phase2PollMs = 30000;
const phase2Reads = 24;
// 요약에 보이는 카테고리 순서(lv-stat 카테고리 7개).
const order: LvCategoryCode[] = ["L", "O", "B", "E", "D", "F", "A"];
// 서버가 오류 글을 주지 않았거나 연결이 끊겼을 때(기존 분석 흐름과 같은 글).
const offline = "연결을 확인해 주세요.";

interface State {
  // null: 아직 모름(첫 GET 전, 칸을 그리지 않음). false: GET·POST가 401로 답함.
  signedIn: boolean | null;
  // GET이 404로 답함: 스테이징 스위치가 꺼진 서버라 칸을 그리지 않고 다시 읽지 않는다.
  off: boolean;
  loginNote: string;
  job: LvJob | null;
  profile: PublicProfile | null;
  // 409면 기존 회원 작업을 따른다(receipt=null). 응답 유실 시에는 제출한 요청만 찾는다.
  submission: {
    previousId: string | null;
    receipt: { id: string; login: string } | null;
    misses: number;
  } | null;
  // 실패한 읽기의 글: 200·401·404가 아닌 답이면 그 오류 글, 모양이 맞지 않는 200(JSON이 아님 등)과 결과·2단계를 기다리는
  // 중의 연결 끊김이면 offline. 다음 맞는 200이 지운다.
  readError: string;
  // 분석 요청이 409(이미 분석 중)였을 때 그 글. 곧바로 읽어 따라가는 요청이 진행 중인 동안 보이고, 그 요청이 끝나거나
  // 실패한 읽기의 글이 보이면 received가 지운다(그 뒤의 글을 가리지 않게). 다음 분석 요청도 지운다.
  busyNote: string;
  // 끝난 GET 수. 진행 중이면 GET이 끝날 때마다 다음 읽기를 잡는다.
  reads: number;
  // 결과를 기다리며 읽은 횟수(기다리지 않으면 0). done인 요청과 그 요청의 것이 아닌 결과를 받으면 하나 올리고, 그사이 실패한
  // 읽기(401·404 말고)도 요청과 결과를 그대로 둔 채 하나 올린다. 맞는 결과나 done이 아닌 요청을 받거나 401·404면 0이다.
  // 0보다 크면 결과를 보이지 않는다(received).
  stale: number;
  // 2판 결과의 기술별 계산(phase2)을 기다리며 읽은 횟수(기다리지 않으면 0). done인 요청과 그 요청의 2판 결과가 running이면
  // 하나 올리고, 그사이 실패한 읽기(401·404 말고)도 요청과 결과를 그대로 둔 채 하나 올린다. 그 밖의 맞는 200이나 401·404,
  // 분석 요청(202·401)이면 0이다. phase2Reads보다 크면 읽기를 멈춘 것이다. stale과 함께 0보다 크지 않다.
  computing: number;
}

type Reply = { status: number; body: unknown };

async function call(init?: RequestInit): Promise<Reply> {
  const response = await fetch(route, { cache: "no-store", ...init });
  return {
    status: response.status,
    body: await response.json().catch(() => null),
  };
}

function errorText(body: unknown) {
  const error = (body as { error?: unknown } | null)?.error;
  return typeof error === "string" && error ? error : offline;
}

function canTrackJob(value: unknown): boolean {
  if (typeof value !== "object" || value === null) return false;
  const { id, status } = value as Partial<LvJob>;
  return (
    typeof id === "string" &&
    id.length > 0 &&
    (status === "queued" ||
      status === "running" ||
      status === "done" ||
      status === "failed")
  );
}

// 작업을 추적하려면 ID와 상태가 모두 필요하다. 프로필의 전체 형식은 서버가 검사한다.
function isReading(
  body: unknown,
): body is { job: LvJob | null; profile: PublicProfile | null } {
  const slot = (value: unknown) =>
    value === null || (typeof value === "object" && !Array.isArray(value));
  return (
    typeof body === "object" &&
    body !== null &&
    "job" in body &&
    "profile" in body &&
    (body.job === null || canTrackJob(body.job)) &&
    slot(body.profile)
  );
}

const active = (status: LvJobStatus | undefined) =>
  status === "queued" || status === "running";

// 401·404면 추적을 끝낸다. 접수 응답이 모호하면 이전 ID를 건너뛰고 새 요청을 찾는다.
// 작업을 찾은 뒤에는 그 요청의 상태와 결과만 받는다. 완료 요청과 프로필이 엇갈리면
// extraReads번 다시 읽고, 구판 프로필의 phase2가 running이면 phase2Reads번 더 읽는다.
function received(state: State, reply: Reply | null): State {
  const reads = state.reads + 1;
  const ended = {
    submission: null,
    job: null,
    profile: null,
    stale: 0,
    computing: 0,
    busyNote: "",
    readError: "",
  };
  const waiting = state.stale > 0 || state.computing > 0;
  // 실패한 읽기를 지금의 기다림 한 번으로 센다(기다리지 않으면 둘 다 0 그대로).
  const counted = {
    submission: state.submission && { ...state.submission, misses: 0 },
    stale: state.stale > 0 ? state.stale + 1 : 0,
    computing: state.computing > 0 ? state.computing + 1 : 0,
  };
  if (!reply)
    return waiting ||
      state.submission ||
      active(state.job?.status) ||
      state.signedIn === null
      ? { ...state, reads, readError: offline, ...counted, busyNote: "" }
      : { ...state, reads, signedIn: state.signedIn ?? true };
  if (reply.status === 404) return { ...state, reads, off: true, ...ended };
  if (reply.status === 401)
    return {
      ...state,
      reads,
      signedIn: false,
      loginNote: errorText(reply.body),
      ...ended,
    };
  if (reply.status !== 200 || !isReading(reply.body))
    return {
      ...state,
      reads,
      readError: reply.status === 200 ? offline : errorText(reply.body),
      ...counted,
      busyNote: "",
    };
  const { job, profile } = reply.body;
  if (state.submission) {
    const { receipt, previousId, misses } = state.submission;
    const matches =
      job &&
      (receipt
        ? job.clientRequestId === receipt.id &&
          typeof job.login === "string" &&
          job.login.toLowerCase() === receipt.login.toLowerCase()
        : job.id !== previousId);
    if (!matches) {
      const nextMisses = misses + 1;
      return {
        ...state,
        reads,
        submission: { ...state.submission, misses: nextMisses },
        readError: nextMisses >= maxReceiptMisses ? unconfirmed : "",
        busyNote: nextMisses >= maxReceiptMisses ? "" : state.busyNote,
      };
    }
  }
  // GET은 회원의 최신 작업을 돌려준다. 다른 탭에서 작업을 제출했거나 응답이
  // 늦게 온 경우에도 현재 추적하는 요청이 다른 결과로 완료되지 않게 한다.
  if (
    state.job &&
    (active(state.job.status) || waiting) &&
    job?.id !== state.job.id
  ) {
    if (state.stale >= extraReads) {
      return { ...state, ...ended, reads, readError: resultLost };
    }
    return { ...state, reads, stale: state.stale + 1, profile: null };
  }
  const stale = job?.status === "done" && profile?.jobId !== job.id;
  const computing =
    job?.status === "done" &&
    !stale &&
    profile?.schema === "lv-stat-profile/2" &&
    profile.phase2 === "running";
  return {
    ...state,
    reads,
    signedIn: true,
    readError: "",
    job,
    profile,
    submission: null,
    stale: stale ? state.stale + 1 : 0,
    computing: computing ? state.computing + 1 : 0,
    busyNote: job && !active(job.status) ? "" : state.busyNote,
  };
}

// 분석 시각(한국 시각). 예: 2026. 11. 28. 09:05
const analyzedTime = (value: string) =>
  new Date(value).toLocaleString("ko-KR", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZone: "Asia/Seoul",
  });

function progressText(job: LvJob) {
  const stage = job.stage ?? "대기";
  return job.progress
    ? `${stage} (${job.progress.done}/${job.progress.total})`
    : stage;
}

export function useGithubLvAnalysis() {
  const [state, setState] = useState<State>({
    signedIn: null,
    off: false,
    loginNote: "",
    job: null,
    profile: null,
    submission: null,
    readError: "",
    busyNote: "",
    reads: 0,
    stale: 0,
    computing: 0,
  });
  const [retryRead, setRetryRead] = useState(false);
  const [draftUrl, setUrl] = useState<string | null>(null);
  const [editingLogin, setEditingLogin] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState("");
  const [removing, setRemoving] = useState(false);
  const [removeError, setRemoveError] = useState("");
  // 같은 순간의 두 번 누름이 요청 두 개가 되지 않게(state는 다음 그리기에야 바뀐다).
  const lock = useRef(false);
  const { job, profile } = state;
  const running = active(job?.status);
  const editableQueue = job?.status === "queued" && !job.startedAt && !profile;
  const awaitingJob =
    state.submission !== null && state.submission.misses < maxReceiptMisses;
  const retrySubmission = state.submission !== null && !awaitingJob;
  const initialRetry =
    state.signedIn === null && state.readError !== "" && !state.off;
  // done인데 그 요청의 결과를 아직 받지 못함: extraReads번까지 더 읽는다.
  const settling = state.stale > 0 && state.stale <= extraReads;
  // done인 요청의 2판 결과가 아직 기술별 계산 중: phase2Reads번까지 더 읽는다.
  const computing = state.computing > 0 && state.computing <= phase2Reads;
  const busy = sending || running || awaitingJob || settling || computing;
  const analysisId = job?.id ?? profile?.jobId;
  const canRemove =
    state.signedIn === true && !!analysisId && !sending;
  // 처음 한 번 바로 읽고, 그 뒤로는 대기·진행 중이거나 결과를 기다릴 때만 5초마다, 2판 결과의 기술별 계산을 기다릴 때만
  // 30초마다 읽는다. 끝·실패면 멈추고, 화면을 떠나면 잡아 둔 읽기와 보낸 요청을 모두 거둔다.
  useEffect(() => {
    if (
      sending ||
      removing ||
      (state.reads > 0 &&
        !initialRetry &&
        !awaitingJob &&
        !running &&
        !settling &&
        !computing)
    )
      return;
    const controller = new AbortController();
    const read = () => {
      call({ signal: controller.signal }).then(
        (reply) => {
          if (!controller.signal.aborted) {
            setRetryRead(false);
            if (reply.status === 401) setSendError("");
            setState((current) => received(current, reply));
          }
        },
        () => {
          if (!controller.signal.aborted) {
            setRetryRead(false);
            setState((current) => received(current, null));
          }
        },
      );
    };
    const delay =
      state.reads === 0
        ? 0
        : initialRetry || awaitingJob || running || settling
          ? pollMs
          : phase2PollMs;
    const timer = retryRead ? undefined : setTimeout(read, delay);
    if (retryRead) read();
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [
    state.reads,
    initialRetry,
    retryRead,
    awaitingJob,
    running,
    settling,
    computing,
    sending,
    removing,
  ]);

  async function send(address: string, replaceQueuedId?: string) {
    if (lock.current) return;
    const account = parseGithubAccount(address);
    if (!account) {
      setSendError(githubAccountHelp);
      return;
    }
    const requestId = crypto.randomUUID();
    lock.current = true;
    setUrl(account.url);
    setSending(true);
    setSendError("");
    setRemoveError("");
    setState((current) => ({ ...current, busyNote: "" }));
    try {
      const reply = await call({
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          [submissionIdHeader]: requestId,
        },
        body: JSON.stringify({ url: account.url, replaceQueuedId }),
      }).catch(() => null);
      const job = (reply?.body as { job?: LvJob } | null)?.job;
      if (reply?.status === 202 && job && canTrackJob(job)) {
        setUrl(null);
        setEditingLogin(null);
        setState((current) => ({
          ...current,
          job,
          profile: null,
          submission: null,
          stale: 0,
          computing: 0,
          readError: "",
        }));
      } else if (reply?.status === 401)
        setState((current) => ({
          ...current,
          signedIn: false,
          readError: "",
          loginNote: errorText(reply.body),
          submission: null,
          job: null,
          profile: null,
          stale: 0,
          computing: 0,
        }));
      else if (replaceQueuedId && reply?.status === 409) {
        setSendError(errorText(reply.body));
        const read = await call().catch(() => null);
        setState((current) => received(current, read));
      } else if (!reply || reply.status === 409 || reply.status === 202) {
        // 서버가 이미 접수했을 수 있다. POST는 다시 보내지 않고 새 작업을 찾는다.
        setState((current) => ({
          ...current,
          submission: {
            previousId:
              current.job?.id ??
              current.profile?.jobId ??
              current.submission?.previousId ??
              null,
            receipt:
              reply?.status === 409
                ? null
                : { id: requestId, login: account.login },
            misses: 0,
          },
          job: null,
          profile: null,
          stale: 0,
          computing: 0,
          busyNote: reply?.status === 409 ? errorText(reply.body) : "",
          readError: "",
        }));
        const read = await call().catch(() => null);
        setState((current) => received(current, read));
      } else setSendError(errorText(reply.body));
    } finally {
      lock.current = false;
      setSending(false);
    }
  }

  async function remove() {
    if (lock.current || !canRemove || !analysisId) return false;
    const login = job?.login ?? profile?.login;
    const link = login ? `${login} 계정의 GitHub 링크` : "등록한 GitHub 링크";
    const result = profile ? "와 현재 GitHub 분석 결과" : "";
    const stop = running || computing ? "진행 중인 분석을 취소하고 " : "";
    if (!window.confirm(`${stop}${link}${result}를 삭제할까요?`)) return false;
    lock.current = true;
    setRemoving(true);
    setRemoveError("");
    try {
      const reply = await call({
        method: "DELETE",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ analysisId }),
      });
      if (
        reply.status === 200 &&
        isReading(reply.body) &&
        !reply.body.job &&
        !reply.body.profile
      ) {
        setUrl(null);
        setEditingLogin(null);
        setSendError("");
        setState((current) => ({
          ...current,
          job: null,
          profile: null,
          submission: null,
          busyNote: "",
          readError: "",
          stale: 0,
          computing: 0,
        }));
        return true;
      }
      if (reply.status === 401) setState((current) => received(current, reply));
      if (reply.status === 409) {
        const latest = await call().catch(() => null);
        setState((current) => received(current, latest));
      }
      setRemoveError(errorText(reply.body));
      return false;
    } catch {
      setRemoveError(offline);
      return false;
    } finally {
      lock.current = false;
      setRemoving(false);
    }
  }

  const registeredLogin = job?.login ?? profile?.login;
  const registeredLoginKey = registeredLogin?.toLowerCase();
  const editingRegistration = editingLogin === registeredLoginKey;
  const registeredUrl = registeredLogin
    ? `https://github.com/${registeredLogin}`
    : "";
  const url = draftUrl ?? registeredUrl;
  const enteredLogin = parseGithubAccount(url)?.login;
  const changed = Boolean(
    registeredLogin &&
    (enteredLogin
      ? enteredLogin.toLowerCase() !== registeredLoginKey
      : url.trim() !== registeredUrl),
  );
  async function submit() {
    const account = parseGithubAccount(url);
    if (!account) {
      setSendError(githubAccountHelp);
      return;
    }
    const switching =
      registeredLoginKey && account.login.toLowerCase() !== registeredLoginKey;
    if (editingRegistration && !switching) {
      setUrl(null);
      setEditingLogin(null);
      setSendError("");
      return;
    }
    if (switching && !editableQueue && !(await remove())) return;
    await send(account.url, switching && editableQueue ? job.id : undefined);
  }
  const failed = job?.status === "failed";
  const runProblem =
    state.readError || (state.stale > extraReads ? resultLost : "");
  const problem = sendError || state.busyNote || runProblem;
  const result =
    profile && !sending && !running && !state.stale ? profile : null;
  const jobProgress = awaitingJob
    ? "새 분석 요청을 확인하고 있어요."
    : job && running
      ? progressText(job)
      : "";
  const progressInput: AnalysisProgressInput = {
    job: sending || awaitingJob ? null : job,
    mode:
      sending || awaitingJob
        ? "pending"
        : computing
          ? "computing"
          : settling
            ? "settling"
            : "job",
  };
  return {
    progressInput,
    visible: !state.off && (state.signedIn !== null || initialRetry),
    checking: state.signedIn === null && !state.off && !initialRetry,
    signedIn: state.signedIn,
    loginNote: state.loginNote,
    registered: state.signedIn === true && Boolean(result || (job && !failed)),
    sending,
    running,
    busy,
    canRemove,
    removing,
    removeError,
    remove,
    waitingForGithubQuota: running && job?.stage === "GitHub 호출 한도 대기",
    progress: sending
      ? "분석 요청 접수 중"
      : settling
        ? "결과 불러오는 중"
        : computing
          ? "기술별 계산 중"
          : jobProgress,
    problem,
    runProblem,
    failedJob: failed ? job : null,
    previousResult: failed || !job,
    result,
    url,
    changed,
    editingRegistration,
    editRegistration: () => setEditingLogin(registeredLoginKey ?? null),
    editableQueue,
    submit,
    setUrl,
    send,
    setSendError,
    initialRetry,
    retryRead,
    retry: () => setRetryRead(true),
    retrySubmission,
  };
}

export function GithubLvAnalysis({
  analysis,
}: {
  analysis: ReturnType<typeof useGithubLvAnalysis>;
}) {
  const titleId = useId();
  const limitId = useId();
  const urlInput = useRef<HTMLInputElement>(null);
  if (!analysis.visible) return null;
  const {
    initialRetry,
    retryRead,
    signedIn,
    loginNote,
    url,
    sending,
    retrySubmission,
    problem,
    failedJob,
    result,
  } = analysis;
  const updatingRegistration = analysis.editingRegistration || analysis.changed;
  const registrationComplete =
    analysis.running && analysis.registered && !updatingRegistration;
  return (
    <section className="github-lv-analysis" aria-labelledby={titleId}>
      <h2 id={titleId}>GitHub 계정 등록</h2>
      <p id={limitId} className="github-lv-guide">
        GitHub 계정은 1개만 등록할 수 있어요.
      </p>
      <p className="github-lv-guide">
        GitHub에서 확인되는 모든 공개 프로젝트에서 본인이 기여한 코드를
        분석해요. 분석이 끝나면 공고별 LV와 역량 근거를 확인할 수 있어요.
      </p>
      {/* 2판 결과는 그 사람이 지원한 공고의 경쟁자 평균(약속 C5)에 이름 없이 들어간다. 로그인 전에도 알린다. */}
      <p className="github-lv-notice">
        지원한 공고의 경쟁자 평균에 이름 없이 들어갑니다(3명 이상일 때)
      </p>
      {initialRetry ? (
        <button type="button" disabled={retryRead} onClick={analysis.retry}>
          상태 다시 확인
        </button>
      ) : signedIn === false ? (
        <p className="github-lv-login">
          {loginNote}{" "}
          <Link href={signInUrl("/analysis")}>로그인, 회원가입</Link>
        </p>
      ) : (
        <form
          className="github-lv-form"
          noValidate
          onSubmit={(event) => {
            event.preventDefault();
            void analysis.submit();
          }}
        >
          <input
            ref={urlInput}
            type="url"
            autoComplete="url"
            aria-label="GitHub 개인 계정 URL"
            aria-describedby={limitId}
            value={url}
            onChange={(event) => analysis.setUrl(event.target.value)}
            onPaste={(event) => {
              // URL 입력은 붙여넣은 줄바꿈 등을 조용히 지울 수 있다.
              if (/\p{Cc}/u.test(event.clipboardData.getData("text/plain"))) {
                event.preventDefault();
                analysis.setUrl("");
                analysis.setSendError(githubAccountHelp);
              }
            }}
            placeholder="https://github.com/아이디"
            disabled={sending || analysis.removing}
          />
          <button
            type="submit"
            className={
              registrationComplete ? "github-lv-registered" : undefined
            }
            disabled={
              !url.trim() ||
              sending ||
              analysis.removing ||
              (analysis.busy && !(analysis.canRemove && updatingRegistration)) ||
              (Boolean(failedJob) && !updatingRegistration)
            }
          >
            {updatingRegistration
              ? "등록하기"
              : registrationComplete
                ? "등록 완료"
                : result
                  ? "다시 분석"
                  : retrySubmission
                    ? "다시 시도"
                    : "GitHub 등록"}
          </button>
          {signedIn && (analysis.registered || failedJob) && (
            <div className="github-lv-registration-actions">
              <button
                type="button"
                disabled={!analysis.canRemove || analysis.removing}
                onClick={() => {
                  analysis.editRegistration();
                  urlInput.current?.focus();
                  urlInput.current?.select();
                }}
              >
                수정
              </button>
              <button
                type="button"
                disabled={!analysis.canRemove || analysis.removing}
                onClick={() => void analysis.remove()}
              >
                {analysis.removing ? "삭제 중" : "삭제"}
              </button>
            </div>
          )}
        </form>
      )}
      {problem && (
        <p className="github-lv-error" role="alert">
          {problem}
        </p>
      )}
      {analysis.removeError && (
        <p className="github-lv-error" role="alert">
          {analysis.removeError}
        </p>
      )}
      {failedJob && (
        <div className="github-lv-failure">
          <p className="github-lv-error" role="alert">
            {failedJob.error ?? "실패"}
          </p>
          <button
            type="button"
            disabled={sending || analysis.removing}
            onClick={() =>
              void analysis.send(`https://github.com/${failedJob.login}`)
            }
          >
            다시 시도
          </button>
        </div>
      )}
      {result && (
        <GithubLvResult profile={result} previous={analysis.previousResult} />
      )}
    </section>
  );
}

export function GithubLvRemoveControl({
  analysis,
  onRemoved,
}: {
  analysis: ReturnType<typeof useGithubLvAnalysis>;
  onRemoved?: () => void;
}) {
  if (!analysis.canRemove && !analysis.removeError) return null;
  return (
    <div className="github-lv-removal">
      {analysis.removeError && (
        <p className="analysis-error" role="alert">
          {analysis.removeError}
        </p>
      )}
      {analysis.canRemove && (
        <button
          type="button"
          className="github-lv-remove-button"
          disabled={analysis.removing}
          onClick={async () => {
            if (await analysis.remove()) onRemoved?.();
          }}
        >
          {analysis.removing ? "삭제 중" : "GitHub 링크 삭제"}
        </button>
      )}
    </div>
  );
}

export function GithubLvResult({
  profile,
  previous,
  showLinks = true,
}: {
  profile: PublicProfile;
  previous: boolean;
  showLinks?: boolean;
}) {
  return (
    <div className="github-lv-summary">
      <h3>{previous ? "저장된 분석 결과" : "GitHub 분석 완료"}</h3>
      <p className="github-lv-account">
        <strong>{profile.login}</strong> · {analyzedTime(profile.analyzedAt)}{" "}
        분석
      </p>
      <p className="github-lv-repos">
        레포 {profile.repos.found}개 찾음 · 분석 {profile.repos.analyzed}개 ·
        실패 {profile.repos.failed}개
      </p>
      <BasicLvSummary
        categories={order.map((code) => ({
          code,
          ...profile.categories[code],
        }))}
      />
      {showLinks && (
        <nav className="github-lv-links" aria-label="GitHub 분석 결과 메뉴">
          <Link href="/jobs">공고별 LV 보기</Link>
          <Link href={analysisEvidenceHref}>역량 근거</Link>
        </nav>
      )}
    </div>
  );
}
