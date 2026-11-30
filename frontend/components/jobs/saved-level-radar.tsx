import Link from "next/link";
import "../../app/member-evidence.css";
import {
  visibleSkillCategories as skillCategories,
  hasVisibleSkillCategory,
} from "@/lib/skill-categories";
import type { DisplayPostingRow, PublicPostingLevels } from "@/types/lv-public";
import type { LvCategoryCode } from "@/types/lv-stat";
import type { LvReference } from "@/types/posting-level";
import { RadarPoint } from "./radar-point";

// 2판 답의 파란 선: 그 공고를 ★한 다른 회원(3명 이상)의 축마다 평균(약속 C5). 3명이 안 되면 답에 없다.
const competitorLabel = "경쟁자 평균";
const noCompetitors = "경쟁자가 3명 이상이면 비교선이 보입니다";

// 레이더 축 하나: 카테고리와 내 값·비교 값(0~100).
type Axis = (typeof skillCategories)[number] & {
  mine: number;
  reference: number | null;
};

// 2판 답의 축: 답의 axes에 있는 카테고리만 카테고리 차례로 둔다. 값은 그 축 값과 경쟁자 평균이다(행으로 다시 내지 않는다).
function answerAxes(
  lineAxes: PublicPostingLevels["axes"],
  reference: LvReference | null | undefined,
): Axis[] {
  return skillCategories.flatMap((category) => {
    const code = category.code as LvCategoryCode;
    const axis = lineAxes[code];
    if (!axis) return [];
    return [
      {
        ...category,
        mine: axis.score,
        reference: reference?.axes[code] ?? null,
      },
    ];
  });
}

// axes가 없는 답(RDS·체험 화면)에서 행이 놓이는 축. usedCodes가 있는 행(LV_STAT)은 점수를 낸 카테고리에만 놓아,
// LV가 없는(판정 불가) 축이 다른 카테고리의 점수를 받지 않게 한다. RDS 행은 usedCodes가 없어 문장의 카테고리에 놓는다.
const axisCodes = (row: DisplayPostingRow) =>
  row.usedCodes ?? row.categoryCodes;

// axes가 없는 답의 축: 카테고리마다 그 축에 놓이는 행의 평균. 비교 값은 모든 행에 있을 때만 평균한다.
function rowAxes(levels: DisplayPostingRow[]): Axis[] {
  return skillCategories.flatMap((category) => {
    const items = levels.filter((row) =>
      axisCodes(row).includes(category.code),
    );
    if (!items.length) return [];
    const references = items.filter((row) => row.referenceScore !== null);
    return [
      {
        ...category,
        mine: items.reduce((sum, row) => sum + row.score, 0) / items.length,
        reference:
          references.length === items.length
            ? references.reduce((sum, row) => sum + row.referenceScore!, 0) /
              references.length
            : null,
      },
    ];
  });
}

