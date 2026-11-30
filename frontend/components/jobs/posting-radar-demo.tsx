"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { animate, motion, useReducedMotion } from "motion/react";
import { ArrowRight, FileText, GitBranch } from "lucide-react";
import { visibleSkillCategories } from "@/lib/skill-categories";
import {
  demoAxisLevel,
  type DemoLvEvidence,
  type DemoPostingAxis,
  type DemoPostingBenchmark,
} from "@/mock/posting-radar-demo";
import { RadarPoint } from "./radar-point";
import "../../app/posting-radar-demo.css";

type Axis = {
  id: string;
  name: string;
  labels: readonly string[];
  level: number;
};
const profile = new Map(
  Object.entries({ L: 3.4, B: 4.2, D: 3.8, E: 2.1, O: 3.1, F: 2.6, A: 1.8 }),
);
const overview = visibleSkillCategories.map((category) => ({
  id: category.code,
  name: category.name,
  labels: category.label,
  level: profile.get(category.code)!,
}));
const strongest = overview.reduce((best, axis) =>
  axis.level > best.level ? axis : best,
);
const benchmarkNames = {
  successful: "합격자 평균",
  competitors: "경쟁자 평균",
};
type RadarReference = Pick<DemoPostingBenchmark, "kind" | "levels">;

