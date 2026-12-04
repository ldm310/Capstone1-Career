"use client";

import {
  useEffect,
  useId,
  useRef,
  useState,
  type CSSProperties,
  type ReactNode,
} from "react";
import {
  BasicLvSummary,
  type CategoryScore,
} from "../analysis/basic-lv-summary";
import { visibleSkillCategories } from "@/lib/skill-categories";
import {
  formatPostingLvLabel,
  postingLv,
  postingLvMax,
  type PostingKeyword,
} from "@/lib/job-evidence";
import type { LvCategoryCode } from "@/types/lv-stat";
import type { PostingFocus, PublicJob } from "@/types/public-job";
import type { ScoredItem } from "@/lib/posting-detail-client";
import { PostingEvidence } from "./posting-evidence";
import { PostingDetailEvidenceResult } from "./posting-detail-evidence";
import { LoadingSpinner } from "@/components/shared/loading-spinner";

type FocusBar = PostingFocus & {
  score?: number;
  evaluationEvidence?: { project: string; path: string; observation: string };
};

type EvidencePanel = "basic" | "detail";

export function postingHighlight(job: PublicJob, keywords: PostingKeyword[]) {
  const fallback = job.category === "data" ? "E" : "B";
  const counts = visibleSkillCategories.map(({ code }) => ({
    code: code as LvCategoryCode,
    count: keywords.filter(({ categoryCodes }) => categoryCodes.includes(code))
      .length,
  }));
  const top = Math.max(...counts.map(({ count }) => count));
  const candidates = counts.filter(({ code, count }) =>
    top ? count === top : job.skillCategories?.includes(code),
  );
  return (
    candidates.find(({ code }) => code === fallback)?.code ??
    candidates[0]?.code ??
    fallback
  );
}

export function PostingBasicRadar({
  levels,
  highlighted,
}: {
  levels: Partial<Record<LvCategoryCode, number | null>>;
  highlighted: LvCategoryCode;
}) {
  const categories: CategoryScore[] = visibleSkillCategories.map(
    ({ code, name }) => ({
      code: code as LvCategoryCode,
      name,
      lv: levels[code as LvCategoryCode] ?? null,
    }),
  );
  const highlightedName = categories.find(
    ({ code }) => code === highlighted,
  )?.name;
  return (
    <section aria-label="기본 역량">
      <div className="posting-competency-heading">
        <h3>기본 역량</h3>
        <span>내 LV 0–{postingLvMax}</span>
      </div>
      <BasicLvSummary
        categories={categories}
        highlighted={highlighted}
        chartOnly
      />
      <div className="posting-competency-highlight">
        <i aria-hidden="true" /> 공고 핵심 축 <strong>{highlightedName}</strong>
      </div>
    </section>
  );
}

