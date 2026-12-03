import "server-only";
import { z } from "zod";
import { lvDataDir } from "@/lib/server/lv-stat";
import { queueAdmission } from "@/lib/server/lv-queue-lock";
import {
  detailContext,
  InputTooLarge,
  orderedFocus,
  policyVersion,
  readDetailInput,
} from "@/lib/server/posting-detail-input";
import {
  DetailAdmissionError,
  detailQueue,
  type QueueState,
} from "@/lib/server/posting-detail-queue";
import { readPostingFocus } from "@/lib/server/posting-focus";
import type {
  PostingDetailEvidence,
  PostingDetailEvaluation,
  PostingDetailItem,
} from "@/types/posting-detail";

const gapLabels = {
  implementation: "직접 구현한 근거",
  integration: "기능 간 연동 근거",
  scope: "적용 범위를 확인할 근거",
  operation: "운영 환경에서 사용한 근거",
  verification: "테스트·검증 근거",
  security: "보안 요구를 충족한 근거",
  data: "데이터를 처리한 근거",
  insufficient_evidence: "기준을 판단할 추가 근거",
} as const;
const output = z.strictObject({
  items: z
    .array(
      z.strictObject({
        seq: z.number().int().min(1).max(3),
        score: z.number().int().min(0).max(100),
        coverage: z.enum(["full", "partial", "none"]),
        evidenceIds: z.array(z.string()),
        gaps: z.array(
          z.enum(Object.keys(gapLabels) as (keyof typeof gapLabels)[]),
        ),
      }),
    )
    .min(1)
    .max(3),
});
function evaluatedItems(
  focus: PostingDetailItem[],
  facts: PostingDetailEvidence[],
  json: string,
) {
  let raw: unknown;
  try {
    raw = JSON.parse(json);
  } catch {
    return null;
  }
  const result = output.safeParse(raw);
  if (!result.success || result.data.items.length !== focus.length) return null;
  const byId = new Map(facts.map((f) => [f.id, f]));
  const items: PostingDetailItem[] = [];
  for (const f of focus) {
    const item = result.data.items.find((i) => i.seq === f.seq);
    if (!item) return null;
    const { evidenceIds, gaps, score, coverage } = item;
    if (
      new Set(evidenceIds).size !== evidenceIds.length ||
      (score > 0 && !evidenceIds.length) ||
      (coverage === "none") !== (score === 0) ||
      (score === 100 && (coverage !== "full" || gaps.length))
    )
      return null;
    const evidence: PostingDetailEvidence[] = [];
    for (const id of evidenceIds) {
      const fact = byId.get(id);
      if (!fact) return null;
      evidence.push(fact);
    }
    if (
      coverage === "full" &&
      !evidence.some((f) => f.kind !== "document_claim")
    )
      return null;
    items.push({
      ...f,
      score,
      coverage,
      evidence,
      gaps: gaps.map((g) => gapLabels[g]),
    });
  }
  return items;
}

const messages: Record<string, string> = {
  invalid_result: "평가 결과를 확인할 수 없어요.",
  budget_exhausted: "승인된 평가 예산을 모두 사용했어요.",
  input_too_large: "평가 자료가 한 번에 처리할 수 있는 크기를 넘었어요.",
  disabled: "세부 역량 평가를 준비 중이에요.",
  no_key: "세부 역량 평가를 준비 중이에요.",
  worker_offline:
    "평가 서비스에 연결하지 못했어요. 잠시 후 다시 시도해 주세요.",
  stale: "기준이나 분석 자료가 바뀌었어요.",
  interrupted: "작업자가 중단되어 평가를 마치지 못했어요.",
};
function message(code: string | undefined, fallback: string) {
  return code && Object.hasOwn(messages, code) ? messages[code] : fallback;
}

function changedContext() {
  return new DetailAdmissionError(
    412,
    "평가 기준이나 분석 자료가 바뀌었어요. 현재 상태를 다시 확인해 주세요.",
  );
}