function Radar({
  axes,
  highlight,
  label,
  samples,
  onSelect,
  onHighlightAction,
  reference,
}: {
  axes: Axis[];
  highlight?: string;
  label: string;
  samples: number;
  onSelect?: (id: string) => void;
  onHighlightAction?: () => void;
  reference?: RadarReference;
}) {
  const reducedMotion = useReducedMotion();
  const transition = {
    duration: reducedMotion ? 0 : 0.62,
    ease: "easeInOut",
  } as const;
  const point = (index: number, radius: number) => {
    const angle = (index / axes.length) * 2 * Math.PI - Math.PI / 2;
    return {
      x: 230 + Math.cos(angle) * radius,
      y: 165 + Math.sin(angle) * radius,
    };
  };
  // Split polygon edges evenly so both shapes have matching point counts.
  // Existing vertices stay intact as the seven axes become four or five.
  const outline = (radiusOf: (axis: Axis) => number) => {
    const vertices = axes.map((axis, index) => point(index, radiusOf(axis)));
    return Array.from({ length: samples }, (_, index) => {
      const position = (index * axes.length) / samples;
      const before = vertices[Math.floor(position)];
      const after = vertices[(Math.floor(position) + 1) % vertices.length];
      const progress = position % 1;
      const x = before.x + (after.x - before.x) * progress;
      const y = before.y + (after.y - before.y) * progress;
      return `${x.toFixed(2)},${y.toFixed(2)}`;
    }).join(" ");
  };
  return (
    <svg
      className="posting-radar-figure"
      viewBox="0 0 460 330"
      role="group"
      aria-label={label}
    >
      <title>{label}</title>
      {[5, 4, 3, 2, 1].map((tick) => (
        <motion.polygon
          key={tick}
          initial={false}
          animate={{ points: outline(() => tick * 21) }}
          transition={transition}
          fill={tick === 5 ? "#f5f9fc" : "none"}
          stroke="#dce6ef"
        />
      ))}
      <g key={label} className="posting-radar-axis-labels">
        {axes.map((axis, index) => {
          const highlighted = highlight === axis.id;
          const edge = point(index, 105);
          const position = point(index, 133);
          const previous = point(index - 1, 105);
          const next = point(index + 1, 105);
          const action = highlighted ? onHighlightAction : undefined;
          return (
            <g
              key={axis.id}
              data-radar-axis={axis.id}
              data-highlighted={highlighted || undefined}
              onClick={action}
              className={action ? "posting-radar-action-axis" : undefined}
            >
              {highlighted && (
                <polygon
                  points={`230,165 ${(previous.x + edge.x) / 2},${(previous.y + edge.y) / 2} ${edge.x},${edge.y} ${(next.x + edge.x) / 2},${(next.y + edge.y) / 2}`}
                  fill="#d0eeeb"
                />
              )}
              <line
                x1="230"
                y1="165"
                x2={edge.x}
                y2={edge.y}
                stroke={highlighted ? "#218987" : "#dce6ef"}
              />
              <text
                x={position.x}
                y={position.y}
                textAnchor="middle"
                fontSize="13"
                fill={highlighted ? "#096e73" : "#40596a"}
                fontWeight={highlighted ? 750 : 550}
              >
                {axis.labels.map((line, lineIndex) => (
                  <tspan key={line} x={position.x} dy={lineIndex ? 15 : 0}>
                    {line}
                  </tspan>
                ))}
              </text>
            </g>
          );
        })}
      </g>
      {[1, 2, 3, 4, 5].map((tick) => (
        <text
          key={tick}
          x="235"
          y={168 - tick * 21}
          fontSize="10"
          fill="#536e7f"
        >
          {tick}
        </text>
      ))}
      {reference && (
        <motion.g
          initial={{ opacity: reducedMotion ? 1 : 0 }}
          animate={{ opacity: 1 }}
          transition={{
            delay: reducedMotion ? 0 : 0.25,
            duration: reducedMotion ? 0 : 0.35,
          }}
          pointerEvents="none"
          aria-hidden="true"
        >
          <motion.polygon
            data-radar-reference={reference.kind}
            initial={false}
            animate={{
              points: outline((axis) => reference.levels[axis.id]! * 21),
            }}
            transition={transition}
            fill="#4e6ecf"
            fillOpacity=".10"
            stroke="#4e6ecf"
            strokeDasharray="6 4"
            strokeWidth="2.3"
            strokeLinejoin="round"
          />
          <g
            key={`${label}-reference-points`}
            className="posting-radar-axis-labels"
          >
            {axes.map((axis, index) => {
              const { x, y } = point(index, reference.levels[axis.id]! * 21);
              return (
                <circle
                  key={axis.id}
                  cx={x}
                  cy={y}
                  r="3"
                  fill="white"
                  stroke="#4e6ecf"
                  strokeWidth="1.7"
                />
              );
            })}
          </g>
        </motion.g>
      )}
      <motion.polygon
        data-radar-shape
        initial={false}
        animate={{ points: outline((axis) => axis.level * 21) }}
        transition={transition}
        fill="#208f97"
        fillOpacity=".18"
        stroke="#16838d"
        strokeWidth="2.5"
        strokeLinejoin="round"
        pointerEvents="none"
      />
      <g key={`${label}-points`} className="posting-radar-axis-labels">
        {axes.map((axis, index) => {
          const { x, y } = point(index, axis.level * 21);
          const action = axis.id === highlight ? onHighlightAction : undefined;
          return (
            <g
              key={axis.id}
              className={action ? "posting-radar-action-point" : undefined}
            >
              {action && (
                <>
                  <circle
                    className="posting-radar-point-halo"
                    cx={x}
                    cy={y}
                    r="12"
                  />
                  <circle
                    cx={x}
                    cy={y}
                    r="7.5"
                    fill="#ccece8"
                    pointerEvents="none"
                  />
                </>
              )}
              <RadarPoint
                x={x}
                y={y}
                color="#16838d"
                category={axis.name}
                series="내"
                score={axis.level}
                viewWidth={460}
                onSelect={action ?? (onSelect && (() => onSelect(axis.id)))}
                actionLabel={action ? "세부 분석 보기" : undefined}
                selected={onSelect ? highlight === axis.id : undefined}
              />
            </g>
          );
        })}
      </g>
    </svg>
  );
}

function FitScore({ score }: { score: number }) {
  const reducedMotion = useReducedMotion();
  const [display, setDisplay] = useState(0);
  useEffect(() => {
    if (reducedMotion) return;
    const counter = animate(0, score, {
      delay: 0.26,
      duration: 0.65,
      ease: "easeOut",
      onUpdate: (value) => setDisplay(Math.round(value)),
    });
    return () => counter.stop();
  }, [score, reducedMotion]);
  const visibleScore = reducedMotion ? score : display;

  return (
    <div className="posting-fit-score">
      <div
        className="posting-score-value"
        role="status"
        aria-label="공고 적합도"
      >
        <span className="sr-only">{score} / 100점</span>
        <svg viewBox="0 0 140 140" aria-hidden="true">
          <circle
            className="posting-score-ticks"
            cx="70"
            cy="70"
            r="66"
            pathLength="100"
          />
          <circle className="posting-score-track" cx="70" cy="70" r="55" />
          <circle
            className="posting-score-progress"
            cx="70"
            cy="70"
            r="55"
            pathLength="100"
            strokeDasharray="100"
            strokeDashoffset={100 - visibleScore}
            transform="rotate(-90 70 70)"
          />
        </svg>
        <span className="posting-score-number" aria-hidden="true">
          <b>{visibleScore}</b>
          <span>/ 100점</span>
        </span>
      </div>
      <div>
        <h4>공고 적합도</h4>
        <details>
          <summary>계산 기준</summary>
          <p>공고 전용 역량의 평균 LV를 100점 만점으로 환산했어요.</p>
        </details>
      </div>
    </div>
  );
}

