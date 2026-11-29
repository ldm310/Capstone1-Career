"use client";

import { useEffect, useId, useRef, useState } from "react";
import Link from "next/link";
import { lvProfileHints } from "@/components/jobs/saved-level-radar";
import { signInUrl } from "@/lib/login-destination";
import type {
  LvAnyProfile,
  LvCategoryCode,
  LvJob,
  LvJobStatus,
} from "@/types/lv-stat";

// GitHub 계정 하나를 분석해 달라고 요청하고(POST /api/lv-stat/analysis), 진행과 결과 요약을 보여 준다.
// 공고마다의 LV는 공고 상세의 레이더 차트가 이 결과로 그린다. 로그인 여부는 GET의 401로 안다.
// 스테이징 스위치가 꺼진 서버(운영)는 GET이 404라 칸을 그리지 않는다. 첫 GET이 답하기 전에도 그리지 않는다
// (운영에서 칸이 잠깐 보였다 사라지지 않게).
// 읽기 규칙(CONTRACT '읽는 차례'): 결과를 기다리거나 2판 결과의 기술별 계산(phase2)을 기다리는 동안 401·404만 기다림을
// 끝내고, 그 밖의 실패한 읽기(200이 아닌 답, 모양이 맞지 않는 200, 연결 끊김)는 그 글을 보이며 더 읽는 횟수 하나로 센다. 분석
// 요청이 409(이미 분석 중)면 그 글을 보이고 곧바로 한 번 읽어 진행 중인 요청을 따라간다. 그 글은 그 요청이 끝나거나 실패한
// 읽기의 글이 보이면 지운다.

const route = "/api/lv-stat/analysis";
// 요청이 대기·진행 중일 때만 이 간격으로 다시 읽는다.
const pollMs = 5000;
// 「Claude 임시값」 요청이 done인데 받은 결과가 그 요청의 것(profile.jobId가 같음)이 아니면 같은 간격으로 이만큼 더 읽는다.
// 작업자는 결과를 먼저 쓰므로 곧 온다. 그사이 실패한 읽기(401·404 말고)도 이만큼 중 하나로 센다. 다 써도 결과가 오지 않으면
// 읽기를 멈추고, 마지막 읽기가 실패였으면 그 글을, 아니면 resultLost를 보인다.
const extraReads = 3;
const resultLost = "분석 결과를 불러오지 못했어요.";
// 「Claude 임시값」 요청이 done이고 받은 결과가 그 요청의 2판인데 기술별 계산(phase2)이 아직 running이면 이 간격으로 이만큼
// 더 읽는다(작업자 2단계 상한 10분 + 2분 여유). 그사이 실패한 읽기(401·404 말고)도 이만큼 중 하나로 센다. 다 써도 running이면
// 읽기를 멈추고 refreshHint를 보인다.
const phase2PollMs = 30000;
const phase2Reads = 24;
// 결과가 기술별 계산 중인데 다시 읽지 않을 때(2단계를 기다리다 읽기를 멈췄거나, 마지막 요청이 실패했거나 요청이 없음) 그 글
// 아래에 보인다(새로 고치면 첫 읽기부터 다시 기다린다).
const refreshHint = "새로 고치면 다시 확인합니다";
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
  profile: LvAnyProfile | null;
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
  // 분석 요청(202·401)이면 0이다. phase2Reads보다 크면 읽기를 멈춘 것이다(refreshHint). stale과 함께 0보다 크지 않다.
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

// GET 200 본문이 읽을 수 있는 모양인지만 본다: job·profile 두 칸이 있고 각각 null이거나 (배열이 아닌) 객체다. JSON이 아닌
// 답(call이 본문을 null로 줌)도 여기서 걸린다. 프로필 schema는 보지 않는다(서버가 모양이 다른 프로필을 이미 거르고 서버 기록에
// LV profile ignored를 남긴다). 프로필은 1판·2판이 모두 온다.
function isReading(
  body: unknown,
): body is { job: LvJob | null; profile: LvAnyProfile | null } {
  const slot = (value: unknown) =>
    value === null || (typeof value === "object" && !Array.isArray(value));
  return (
    typeof body === "object" &&
    body !== null &&
    "job" in body &&
    "profile" in body &&
    slot(body.job) &&
    slot(body.profile)
  );
}

const active = (status: LvJobStatus | undefined) =>
  status === "queued" || status === "running";

