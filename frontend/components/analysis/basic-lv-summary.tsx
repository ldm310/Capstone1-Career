import {
  programmingLanguageCategoryName,
  visibleSkillCategories,
} from "@/lib/skill-categories";
import type { LvCategoryCode } from "@/types/lv-stat";

export type CategoryScore = {
  code: LvCategoryCode;
  name: string;
  lv: number | null;
};

export function BasicLvSummary({
  categories,
  highlighted,
  chartOnly = false,
}: {
  categories: CategoryScore[];
  highlighted?: LvCategoryCode;
  chartOnly?: boolean;
}) {
  const axes = categories.map((category) => ({
    ...category,
    name:
      category.code === "L" ? programmingLanguageCategoryName : category.name,
    labels: visibleSkillCategories.find(({ code }) => code === category.code)
      ?.label ?? [category.name],
  }));
  const complete = axes.every(({ lv }) => lv !== null);
  const point = (index: number, level: number, padding = 0) => {
    const angle = (index * 2 * Math.PI) / axes.length - Math.PI / 2;
    const radius = level * 20 + padding;
    return {
      x: 220 + Math.cos(angle) * radius,
      y: 161 + Math.sin(angle) * radius,
    };
  };
  const outline = (level: (axis: CategoryScore) => number) =>
    axes
      .map((axis, index) => {
        const { x, y } = point(index, level(axis));
        return `${x},${y}`;
      })
      .join(" ");
  return (
    <div
      className={
        chartOnly
          ? "analysis-lv-overview is-chart-only"
          : "analysis-lv-overview"
      }
    >
      <figure className="analysis-lv-chart">
        <svg viewBox="-12 -12 464 349" role="img" aria-label="기본 역량 7각형">
          <title>기본 역량 7각형</title>
          <desc>
            {axes
              .map(
                ({ name, lv }) =>
                  `${name} ${lv === null ? "판정 불가" : `LV ${lv.toFixed(1)}`}`,
              )
              .join(", ")}
          </desc>
          {[5, 4, 3, 2, 1].map((level) => (
            <polygon
              key={level}
              points={outline(() => level)}
              fill={level === 5 ? "#f3f8fb" : "none"}
              stroke="#d7e3ec"
            />
          ))}
          {axes.map((axis, index) => {
            const end = point(index, 5);
            const label = point(index, 5, 35);
            const textAnchor =
              Math.abs(label.x - 220) < 1
                ? "middle"
                : label.x > 220
                  ? "start"
                  : "end";
            const isHighlighted = axis.code === highlighted;
            return (
              <g
                key={axis.code}
                data-analysis-axis={axis.code}
                data-highlighted={isHighlighted || undefined}
              >
                <line
                  x1="220"
                  y1="161"
                  x2={end.x}
                  y2={end.y}
                  stroke="#d7e3ec"
                />
                {isHighlighted && (
                  <g
                    transform={`translate(${end.x} ${end.y})`}
                    aria-hidden="true"
                  >
                    <circle
                      className="analysis-lv-halo"
                      r="15"
                      fill="#c8e8f8"
                    />
                    <circle
                      className="analysis-lv-pulse"
                      r="8"
                      fill="none"
                      stroke="#257786"
                      strokeWidth="1.3"
                    />
                    <circle
                      r="4.5"
                      fill="#fbfdfe"
                      stroke="#257786"
                      strokeWidth="2"
                    />
                  </g>
                )}
                <text
                  x={label.x}
                  y={label.y - (axis.labels.length - 1) * 7.5}
                  textAnchor={textAnchor}
                  dominantBaseline="central"
                  fill={isHighlighted ? "#165774" : "#274b63"}
                  fontSize="13"
                  fontWeight={isHighlighted ? 800 : 600}
                >
                  {axis.labels.map((line, lineIndex) => (
                    <tspan key={line} x={label.x} dy={lineIndex ? 15 : 0}>
                      {line}
                    </tspan>
                  ))}
                </text>
              </g>
            );
          })}
          {complete ? (
            <polygon
              data-analysis-result="complete"
              points={outline(({ lv }) => lv!)}
              fill="#208f97"
              fillOpacity=".2"
              stroke="#16838d"
              strokeWidth="2.5"
              strokeLinejoin="round"
            />
          ) : (
            axes.map((axis, index) => {
              const nextIndex = (index + 1) % axes.length;
              const next = axes[nextIndex];
              if (axis.lv === null || next.lv === null) return null;
              const from = point(index, axis.lv);
              const to = point(nextIndex, next.lv);
              return (
                <line
                  key={axis.code}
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
          {[1, 2, 3, 4, 5].map((level) => (
            <text
              key={level}
              x="226"
              y={164 - level * 20}
              fill="#526d80"
              fontSize="10"
            >
              {level}
            </text>
          ))}
          {axes.map(({ code, name, lv }, index) => {
            if (lv === null) return null;
            const { x, y } = point(index, lv);
            return (
              <circle
                key={code}
                cx={x}
                cy={y}
                r="4"
                fill="white"
                stroke="#16838d"
                strokeWidth="2"
                data-analysis-point={code}
              >
                <title>{`${name} LV ${lv.toFixed(1)}`}</title>
              </circle>
            );
          })}
        </svg>
        <figcaption>기본 역량, LV 0–5</figcaption>
      </figure>
      {!chartOnly && (
        <ul aria-label="기본 역량별 LV">
          {axes.map(({ code, name, lv }) => (
            <li key={code}>
              <span>{name}</span>{" "}
              <strong>
                {lv === null ? "판정 불가" : `LV ${lv.toFixed(1)}`}
              </strong>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
