"use client";

import { useEffect, useRef, useState } from "react";
import {
  expectedMemberHeader,
  checkedMemberHeader,
  memberChangedMessage,
} from "@/lib/lv-member-condition";
import type {
  PostingDetailEvaluation,
  PostingDetailItem,
  PostingDetailResponse,
  PostingDetailStatus,
} from "@/types/posting-detail";
import type { PostingFocus } from "@/types/public-job";

const endpoint = "/api/lv-stat/posting-detail";
const messages: Record<PostingDetailStatus, string> = {
  absent: "평가 전이에요.",
  queued: "평가 대기 중이에요.",
  running: "평가 중이에요.",
  complete: "",
  failed: "세부 역량 평가를 마치지 못했어요.",
  blocked: "지금은 세부 역량 평가를 진행할 수 없어요.",
  unavailable: "지금은 세부 역량 평가를 이용할 수 없어요.",
  no_analysis: "세부 역량을 평가할 GitHub 분석 자료가 없어요.",
  no_criteria: "이 공고에는 세부 역량 기준이 없어요.",
};
export const coverageLabel = {
  full: "기준 전체를 뒷받침하는 근거가 있어요.",
  partial: "기준의 일부를 뒷받침하는 근거가 있어요.",
  none: "기준을 뒷받침하는 근거를 확인하지 못했어요.",
};
export type ScoredItem = Required<PostingDetailItem>;

function scored(item: PostingDetailItem): item is ScoredItem {
  return (
    typeof item.score === "number" &&
    Number.isInteger(item.score) &&
    item.score >= 0 &&
    item.score <= 100 &&
    !!item.coverage &&
    Object.hasOwn(coverageLabel, item.coverage) &&
    Array.isArray(item.evidence) &&
    Array.isArray(item.gaps)
  );
}

type DetailView =
  | { status: "complete"; items: ScoredItem[] }
  | {
      status:
        | Exclude<PostingDetailStatus, "complete">
        | "loading"
        | "changed"
        | "error";
      message: string;
      httpStatus?: number;
      retryable?: boolean;
    };

function view(
  evaluation: PostingDetailEvaluation,
  criteria?: PostingFocus[],
): DetailView {
  const { status, items } = evaluation;
  if (!Object.hasOwn(messages, status) || !Array.isArray(items))
    throw new Error();
  if (
    status === "complete" ||
    status === "absent" ||
    status === "running" ||
    status === "queued" ||
    status === "failed" ||
    (status === "blocked" && evaluation.retryable === true)
  ) {
    if (
      (criteria && criteria.length !== items.length) ||
      !items.length ||
      new Set(items.map((i) => i.seq)).size !== items.length ||
      (criteria &&
        !criteria.every((c) =>
          items.some(
            (i) =>
              i.seq === c.seq &&
              i.focus === c.focus &&
              i.criterion === c.criterion,
          ),
        ))
    ) {
      return {
        status: "changed",
        message:
          "공고의 세부 역량 기준이 바뀌었어요. 현재 기준을 다시 확인해 주세요.",
      };
    }
  }
  if (status === "complete") {
    if (!items.every(scored)) throw new Error();
    return { status, items: [...items].sort((a, b) => a.seq - b.seq) };
  }
  return {
    status,
    message: evaluation.message || messages[status],
    retryable:
      status === "failed" ||
      (status === "blocked" && evaluation.retryable === true),
  };
}

const fullQueueMessage = "평가 대기가 많아요. 잠시 뒤 다시 시도해 주세요.";

function httpError(status?: number, error?: unknown): DetailView {
  const messages: Record<number, string> = {
    400: "이 공고를 찾을 수 없어요.",
    404: "이 공고의 세부 평가를 찾을 수 없어요.",
    401: "로그인 후 세부 역량 근거를 확인해 주세요.",
    403: "이 계정에서는 세부 역량 평가를 이용할 수 없어요.",
    409: "다른 공고를 평가하고 있어요. 평가가 끝나면 다시 시도해 주세요.",
    429: "요청이 많습니다. 15분 후 다시 시도해 주세요.",
  };
  return {
    status: "error",
    httpStatus: status,
    message:
      status === 503 && error === fullQueueMessage
        ? fullQueueMessage
        : (messages[status ?? 0] ?? "세부 역량 평가를 불러오지 못했어요."),
  };
}

const loading: DetailView = {
  status: "loading",
  message: "평가 상태를 확인하고 있어요.",
};
type Action = "read" | "start" | "retry";
export type DetailAdmissionMode = "first" | "recheck" | "read-only";

