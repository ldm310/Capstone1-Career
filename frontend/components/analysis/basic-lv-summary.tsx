import { visibleSkillCategories } from "@/lib/skill-categories";
import type { LvCategoryCode } from "@/types/lv-stat";

type CategoryScore = { code: LvCategoryCode; name: string; lv: number | null };

export function BasicLvSummary({
  categories,
}: {
  categories: CategoryScore[];
}) {
  const axes = categories.map((category) => ({
    ...category,
    labels: visibleSkillCategories.find(({ code }) => code === category.code)
      ?.label ?? [category.name],
  }));
  const complete = axes.every(({ lv }) => lv !== null);
  const point = (index: number, level: number) => {
    const angle = (index * 2 * Math.PI) / axes.length - Math.PI / 2;
    const radius = level * 20;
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
    <div className="analysis-lv-overview">
      <figure className="analysis-lv-chart">
        <svg viewBox="0 0 440 325" role="img" aria-label="기본 역량 7각형">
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
            const label = point(index, 6.35);
            return (
              <g key={axis.code} data-analysis-axis={axis.code}>
                <line
                  x1="220"
                  y1="161"
                  x2={end.x}
                  y2={end.y}
                  stroke="#d7e3ec"
                />
                <text
                  x={label.x}
                  y={label.y}
                  textAnchor="middle"
                  fill="#274b63"
                  fontSize="13"
                  fontWeight="600"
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
                <title>
                  {name} LV {lv.toFixed(1)}
                </title>
              </circle>
            );
          })}
        </svg>
        <figcaption>기본 역량, LV 0–5</figcaption>
      </figure>
      <ul aria-label="기본 역량별 LV">
        {categories.map(({ code, name, lv }) => (
          <li key={code}>
            <span>{name}</span>{" "}
            <strong>{lv === null ? "판정 불가" : `LV ${lv.toFixed(1)}`}</strong>
          </li>
        ))}
      </ul>
    </div>
  );
}
