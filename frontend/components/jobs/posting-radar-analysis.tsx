"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { ArrowRight } from "lucide-react";
import {
  analysisEvidenceHref,
  evidenceHref,
} from "@/lib/lv-evidence-navigation";
import { visibleSkillCategories } from "@/lib/skill-categories";
import type { LvCategoryCode } from "@/types/lv-stat";
import type {
  LvPostingEvidence,
  LvPostingRadar,
} from "@/types/lv-posting-evidence";
import { FitScore, PostingRadarChart } from "./posting-radar-chart";

function axisLabels(label: string) {
  const labels = label.split(", ");
  return labels
    .slice(0, 2)
    .map((part, index) =>
      part.length > 13 || (index === 1 && labels.length > 2)
        ? part.slice(0, 12) + "…"
        : part,
    );
}

export function PostingRadarAnalysis({
  evidence,
  radar,
}: {
  evidence: LvPostingEvidence;
  radar: LvPostingRadar;
}) {
  const [specific, setSpecific] = useState(false);
  const [selectedId, setSelectedId] = useState(radar.axes[0]?.id);
  const heading = useRef<HTMLHeadingElement>(null);
  const moveFocus = useRef(false);
  const openDetail = () => {
    moveFocus.current = true;
    setSpecific(true);
  };
  useEffect(() => {
    if (specific && moveFocus.current) {
      heading.current?.focus({ preventScroll: true });
      moveFocus.current = false;
    }
  }, [specific]);

  const basic = visibleSkillCategories.map(({ code, name, label }) => ({
    id: code,
    name,
    labels: label,
    level: radar.basic[code as LvCategoryCode],
  }));
  const strongest = basic.reduce<(typeof basic)[number] | undefined>(
    (best, axis) =>
      axis.level !== null && (!best || axis.level > best.level!) ? axis : best,
    undefined,
  );
  const selected =
    radar.axes.find(({ id }) => id === selectedId) ?? radar.axes[0];
  const chart = specific
    ? radar.axes.map(({ id, label, score }) => ({
        id,
        name: label,
        labels: axisLabels(label),
        level: score / 20,
      }))
    : basic;
  const average = specific ? radar.references.posting : radar.references.basic;
  const reference = average && {
    kind: "competitors" as const,
    levels: Object.fromEntries(
      Object.entries(average.scores).map(([id, score]) => [id, score / 20]),
    ),
  };
  const rows = specific
    ? radar.axes.map(({ id, label, score }) => ({
        id,
        name: label,
        level: score / 20,
      }))
    : basic;
  return (
    <section className="posting-radar-demo" aria-label="공고 역량 비교">
      <div className="posting-radar-demo-header">
        <div className="posting-radar-report-heading">
          <h3>역량 비교</h3>
          <Link
            href={
              specific ? evidenceHref(evidence.jobId) : analysisEvidenceHref
            }
          >
            {specific ? "공고별 역량 근거" : "기본 역량 근거"}
          </Link>
        </div>
        <div
          className="posting-radar-options"
          role="group"
          aria-label="다각형 보기"
        >
          <button
            type="button"
            aria-pressed={!specific}
            onClick={() => setSpecific(false)}
          >
            기본 역량
          </button>
          <button
            type="button"
            aria-pressed={specific}
            disabled={!selected}
            onClick={openDetail}
          >
            공고 전용 역량
          </button>
        </div>
      </div>
      <div className="posting-radar-demo-body">
        <div className="posting-radar-card">
          <h4 ref={heading} tabIndex={specific ? -1 : undefined}>
            {specific ? "이 공고의 전용 역량" : "내 기본 역량"}
          </h4>
          <PostingRadarChart
            axes={chart}
            highlight={specific ? selected?.id : strongest?.id}
            label={specific ? "공고 전용 역량 LV" : "기본 역량 LV"}
            samples={7 * Math.max(1, radar.axes.length)}
            onSelect={specific ? setSelectedId : undefined}
            onHighlightAction={!specific && selected ? openDetail : undefined}
            reference={reference ?? undefined}
          />
          <div className="posting-benchmark">
            <ul
              className="posting-benchmark-legend"
              aria-label="다각형 비교 범례"
            >
              <li>
                <i aria-hidden="true" />내 LV
              </li>
              {average && (
                <li className="posting-benchmark-reference">
                  <i aria-hidden="true" />
                  경쟁자 평균 (총 {average.count}명)
                </li>
              )}
            </ul>
            {!average && (
              <p>비교 가능한 분석이 3명 이상이면 경쟁자 평균이 표시돼요.</p>
            )}
          </div>
        </div>
        <div className="posting-radar-result">
          {specific && radar.fitScore !== null && (
            <FitScore
              score={radar.fitScore}
              scoredRequirements={radar.scoredRequirements}
            />
          )}
          <div className="posting-radar-key posting-radar-overview">
            <h4>{specific ? "세부 역량과 근거" : "기본 역량별 LV"}</h4>
            {!specific &&
              (selected ? (
                <button
                  type="button"
                  className="posting-strongest-action"
                  onClick={openDetail}
                >
                  <span className="posting-strongest-title">
                    <span>
                      {strongest ? "가장 높은 역량" : "공고 전용 역량"}
                    </span>
                    {strongest && <strong>{strongest.name}</strong>}
                  </span>
                  <span className="posting-strongest-cta">
                    세부 분석 보기 <ArrowRight aria-hidden="true" size={16} />
                  </span>
                </button>
              ) : (
                <p>
                  {evidence.status === "not_mapped"
                    ? "이 공고의 요건을 분류하고 있어요."
                    : "현재 점수를 산정할 수 있는 공고 요건이 없어요."}
                </p>
              ))}
            {specific && radar.scoredRequirements > radar.axes.length && (
              <p>차트는 필수 요건부터 최대 {radar.axes.length}개를 표시해요.</p>
            )}
            <ul className={specific ? "posting-radar-skills" : undefined}>
              {rows.map(({ id, name, level }) => {
                const compared = reference?.levels[id];
                const label =
                  level === null ? "판정 불가" : `내 LV ${level.toFixed(1)}`;
                return (
                  <li key={id}>
                    {specific ? (
                      <button
                        type="button"
                        onClick={() => setSelectedId(id)}
                        aria-pressed={selected?.id === id}
                        aria-controls="posting-level-evidence"
                      >
                        <strong>{name}</strong>
                        <b>{label}</b>
                      </button>
                    ) : (
                      <>
                        <span>{name}</span>
                        <b>{label}</b>
                      </>
                    )}
                    {compared !== undefined && (
                      <span className="posting-skill-average">
                        경쟁자 평균 {compared.toFixed(1)}
                      </span>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        </div>
      </div>
      {specific && selected && (
        <section
          id="posting-level-evidence"
          className="posting-level-evidence"
          aria-label="LV 산정 근거"
        >
          <header>
            <div>
              <h4>{selected.label} 근거</h4>
              <p>{selected.text}</p>
            </div>
            <b className="posting-level-total">
              LV {(selected.score / 20).toFixed(1)} / 5
            </b>
          </header>
          <div className="posting-source-grid">
            {evidence.categories.flatMap(({ code, name, items }) =>
              items
                .filter(({ id }) => id === selected.id)
                .map((item) => (
                  <article className="posting-source-card" key={code}>
                    <h5>{name}</h5>
                    <p>{item.ruleLabel}</p>
                    <ul className="posting-source-findings">
                      {item.inputs
                        .filter(({ selected }) => selected)
                        .map(({ label, lv }) => (
                          <li key={label} className="posting-finding-heading">
                            <strong>{label}</strong>
                            <span>LV {lv.toFixed(1)}</span>
                          </li>
                        ))}
                    </ul>
                  </article>
                )),
            )}
          </div>
          <Link href={analysisEvidenceHref}>GitHub 프로젝트별 분석 근거</Link>
        </section>
      )}
    </section>
  );
}