export function PostingCompetencies({
  radar,
  radarEvidenceJobId,
  scoredItems,
  evaluationStatus,
  evaluationProgress,
  items,
  example,
}: {
  radar: ReactNode;
  radarEvidenceJobId?: string;
  scoredItems?: ScoredItem[];
  evaluationStatus?: ReactNode;
  evaluationProgress?: string;
  items: FocusBar[];
  example?: boolean;
}) {
  const [selection, setSelection] = useState<EvidencePanel | null>(null);
  const [scoredSelection, setScoredSelection] = useState<number>();
  const panelId = useId();
  const panel = useRef<HTMLElement>(null);
  const canShowDetail = items.length > 0;
  const showDetailCard =
    canShowDetail || Boolean(evaluationProgress || evaluationStatus);
  const hasScores = Boolean(scoredItems?.length);
  const reasons = hasScores
    ? items.filter(({ reason, companyQuote, postingQuote }) =>
        Boolean(reason || companyQuote || postingQuote),
      )
    : items;
  const openPanel =
    selection === "basic" && radarEvidenceJobId
      ? "basic"
      : selection === "detail" && canShowDetail
        ? "detail"
        : null;

  function toggleEvidence(next: EvidencePanel) {
    setSelection(openPanel === next ? null : next);
  }

  useEffect(() => {
    if (!openPanel || !panel.current) return;
    panel.current.focus({ preventScroll: true });
    panel.current.scrollIntoView({
      behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
        ? "instant"
        : "smooth",
      block: "start",
    });
  }, [openPanel]);

  return (
    <div
      className={`posting-competencies${showDetailCard ? "" : " is-radar-only"}`}
    >
      <div className="posting-competency-card posting-radar-card">
        {radar}
        {radarEvidenceJobId && (
          <button
            type="button"
            className="cta cta-secondary posting-radar-evidence"
            aria-label="기본 역량 근거"
            aria-controls={panelId}
            aria-expanded={openPanel === "basic"}
            onClick={() => toggleEvidence("basic")}
          >
            역량 근거
          </button>
        )}
      </div>
      {showDetailCard && (
        <section
          className="posting-competency-card posting-detail-card"
          aria-label="공고별 세부 역량"
        >
          <div className="posting-competency-heading">
            <h3>공고별 세부 역량</h3>
            {example && <span>예시 LV</span>}
          </div>
          {evaluationProgress ? (
            <LoadingSpinner inline detail={evaluationProgress} />
          ) : canShowDetail ? (
            <ol className="posting-focus-list">
              {items.map(({ seq, focus, criterion, score }) => (
                <li key={seq}>
                  <div className="posting-focus-heading">
                    <h4>{focus}</h4>
                    <span>
                      {score === undefined
                        ? evaluationStatus
                          ? "미평가"
                          : "평가 대기"
                        : formatPostingLvLabel(postingLv(score))}
                    </span>
                  </div>
                  {score === undefined ? (
                    <div
                      className="posting-focus-track is-pending"
                      aria-hidden="true"
                    />
                  ) : (
                    <div
                      className="posting-focus-track"
                      role="meter"
                      aria-label={focus}
                      aria-valuemin={0}
                      aria-valuemax={postingLvMax}
                      aria-valuenow={postingLv(score)}
                      aria-describedby={
                        score === 0 ? `posting-score-note-${seq}` : undefined
                      }
                    >
                      <span
                        style={
                          {
                            "--focus-score": `${score}%`,
                            "--focus-delay": `${seq * 95}ms`,
                          } as CSSProperties
                        }
                      />
                    </div>
                  )}
                  <p>{criterion}</p>
                  {score === 0 && (
                    <p id={`posting-score-note-${seq}`}>
                      분석 자료에서 해당 기준의 근거를 확인하지 못했어요.
                    </p>
                  )}
                </li>
              ))}
            </ol>
          ) : null}
          {evaluationStatus}
          {canShowDetail && (
            <button
              type="button"
              className="cta cta-secondary posting-radar-evidence"
              aria-label="공고별 세부 역량 근거"
              aria-controls={panelId}
              aria-expanded={openPanel === "detail"}
              onClick={() => toggleEvidence("detail")}
            >
              역량 근거
            </button>
          )}
        </section>
      )}
      <section
        id={panelId}
        ref={panel}
        className="posting-inline-evidence"
        aria-labelledby={`${panelId}-title`}
        hidden={!openPanel}
        tabIndex={-1}
      >
        {openPanel && (
          <h3 id={`${panelId}-title`}>
            {openPanel === "basic" ? "기본 역량 근거" : "공고별 세부 역량 근거"}
          </h3>
        )}
        {openPanel === "basic" && radarEvidenceJobId && (
          <PostingEvidence
            key={radarEvidenceJobId}
            jobId={radarEvidenceJobId}
            embedded
          />
        )}
        {openPanel === "detail" && scoredItems?.length ? (
          <PostingDetailEvidenceResult
            items={scoredItems}
            selected={scoredSelection}
            onSelect={setScoredSelection}
          />
        ) : null}
        {openPanel === "detail" && reasons.length > 0 && (
          <div className="posting-focus-evidence">
            {hasScores && <h4>세부 역량 선정 근거</h4>}
            <div className="posting-focus-evidence-grid">
              {reasons.map(
                ({
                  seq,
                  focus,
                  reason,
                  companyQuote,
                  postingQuote,
                  evaluationEvidence,
                }) => (
                  <article key={seq}>
                    <details open>
                      <summary>
                        <h4>{focus}</h4>
                      </summary>
                      <dl>
                        {[
                          ["선정 이유", reason],
                          ["회사 근거", companyQuote],
                          ["공고 원문", postingQuote],
                        ].map(
                          ([label, text]) =>
                            text && (
                              <div key={label}>
                                <dt>{label}</dt>
                                <dd>{text}</dd>
                              </div>
                            ),
                        )}
                        {!hasScores && (
                          <div>
                            <dt>
                              {example
                                ? "개인 평가 근거 예시"
                                : "개인 평가 근거"}
                            </dt>
                            <dd>
                              {evaluationEvidence ? (
                                <div className="posting-evidence-project">
                                  <div className="posting-evidence-project-row">
                                    <span className="posting-evidence-badge">
                                      PROJECT
                                    </span>
                                    <strong>
                                      {evaluationEvidence.project}
                                    </strong>
                                  </div>
                                  <div className="posting-evidence-path">
                                    <span aria-hidden="true">↳</span>
                                    <code>{evaluationEvidence.path}</code>
                                  </div>
                                  <div className="posting-evidence-project-row">
                                    <span className="posting-evidence-badge is-reason">
                                      근거
                                    </span>
                                    <p>{evaluationEvidence.observation}</p>
                                  </div>
                                </div>
                              ) : (
                                "개인 평가가 완료되면 표시됩니다."
                              )}
                            </dd>
                          </div>
                        )}
                      </dl>
                    </details>
                  </article>
                ),
              )}
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