// GET 한 번의 답을 화면 상태에 넣는다. reply가 null이면 연결이 끊긴 것이다.
// - 401(로그인 안내)·404(칸을 그리지 않음)는 POST 401처럼 요청과 결과를 비우고 기다림(stale·computing)을 바로 끝낸다.
// - 그 밖의 200이 아닌 답과 모양이 맞지 않는 200(JSON이 아님 등)은 그 글(모양이 다르면 offline)을 readError로 보인다.
// - 기다리는 중(stale > 0: 그 요청의 결과를, computing > 0: 2판 결과의 기술별 계산을)이면 위의 실패와 연결 끊김(offline)을
//   그 기다림의 더 읽는 횟수 하나로 세고 요청과 결과는 그대로 둔다(같은 실패가 계속 와도 extraReads·phase2Reads번 뒤에 멈춘다).
// - 기다리는 중이 아닐 때 연결이 끊기면 글 없이 넘어간다: 진행 중이면 다음 차례에 다시 읽고, 첫 읽기였으면 입력 칸을 연다
//   (로그인이 안 됐으면 POST가 401로 알려 준다).
// - 맞는 200은 요청과 결과를 넣고 글을 지운다. 요청이 done인데 결과가 그 요청의 것이 아니면 stale을 하나 올리고, 아니면 0이다.
//   요청이 done이고 결과가 그 요청의 2판인데 기술별 계산(phase2)이 running이면 computing을 하나 올리고, 아니면 0이다.
// - 409의 글(busyNote)은 요청이 done·failed로 읽히거나, 읽기가 실패해 그 글을 보이거나, 401·404면 지운다. 요청이
//   queued·running이거나 없다고 읽히거나, 기다리는 중이 아닐 때 연결이 끊기면(보일 글이 없음) 그대로 둔다.
function received(state: State, reply: Reply | null): State {
  const reads = state.reads + 1;
  const ended = {
    job: null,
    profile: null,
    stale: 0,
    computing: 0,
    busyNote: "",
  };
  const waiting = state.stale > 0 || state.computing > 0;
  // 실패한 읽기를 지금의 기다림 한 번으로 센다(기다리지 않으면 둘 다 0 그대로).
  const counted = {
    stale: state.stale > 0 ? state.stale + 1 : 0,
    computing: state.computing > 0 ? state.computing + 1 : 0,
  };
  if (!reply)
    return waiting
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
      signedIn: true,
      readError: reply.status === 200 ? offline : errorText(reply.body),
      ...counted,
      busyNote: "",
    };
  const { job, profile } = reply.body;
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

// 요약 끝(라벨 줄 아래)의 안내 줄: 1판 결과와 기술별 계산(phase2)이 닫힌 2판 결과(skipped)는 다시 분석 안내, 시간 상한에
// 닿은 2판 결과(cut)는 그 안내, 기술별 계산이 아직 도는 2판 결과(running)는 그 글이다. running인데 stopped(다시 읽지
// 않음)면 그 글 아래에 새로 고침 안내를 더한다.
function profileHints(profile: LvAnyProfile, stopped: boolean): string[] {
  if (profile.schema === "lv-stat-profile/1") return [lvProfileHints.reanalyse];
  if (profile.phase2 === "skipped") return [lvProfileHints.reanalyse];
  if (profile.phase2 === "cut") return [lvProfileHints.cut];
  if (profile.phase2 !== "running") return [];
  return stopped
    ? [lvProfileHints.computing, refreshHint]
    : [lvProfileHints.computing];
}

