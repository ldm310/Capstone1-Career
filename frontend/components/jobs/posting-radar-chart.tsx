"use client";

import { useEffect, useState } from "react";
import { animate, motion, useReducedMotion } from "motion/react";
import { RadarPoint } from "./radar-point";
import "../../app/posting-radar-demo.css";

export type PostingRadarAxis = {
  id: string;
  name: string;
  labels: readonly string[];
  level: number | null;
};
export type RadarReference = {
  kind: "successful" | "competitors";
  levels: Readonly<Partial<Record<string, number>>>;
};

export function PostingRadarChart({
  axes,
  highlight,
  label,
  samples,
  onSelect,
  onHighlightAction,
  reference,
  showScale = true,
  spreadLabels = false,
}: {
  axes: PostingRadarAxis[];
  highlight?: string;
  label: string;
  samples: number;
  onSelect?: (id: string) => void;
  onHighlightAction?: () => void;
  reference?: RadarReference;
  showScale?: boolean;
  spreadLabels?: boolean;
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
  const outline = (radiusOf: (axis: PostingRadarAxis) => number) => {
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
          className="posting-radar-grid-line"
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
          const labelX =
            spreadLabels && position.y > 250
              ? position.x + Math.sign(position.x - 230) * 22
              : position.x;
          const labelY =
            spreadLabels && showScale && index === 0 && axis.labels.length > 1
              ? position.y - 9
              : position.y;
          const labelLineHeight = spreadLabels ? 28 : 15;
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
                className="posting-radar-grid-line"
                x1="230"
                y1="165"
                x2={edge.x}
                y2={edge.y}
                stroke={highlighted ? "#218987" : "#dce6ef"}
              />
              <text
                x={labelX}
                y={labelY}
                textAnchor="middle"
                fontSize="13"
                fill={highlighted ? "#096e73" : "#40596a"}
                fontWeight={highlighted ? 750 : 550}
              >
                {axis.labels.map((line, lineIndex) => (
                  <tspan key={line} x={labelX} dy={lineIndex ? labelLineHeight : 0}>
                    {line}
                  </tspan>
                ))}
              </text>
            </g>
          );
        })}
      </g>
      {showScale &&
        [1, 2, 3, 4, 5].map((tick) => (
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
      {axes.length >= 3 && axes.every(({ level }) => level !== null) ? (
        <motion.polygon
          data-radar-shape
          initial={false}
          animate={{ points: outline((axis) => axis.level! * 21) }}
          transition={transition}
          fill="#208f97"
          fillOpacity=".18"
          stroke="#16838d"
          strokeWidth="2.5"
          strokeLinejoin="round"
          pointerEvents="none"
        />
      ) : (
        axes.map((axis, index) => {
          const nextIndex = (index + 1) % axes.length;
          const next = axes[nextIndex];
          if (axis.level === null || next.level === null || index === nextIndex)
            return null;
          const from = point(index, axis.level * 21);
          const to = point(nextIndex, next.level * 21);
          return (
            <line
              key={axis.id}
              x1={from.x}
              y1={from.y}
              x2={to.x}
              y2={to.y}
              stroke="#16838d"
              strokeWidth="2.5"
            />
          );
        })
      )}
      <g key={`${label}-points`} className="posting-radar-axis-labels">
        {axes.map((axis, index) => {
          if (axis.level === null) return null;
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

export function FitScore({
  score,
  scoredRequirements,
}: {
  score: number | null;
  scoredRequirements?: number;
}) {
  const reducedMotion = useReducedMotion();
  const [display, setDisplay] = useState(0);
  useEffect(() => {
    if (score === null) return;
    if (reducedMotion) {
      const frame = requestAnimationFrame(() => setDisplay(score));
      return () => cancelAnimationFrame(frame);
    }
    const counter = animate(0, score, {
      delay: 0.26,
      duration: 0.65,
      ease: "easeOut",
      onUpdate: (value) => setDisplay(Math.round(value)),
    });
    return () => counter.stop();
  }, [score, reducedMotion]);
  const visibleScore = score === null ? null : display;

  return (
    <div className="posting-fit-score">
      <div
        className="posting-score-value"
        role="status"
        aria-label="공고 적합도"
      >
        <span className="sr-only">
          {score === null ? "점수 미산정, 100점 기준" : `${score} / 100점`}
        </span>
        <svg viewBox="0 0 140 140" aria-hidden="true">
          <circle
            className="posting-score-ticks"
            cx="70"
            cy="70"
            r="66"
            pathLength="100"
          />
          <circle className="posting-score-track" cx="70" cy="70" r="55" />
          {visibleScore !== null && (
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
          )}
        </svg>
        <span className="posting-score-number" aria-hidden="true">
          <b>{visibleScore ?? "—"}</b>
          <span>/ 100점</span>
        </span>
      </div>
      <div>
        <h4>공고 적합도</h4>
        {score === null ? (
          <p className="posting-fit-pending">
            내 역량 분석 후 표시
          </p>
        ) : (
          <details>
            <summary>계산 기준</summary>
            <p>
              {scoredRequirements === undefined
                ? "공고 전용 역량의 평균 LV를 100점 만점으로 환산했어요."
                : `점수를 산정한 요구사항 ${scoredRequirements}개의 평균입니다.`}
            </p>
          </details>
        )}
      </div>
    </div>
  );
}