function LevelEvidence({ axis }: { axis: DemoPostingAxis }) {
  const sources = new Map<string, DemoLvEvidence[]>();
  for (const item of axis.evidence) {
    const key = JSON.stringify([item.kind, item.project, item.document]);
    const items = sources.get(key);
    if (items) items.push(item);
    else sources.set(key, [item]);
  }
  return (
    <section
      className="posting-level-evidence"
      aria-label="LV 산정 근거"
      aria-live="polite"
      id="posting-level-evidence"
    >
      <header>
        <div>
          <h4>{axis.label} 근거</h4>
          <p>{axis.requirement}</p>
        </div>
        <strong className="posting-level-total">
          LV {demoAxisLevel(axis).toFixed(1)} / 5
        </strong>
      </header>
      <div className="posting-source-grid">
        {Array.from(sources, ([key, items]) => {
          const { kind, project, document } = items[0];
          const Icon = kind === "GitHub" ? GitBranch : FileText;
          const title = `${project} 프로젝트에서 찾은 근거`;
          return (
            <article
              key={key}
              className="posting-source-card"
              aria-label={title}
            >
              <div className="posting-source-meta">
                <span className="posting-source-kind">
                  <Icon aria-hidden="true" size={16} />
                  {kind}
                </span>
                <span className="posting-source-document">{document}</span>
              </div>
              <h5>{title}</h5>
              <ul className="posting-source-findings">
                {items.map((item, index) => (
                  <li key={`${item.location}-${item.criterion}-${index}`}>
                    <div className="posting-finding-heading">
                      <strong>{item.criterion}</strong>
                      <span>
                        {item.points.toFixed(1)} / {item.maxPoints}점
                      </span>
                    </div>
                    <p>{item.observation}</p>
                    <div className="posting-finding-location">
                      <span>출처</span>
                      {kind === "GitHub" ? (
                        <code>{item.location}</code>
                      ) : (
                        <span>{`${document}, ${item.location}`}</span>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            </article>
          );
        })}
      </div>
    </section>
  );
}

export function PostingRadarDemo({
  axes,
  benchmarks,
}: {
  axes: DemoPostingAxis[];
  benchmarks: DemoPostingBenchmark[];
}) {
  const [view, setView] = useState<"overview" | "posting">("overview");
  const [selectedAxis, setSelectedAxis] = useState(axes[0].label);
  const specific = view === "posting";
  const detailHeading = useRef<HTMLHeadingElement>(null);
  const moveFocus = useRef(false);
  const openDetail = () => {
    moveFocus.current = true;
    setView("posting");
  };
  useEffect(() => {
    if (specific && moveFocus.current) {
      detailHeading.current?.focus({ preventScroll: true });
      moveFocus.current = false;
    }
  }, [specific]);
  const selected = axes.find((axis) => axis.label === selectedAxis) ?? axes[0];
  const chart = specific
    ? axes.map((axis) => ({
        id: axis.label,
        name: axis.label,
        labels: [axis.label],
        level: demoAxisLevel(axis),
      }))
    : overview;
  const eligible = benchmarks
    .map(
      ({
        kind,
        count,
        levels,
        overviewLevels,
      }): RadarReference & { count: number } => ({
        kind,
        count,
        levels: specific ? levels : overviewLevels,
      }),
    )
    .filter(
      ({ count, levels }) =>
        count >= 3 &&
        chart.every(({ id }) => {
          const value = levels[id];
          return (
            typeof value === "number" &&
            Number.isFinite(value) &&
            value >= 0 &&
            value <= 5
          );
        }),
    );
  const reference =
    eligible.find(({ kind }) => kind === "successful") ??
    eligible.find(({ kind }) => kind === "competitors");
  const referenceName = reference ? benchmarkNames[reference.kind] : undefined;
  const score = Math.round(
    (axes.reduce((sum, axis) => sum + demoAxisLevel(axis), 0) /
      axes.length /
      5) *
      100,
  );

  return (
    <section
      className="personal-job-comparison posting-radar-demo"
      aria-label="예시 역량 비교"
    >
      <div className="posting-radar-demo-header">
        <div className="posting-radar-report-heading">
          <h3>역량 비교</h3>
          <Link
            href="/analysis/evidence?demo=radar"
            target="_blank"
            rel="noopener noreferrer"
          >
            역량 근거 보고서 <span aria-hidden="true">↗</span>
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
            onClick={() => setView("overview")}
          >
            기본 역량
          </button>
          <button
            type="button"
            aria-pressed={specific}
            onClick={() => setView("posting")}
          >
            공고 전용 역량
          </button>
        </div>
      </div>
      <div className="posting-radar-demo-body">
        <div className="posting-radar-card">
          <h4 ref={detailHeading} tabIndex={specific ? -1 : undefined}>
            {specific ? "이 공고의 전용 카테고리" : "내 기본 역량"}
          </h4>
          <Radar
            axes={chart}
            highlight={specific ? selected.label : strongest.id}
            label={specific ? "공고 전용 카테고리 LV" : "기본 역량 LV"}
            samples={overview.length * axes.length}
            onSelect={specific ? setSelectedAxis : undefined}
            onHighlightAction={specific ? undefined : openDetail}
            reference={reference}
          />
          <div className="posting-benchmark">
            <ul
              className="posting-benchmark-legend"
              aria-label="다각형 비교 범례"
            >
              <li>
                <i aria-hidden="true" />내 LV
              </li>
              {reference && (
                <li className="posting-benchmark-reference">
                  <i aria-hidden="true" />
                  {referenceName} (총 {reference.count}명)
                </li>
              )}
            </ul>
            {reference?.kind === "competitors" && (
              <p>이 공고에 합격자 자료가 없어 경쟁자 평균을 표시합니다.</p>
            )}
            {!reference && (
              <p>이 공고의 비교 데이터가 아직 충분하지 않습니다.</p>
            )}
          </div>
        </div>
        {specific ? (
          <div className="posting-radar-result">
            <FitScore score={score} />
            <div className="posting-radar-key">
              <h4>세부 역량과 근거</h4>
              <ul className="posting-radar-skills">
                {axes.map((axis) => {
                  const level = demoAxisLevel(axis);
                  const average = reference?.levels[axis.label];
                  return (
                    <li key={axis.label}>
                      <button
                        type="button"
                        onClick={() => setSelectedAxis(axis.label)}
                        aria-pressed={selected.label === axis.label}
                        aria-controls="posting-level-evidence"
                      >
                        <span className="posting-skill-name">
                          <strong>{axis.label}</strong>
                          <small>{axis.evidence.length}개 근거</small>
                        </span>
                        <span className="posting-skill-levels">
                          <b>내 LV {level.toFixed(1)}</b>
                          {average !== undefined && (
                            <span className="posting-skill-average">
                              {referenceName} {average.toFixed(1)}
                            </span>
                          )}
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            </div>
          </div>
        ) : (
          <div className="posting-radar-key posting-radar-overview">
            <h4>기본 역량별 LV</h4>
            <button
              type="button"
              className="posting-strongest-action"
              onClick={openDetail}
            >
              <span className="posting-strongest-title">
                <span>가장 높은 역량</span>
                <strong>{strongest.name}</strong>
              </span>
              <span className="posting-skill-levels">
                <b>내 LV {strongest.level.toFixed(1)}</b>
                {reference && (
                  <span className="posting-skill-average">
                    {referenceName} {reference.levels[strongest.id]?.toFixed(1)}
                  </span>
                )}
              </span>
              <span className="posting-strongest-cta">
                세부 분석 보기 <ArrowRight aria-hidden="true" size={16} />
              </span>
            </button>
            <ul>
              {overview
                .filter((axis) => axis.id !== strongest.id)
                .map((axis) => (
                  <li key={axis.id}>
                    <span>{axis.name}</span>
                    <span className="posting-skill-levels">
                      <b>내 LV {axis.level.toFixed(1)}</b>
                      {reference && (
                        <span className="posting-skill-average">
                          {referenceName}{" "}
                          {reference.levels[axis.id]?.toFixed(1)}
                        </span>
                      )}
                    </span>
                  </li>
                ))}
            </ul>
          </div>
        )}
      </div>
      {specific && <LevelEvidence axis={selected} />}
    </section>
  );
}