// 기준과 회원이 있는 비교 화면만 새 평가를 접수한다. 근거 화면은 같은 API를 읽기만 한다.
export function usePostingDetail(
  jobId?: string,
  {
    criteria,
    memberId,
    verifySession,
    admissionMode = "first",
    refreshComparison,
  }: {
    criteria?: PostingFocus[];
    memberId?: string;
    admissionMode?: DetailAdmissionMode;
    refreshComparison?: (mode: DetailAdmissionMode) => void;
    verifySession?: (signal: AbortSignal) => Promise<void>;
  } = {},
) {
  const [generation, refreshRead] = useState(0);
  const [result, setResult] = useState<{
    generation: number;
    jobId: string;
    criteria?: PostingFocus[];
    memberId?: string;
    view: DetailView;
  }>();
  const submissions = useRef(new Map<string, "unconfirmed" | "confirmed">());
  const act = useRef<(action: Action) => void>(() => {});
  useEffect(() => {
    if (!jobId) return;
    const id = jobId;
    const controller = new AbortController();
    const signal = controller.signal;
    // 창에 돌아왔을 때 근거와 현재 회원을 함께 확인한 후 선택 목록을 복원한다.
    const sessionCheck = generation > 0 ? verifySession?.(signal) : undefined;
    let timer: number | undefined;
    let busy = false;
    let current: DetailView = loading;
    let context: string | undefined;
    const comparison = !!criteria && !!memberId;
    function publish(next: DetailView) {
      current = next;
      setResult({ generation, jobId: id, criteria, memberId, view: next });
    }
    async function request(
      action: Action,
      initial = false,
    ): Promise<DetailView | undefined> {
      const post = action !== "read";
      const recover = !initial || admissionMode !== "read-only";
      // POST의 응답을 잃거나 창 복귀로 요청을 취소해도 바로 재전송하지 않는다.
      if (post && context && !submissions.current.has(context))
        submissions.current.set(context, "unconfirmed");
      const headers = new Headers();
      if (comparison)
        headers.set(expectedMemberHeader, encodeURIComponent(memberId));
      if (post) {
        if (!context) throw new Error();
        headers.set("Content-Type", "application/json");
        headers.set("If-Match", '"' + context + '"');
      }
      const response = await fetch(
        post ? endpoint : endpoint + "?" + new URLSearchParams({ jobId: id }),
        {
          method: post ? "POST" : "GET",
          cache: "no-store",
          signal,
          headers,
          ...(post && {
            body: JSON.stringify(
              action === "retry" ? { jobId: id, retry: true } : { jobId: id },
            ),
          }),
        },
      );
      if (!response.ok) {
        if (comparison && [401, 403, 412].includes(response.status)) {
          if (!signal.aborted && refreshComparison && recover) {
            refreshComparison("read-only");
            return;
          }
          return response.status === 412
            ? { status: "changed", message: memberChangedMessage }
            : httpError(response.status);
        }
        const body =
          response.status === 503
            ? await response.json().catch(() => null)
            : null;
        return httpError(response.status, body?.error);
      }
      if (comparison && response.headers.get(checkedMemberHeader) !== "1")
        return {
          status: "error",
          message: "현재 회원을 확인하려면 페이지를 새로고침해 주세요.",
        };
      const { evaluation }: PostingDetailResponse = await response.json();
      if (evaluation?.jobId !== id) throw new Error();
      const next = view(evaluation, criteria);
      if (!signal.aborted && criteria && memberId) {
        if (next.status === "changed" && refreshComparison && recover) {
          refreshComparison("read-only");
          return;
        }
        if (
          evaluation.contextKey !== undefined &&
          (typeof evaluation.contextKey !== "string" ||
            !/^[a-f0-9]{64}$/.test(evaluation.contextKey))
        )
          throw new Error();
        const previousContext = context;
        context = evaluation.contextKey;
        if (
          !context &&
          (next.status === "absent" ||
            next.status === "failed" ||
            (next.status === "blocked" && next.retryable))
        )
          return {
            status: "error",
            message: "현재 평가 자료를 확인하려면 페이지를 새로고침해 주세요.",
          };
        if (
          context &&
          ["queued", "running", "complete", "failed", "blocked"].includes(
            next.status,
          )
        )
          submissions.current.set(context, "confirmed");
        if (
          previousContext &&
          previousContext !== context &&
          refreshComparison
        ) {
          // 새 회원과 출처를 확인하기 전에는 이 응답을 게시하지 않는다.
          refreshComparison(
            post || admissionMode === "read-only" ? "read-only" : "first",
          );
          return;
        }
      }
      return next;
    }
    async function load(action: Action, initial = false) {
      if (busy || signal.aborted) return;
      busy = true;
      window.clearTimeout(timer);
      if (action !== "read") publish(loading);
      try {
        let [next] = await Promise.all([
          request(action, initial),
          sessionCheck,
        ]);
        if (signal.aborted || !next) return;
        if (initial && next.status === "absent" && context) {
          const previous = submissions.current.get(context);
          if (!previous && admissionMode === "read-only")
            submissions.current.set(context, "unconfirmed");
          else if (
            !previous ||
            (previous === "unconfirmed" && admissionMode === "recheck")
          ) {
            next = await request("start");
            if (signal.aborted || !next) return;
          }
        }
        publish(next);
        if (next.status === "queued" || next.status === "running")
          timer = window.setTimeout(() => void load("read"), 5000);
      } catch {
        if (!signal.aborted) publish(httpError());
      } finally {
        busy = false;
      }
    }
    act.current = (action) => {
      if (
        action === "read" ||
        (comparison &&
          ((action === "retry" &&
            current.status !== "complete" &&
            current.retryable) ||
            (action === "start" && current.status === "absent")))
      )
        void load(action);
    };
    const stop = () => {
      controller.abort();
      window.clearTimeout(timer);
    };
    // 비교 화면은 회원·기준을 다시 읽은 후 재마운트한다. 그 사이에 도착한 응답도 버린다.
    const refresh = () => {
      stop();
      if (!comparison) refreshRead((n) => n + 1);
    };
    window.addEventListener("career:account", refresh);
    window.addEventListener("focus", refresh);
    void load("read", true);
    return () => {
      stop();
      act.current = () => {};
      window.removeEventListener("career:account", refresh);
      window.removeEventListener("focus", refresh);
    };
  }, [
    jobId,
    criteria,
    memberId,
    generation,
    verifySession,
    admissionMode,
    refreshComparison,
  ]);
  return {
    state:
      result &&
      result.generation === generation &&
      result.jobId === jobId &&
      result.criteria === criteria &&
      result.memberId === memberId
        ? result.view
        : loading,
    run: (action: Action) => act.current(action),
  };
}