export function GithubLvAnalysis() {
  const titleId = useId();
  const [state, setState] = useState<State>({
    signedIn: null,
    off: false,
    loginNote: "",
    job: null,
    profile: null,
    readError: "",
    busyNote: "",
    reads: 0,
    stale: 0,
    computing: 0,
  });
  const [url, setUrl] = useState("");
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState("");
  // 같은 순간의 두 번 누름이 요청 두 개가 되지 않게(state는 다음 그리기에야 바뀐다).
  const lock = useRef(false);
  const running = active(state.job?.status);
  // done인데 그 요청의 결과를 아직 받지 못함: extraReads번까지 더 읽는다.
  const settling = state.stale > 0 && state.stale <= extraReads;
  // done인 요청의 2판 결과가 아직 기술별 계산 중: phase2Reads번까지 더 읽는다.
  const computing = state.computing > 0 && state.computing <= phase2Reads;
  // 보이는 결과의 기술별 계산 중을 다시 읽지 않음: 2단계 기다림을 다 썼거나(phase2Reads번 더 읽음), 기다린 적이 없고 진행 중인
  // 요청도 없을 때(마지막 요청이 실패했거나 요청이 없음). 그때 기술별 계산 중 아래에 새로 고침 안내를 더한다.
  const stopped =
    !running && (state.computing === 0 || state.computing > phase2Reads);

  // 처음 한 번 바로 읽고, 그 뒤로는 대기·진행 중이거나 결과를 기다릴 때만 5초마다, 2판 결과의 기술별 계산을 기다릴 때만
  // 30초마다 읽는다. 끝·실패면 멈추고, 화면을 떠나면 잡아 둔 읽기와 보낸 요청을 모두 거둔다.
  useEffect(() => {
    if (state.reads > 0 && !running && !settling && !computing) return;
    const controller = new AbortController();
    const timer = setTimeout(
      () => {
        call({ signal: controller.signal }).then(
          (reply) => {
            if (!controller.signal.aborted)
              setState((current) => received(current, reply));
          },
          () => {
            if (!controller.signal.aborted)
              setState((current) => received(current, null));
          },
        );
      },
      state.reads === 0 ? 0 : running || settling ? pollMs : phase2PollMs,
    );
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [state.reads, running, settling, computing]);

  async function send(address: string) {
    if (lock.current) return;
    lock.current = true;
    setSending(true);
    setSendError("");
    setState((current) => ({ ...current, busyNote: "" }));
    try {
      const reply = await call({
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: address }),
      });
      const job = (reply.body as { job?: LvJob } | null)?.job;
      if (reply.status === 202 && job)
        setState((current) => ({ ...current, job, stale: 0, computing: 0 }));
      else if (reply.status === 401)
        setState((current) => ({
          ...current,
          signedIn: false,
          loginNote: errorText(reply.body),
          job: null,
          profile: null,
          stale: 0,
          computing: 0,
        }));
      else if (reply.status === 409) {
        // 이미 분석 중: 그 글을 보이고 진행 중인 요청을 곧바로 한 번 읽어 따라간다. 그 뒤로는 읽기 effect가 5초마다 읽는다.
        // 글은 sendError가 아니라 State에 두어, 그 요청이 끝나거나 실패한 읽기의 글이 보이면 received가 지운다.
        const busyNote = errorText(reply.body);
        setState((current) => ({ ...current, busyNote }));
        const read = await call().catch(() => null);
        setState((current) => received(current, read));
      } else setSendError(errorText(reply.body));
    } catch {
      setSendError(offline);
    } finally {
      lock.current = false;
      setSending(false);
    }
  }

  if (state.off || state.signedIn === null) return null;
  const { job, profile } = state;
  const failed = job?.status === "failed";
  const problem =
    sendError ||
    state.busyNote ||
    state.readError ||
    (state.stale > extraReads ? resultLost : "");
  return (
    <section className="github-lv-analysis" aria-labelledby={titleId}>
      <h2 id={titleId}>GitHub 계정으로 공고별 LV 보기</h2>
      <p className="github-lv-guide">
        분석이 끝나면 공고 상세의 레이더 차트에 공고마다 LV가 나와요.
      </p>
      {/* 2판 결과는 그 사람이 ★한 공고의 경쟁자 평균(약속 C5)에 이름 없이 들어간다. 로그인 전에도 알린다. */}
      <p className="github-lv-notice">
        ★한 공고의 경쟁자 평균에 이름 없이 들어갑니다(3명 이상일 때)
      </p>
      {state.signedIn === false ? (
        <p className="github-lv-login">
          {state.loginNote}{" "}
          <Link href={signInUrl("/analysis")}>로그인, 회원가입</Link>
        </p>
      ) : (
        <form
          className="github-lv-form"
          noValidate
          onSubmit={(event) => {
            event.preventDefault();
            void send(url.trim());
          }}
        >
          <input
            type="url"
            autoComplete="url"
            aria-labelledby={titleId}
            value={url}
            onChange={(event) => setUrl(event.target.value)}
            placeholder="https://github.com/아이디"
            disabled={sending || running}
          />
          <button type="submit" disabled={!url.trim() || sending || running}>
            분석 시작
          </button>
        </form>
      )}
      {problem && (
        <p className="github-lv-error" role="alert">
          {problem}
        </p>
      )}
      <p className="github-lv-progress" role="status">
        {job && running ? progressText(job) : ""}
      </p>
      {failed && (
        <div className="github-lv-failure">
          <p className="github-lv-error" role="alert">
            {job.error ?? "실패"}
          </p>
          <button
            type="button"
            disabled={sending}
            onClick={() => void send(job.input)}
          >
            다시 시도
          </button>
        </div>
      )}
      {profile && !state.stale && (
        <div className="github-lv-summary">
          {/* 아무 공개 계정이나 넣을 수 있으므로 어느 계정을 언제 분석했는지, 잘렸는지(메모)를 그대로 보인다. */}
          <p className="github-lv-account">
            <strong>{profile.login}</strong> ·{" "}
            {analyzedTime(profile.analyzedAt)} 분석
          </p>
          <p className="github-lv-repos">
            레포 {profile.repos.found}개 찾음 · 분석 {profile.repos.analyzed}개
            · 실패 {profile.repos.failed}개
          </p>
          {profile.repos.notes.map((note, index) => (
            <p className="github-lv-note" key={index}>
              {note}
            </p>
          ))}
          <ul>
            {order.map((code) => {
              const category = profile.categories[code];
              return (
                <li key={code}>
                  <span>{category.name}</span>{" "}
                  <strong>
                    {category.lv === null
                      ? "판정 불가"
                      : `LV ${category.lv.toFixed(1)}`}
                  </strong>
                  {category.unknown > 0 && (
                    <small> · 모름 {category.unknown}개</small>
                  )}
                </li>
              );
            })}
          </ul>
          <p className="github-lv-labels">{profile.labels.join(" · ")}</p>
          {profileHints(profile, stopped).map((hint) => (
            <p className="github-lv-hint" key={hint}>
              {hint}
            </p>
          ))}
        </div>
      )}
    </section>
  );
}