export function SavedLevelRadar({
  levels,
  labels,
  axes: lineAxes,
  reference,
  hints,
  evidenceHref,
}: {
  levels: DisplayPostingRow[];
  // LV_STAT 결과 라벨(PostingLevels.labels). axes가 없는 확정 결과에서는 라벨이 있으면 비교선을 숨긴다.
  labels?: string[];
  // LV_STAT 2판 답의 공개 축 값과 경쟁자 평균. axes가 있으면 축과 축 값은 axes에서만 낸다(행으로 다시
  // 내지 않는다). 없으면(RDS·체험 화면) 지금처럼 행을 카테고리마다 평균한다.
  axes?: PublicPostingLevels["axes"];
  reference?: LvReference | null;
  // 매핑을 기다리는 공고 등 사용자에게 필요한 안내. 빈 차트에도 보인다.
  hints?: string[];
  evidenceHref?: string;
}) {
  const axes = lineAxes ? answerAxes(lineAxes, reference) : rowAxes(levels);
  const visibleLevels = levels.filter((row) =>
    hasVisibleSkillCategory(axisCodes(row)),
  );
  const demo = visibleLevels.some((row) => row.evaluationKind === "DEMO");
  const kinds = new Set(visibleLevels.map((row) => row.referenceKind));
  const notes = hints?.map((hint) => (
    <p key={hint} className="saved-level-hint">
      {hint}
    </p>
  ));
  const heading = (
    <header className="evidence-radar-heading">
      <div>
        <h4>공고별 LV 비교</h4>
        {axes.length > 0 && <p>카테고리별 역량 문장 LV 평균, 0–100</p>}
      </div>
      {evidenceHref && <Link href={evidenceHref}>역량 근거</Link>}
    </header>
  );
  if (!axes.length) {
    return (
      <section className="personal-radar-card saved-level-radar">
        {heading}
        <p>현재 표시할 카테고리의 평가 결과가 없습니다.</p>
        {notes}
      </section>
    );
  }
  // 2판 답은 모든 축에 경쟁자 평균이 있을 때 라벨이 있어도 파란 선을 그린다. 그 밖의 답은 지금처럼 라벨이 없고
  // 모든 축에 비교 값이 있으며 비교 값의 종류가 하나일 때만 그린다.
  const hasReference = lineAxes
    ? !!reference && axes.every((axis) => axis.reference !== null)
    : (demo || !labels?.join(" · ")) &&
      axes.every((axis) => axis.reference !== null) &&
      kinds.size === 1;
  const referenceLabel = lineAxes
    ? competitorLabel
    : kinds.has("SYNTHETIC_APPLICANTS")
      ? "경쟁자 평균 (더미)"
      : kinds.has("VERIFIED_APPLICANTS")
        ? "경쟁자 평균"
        : "공고 기준";
  // 2판 답의 범례에는 경쟁자 수를 붙인다.
  const legendLabel =
    lineAxes && reference
      ? `${competitorLabel}(${reference.count}명)`
      : referenceLabel;
  const point = (index: number, radius: number) => {
    const angle = (index * 2 * Math.PI) / axes.length - Math.PI / 2;
    return {
      x: 260 + Math.cos(angle) * radius,
      y: 200 + Math.sin(angle) * radius,
    };
  };
  const polygon = (value: (axis: (typeof axes)[number]) => number) =>
    axes
      .map((axis, index) => {
        const p = point(index, (value(axis) / 100) * 118);
        return `${p.x},${p.y}`;
      })
      .join(" ");
  const description = axes
    .map(
      (axis) =>
        `${axis.name}: 내 LV ${axis.mine.toFixed(1)}${hasReference ? `, ${referenceLabel} LV ${axis.reference!.toFixed(1)}` : ""}`,
    )
    .join(". ");
  return (
    <section
      className="personal-radar-card saved-level-radar"
      aria-label="공고별 LV 비교"
    >
      {heading}
      <div className="saved-level-legend">
        {hasReference && (
          <span>
            <i className="reference" />
            {legendLabel}
          </span>
        )}
        <span>
          <i className="mine" />내 LV{demo ? " (더미)" : ""}
        </span>
      </div>
      {notes}
      {lineAxes && !hasReference && (
        <p className="saved-level-hint">{noCompetitors}</p>
      )}
      {axes.length >= 3 ? (
        <svg
          viewBox="0 0 520 400"
          role="group"
          aria-label={description}
          data-testid="saved-level-radar"
        >
          <title>공고별 LV 비교</title>
          <desc>{description}</desc>
          {[20, 40, 60, 80, 100]
            .map((tick) => (
              <polygon
                key={tick}
                points={polygon(() => tick)}
                fill={tick === 100 ? "#f7f9ff" : "none"}
                stroke="#dce4ef"
              />
            ))
            .reverse()}
          {axes.map((axis, index) => {
            const edge = point(index, 118),
              label = point(index, 159);
            return (
              <g key={axis.code}>
                <line
                  x1="260"
                  y1="200"
                  x2={edge.x}
                  y2={edge.y}
                  stroke="#e0e7ef"
                />
                <text
                  x={label.x}
                  y={label.y}
                  textAnchor={
                    Math.abs(label.x - 260) < 10
                      ? "middle"
                      : label.x > 260
                        ? "start"
                        : "end"
                  }
                  fontSize="11"
                  fill="#43566d"
                >
                  {axis.label.map((line, i) => (
                    <tspan key={line} x={label.x} dy={i ? 14 : 0}>
                      {line.replaceAll("·", ", ")}
                    </tspan>
                  ))}
                </text>
              </g>
            );
          })}
          {[20, 40, 60, 80, 100].map((tick) => (
            <text
              key={tick}
              x="266"
              y={203 - (tick / 100) * 118}
              fontSize="9"
              fill="#536278"
            >
              {tick}
            </text>
          ))}
          {hasReference && (
            <polygon
              data-series="reference"
              points={polygon((axis) => axis.reference!)}
              fill="#3973eb"
              fillOpacity=".14"
              stroke="#3973eb"
              strokeWidth="2.5"
              strokeLinejoin="round"
            />
          )}
          <polygon
            data-series="mine"
            points={polygon((axis) => axis.mine)}
            fill="#55ae54"
            fillOpacity=".23"
            stroke="#479b45"
            strokeWidth="2.5"
            strokeLinejoin="round"
          />
          {axes.flatMap((axis, index) =>
            [
              ...(hasReference
                ? [
                    {
                      kind: "reference",
                      score: axis.reference!,
                      color: "#3973eb",
                    },
                  ]
                : []),
              { kind: "mine", score: axis.mine, color: "#479b45" },
            ].map((series) => {
              const p = point(index, (series.score / 100) * 118);
              return (
                <RadarPoint
                  key={`${axis.code}-${series.kind}`}
                  kind={series.kind}
                  x={p.x}
                  y={p.y}
                  color={series.color}
                  category={axis.name.replaceAll("·", ", ")}
                  series={series.kind === "mine" ? "내" : referenceLabel}
                  score={series.score}
                />
              );
            }),
          )}
        </svg>
      ) : (
        <p className="personal-comparison-note">
          {axes
            .map(
              (axis) =>
                `${axis.name} LV ${axis.mine.toFixed(1)}${lineAxes && hasReference ? ` (${competitorLabel} ${axis.reference!.toFixed(1)})` : ""}`,
            )
            .join(",  ")}
        </p>
      )}
      <p className="personal-comparison-note">
        중심 0, 바깥선 100, 점에 마우스를 올리거나 선택하면 LV 표시
      </p>
    </section>
  );
}