export async function postingDetail(
  id: number,
  namespace: string,
  subject: string,
  post: boolean,
  retry: boolean,
  ifMatch: string | null,
): Promise<PostingDetailEvaluation> {
  if (ifMatch !== null && !/^"[a-f0-9]{64}"$/.test(ifMatch))
    throw changedContext();
  const jobId = "be:" + id;
  let items: PostingDetailItem[] = [];
  try {
    items = orderedFocus(await readPostingFocus(id));
    if (!items.length) {
      if (ifMatch !== null) throw changedContext();
      return { jobId, status: "no_criteria", items };
    }
    const input = await readDetailInput(namespace, subject);
    if (!input) {
      if (ifMatch !== null) throw changedContext();
      return { jobId, status: "no_analysis", items };
    }
    const ctx = detailContext(input.subjectKey, jobId, items, input.packetJson);
    if (ifMatch !== null && ifMatch !== '"' + ctx.cacheKey + '"')
      throw changedContext();
    const root = lvDataDir();
    const verify = (json: string) =>
      evaluatedItems(items, input.evidence, json);
    // Share deletion's admission lock. A POST begun before a DELETE can never
    // recreate the subject's personal packet after the deletion commits.
    const state: QueueState =
      post && ifMatch !== null
        ? await queueAdmission(root, async () => {
            const latest = orderedFocus(await readPostingFocus(id));
            if (
              JSON.stringify(latest) !== JSON.stringify(items) ||
              !(await input.stillCurrent())
            )
              throw changedContext();
            return detailQueue(root, ctx, policyVersion, true, retry, verify);
          })
        : detailQueue(root, ctx, policyVersion, false, false, verify);
    const currentFocus = orderedFocus(await readPostingFocus(id));
    if (JSON.stringify(currentFocus) !== JSON.stringify(items)) {
      // 입장 후 자료가 변경됐을 수 있으므로 접수 전 거절(412)로 답하지 않는다.
      if (post)
        return {
          jobId,
          status: "unavailable",
          items: currentFocus,
          message: messages.stale,
        };
      return {
        jobId,
        status: currentFocus.length ? "absent" : "no_criteria",
        items: currentFocus,
      };
    }
    if (!(await input.stillCurrent()))
      return { jobId, status: "unavailable", items, message: messages.stale };
    const common = {
      jobId,
      analyzedAt: input.analyzedAt,
      items,
      contextKey: ctx.cacheKey,
    };
    if (
      post &&
      ifMatch === null &&
      (state.status === "absent" ||
        (retry &&
          (state.status === "failed" ||
            (state.status === "blocked" && state.retryable))))
    ) {
      // 구판 화면도 읽을 수 있는 평가 응답으로 새 클라이언트를 불러오도록 안내한다.
      return {
        ...common,
        status: "unavailable",
        message: "평가를 접수하려면 페이지를 새로고침해 주세요.",
      };
    }
    if (state.status === "complete") {
      return {
        ...common,
        status: "complete",
        evaluatedAt: new Date(state.updatedAt).toISOString(),
        items: state.items,
      };
    }
    const fallbacks = {
      failed: "세부 역량 평가에 실패했어요.",
      blocked: "지금은 세부 역량 평가를 진행할 수 없어요.",
      unavailable: "세부 역량 평가를 사용할 수 없어요.",
    };
    if (
      state.status === "failed" ||
      state.status === "blocked" ||
      state.status === "unavailable"
    )
      return {
        ...common,
        status: state.status,
        ...(state.retryable ? { retryable: true } : {}),
        message: message(state.error, fallbacks[state.status]),
      };
    return { ...common, status: state.status };
  } catch (error) {
    if (error instanceof DetailAdmissionError) throw error;
    if (error instanceof InputTooLarge)
      return {
        jobId,
        status: "blocked",
        message: messages.input_too_large,
        items,
      };
    return {
      jobId,
      status: "unavailable",
      items,
      message: "세부 역량 평가를 사용할 수 없어요.",
    };
  }
}
