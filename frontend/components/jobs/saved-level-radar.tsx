import "../../app/member-evidence.css";
import {
  visibleSkillCategories as skillCategories,
  hasVisibleSkillCategory,
} from "@/lib/skill-categories";
import {
  formatPostingLv,
  formatPostingLvLabel,
  postingLv,
  postingLvMax,
} from "@/lib/job-evidence";
import type { DisplayPostingRow, PublicPostingLevels } from "@/types/lv-public";
import type { LvCategoryCode } from "@/types/lv-stat";
import { RadarAxisHighlight, RadarPoint } from "./radar-point";

const competitorLabel = "경쟁자 평균";
const acceptedLabel = "합격자 평균";
const noCompetitors =
  "지원 완료한 다른 회원 중 평가 가능한 경쟁자가 3명 이상이면 평균이 표시돼요.";
const lvTicks = [1, 2, 3, 4, postingLvMax];

// 레이더 축 하나: 카테고리와 내 LV, 비교 LV (0–5).
type Axis = (typeof skillCategories)[number] & {
  mine: number | null;
  lines: number;
  reference: number | null;
  accepted: number | null;
};

// 2판 결과는 API의 축 점수와 집단별 평균을 사용한다.
function answerAxes(
  lineAxes: PublicPostingLevels["axes"],
  reference: PublicPostingLevels["reference"] | undefined,
  acceptedReference: PublicPostingLevels["acceptedReference"],
): Axis[] {
  return skillCategories.flatMap((category) => {
    const code = category.code as LvCategoryCode;
    const axis = lineAxes[code];
    if (!axis) return [];
    const average = reference?.axes[code];
    const acceptedAverage = acceptedReference?.axes[code];
    return [
      {
        ...category,
        mine: postingLv(axis.score),
        lines: axis.lines,
        reference: average == null ? null : postingLv(average),
        accepted: acceptedAverage == null ? null : postingLv(acceptedAverage),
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
        mine: postingLv(
          items.reduce((sum, row) => sum + row.score, 0) / items.length,
        ),
        lines: items.length,
        accepted: null,
        reference:
          references.length === items.length
            ? postingLv(
                references.reduce((sum, row) => sum + row.referenceScore!, 0) /
                  references.length,
              )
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
  acceptedReference,
  hints,
  highlighted,
  pendingCategories,
}: {
  levels: DisplayPostingRow[];
  // LV_STAT 결과 라벨(PostingLevels.labels). axes가 없는 확정 결과에서는 라벨이 있으면 비교선을 숨긴다.
  labels?: string[];
  // RDS·체험 화면에서 축 점수가 없으면 행을 카테고리마다 평균한다.
  axes?: PublicPostingLevels["axes"];
  reference?: PublicPostingLevels["reference"];
  acceptedReference?: PublicPostingLevels["acceptedReference"];
  // 매핑을 기다리는 공고 등 사용자에게 필요한 안내. 빈 차트에도 보인다.
  hints?: string[];
  highlighted?: LvCategoryCode;
  pendingCategories?: string[];
}) {
  const pending = pendingCategories !== undefined;
  const className = pending
    ? "saved-level-radar"
    : "personal-radar-card saved-level-radar";
  const axes: Axis[] = pendingCategories
    ? skillCategories
        .filter(({ code }) => pendingCategories.includes(code))
        .map((category) => ({
          ...category,
          mine: null,
          reference: null,
          accepted: null,
          lines: 0,
        }))
    : lineAxes
      ? answerAxes(lineAxes, reference, acceptedReference)
      : rowAxes(levels);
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
        {axes.length > 0 && (
          <p>
            {pending
              ? "공고에서 요구하는 역량"
              : "카테고리별 역량 문장 LV 평균, 0–5"}
          </p>
        )}
      </div>
    </header>
  );
  if (!axes.length) {
    return (
      <section className={className} aria-label="공고별 LV 비교">
        {heading}
        <p>
          {pending
            ? "이 공고의 역량 카테고리를 준비 중이에요."
            : "현재 표시할 카테고리의 평가 결과가 없습니다."}
        </p>
        {notes}
      </section>
    );
  }
  const primary = highlighted
    ? (axes.find(({ code }) => code === highlighted) ??
      axes.reduce((best, axis) => (axis.lines > best.lines ? axis : best)))
    : null;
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
  const comparisons: {
    kind: "reference" | "accepted";
    label: string;
    legend: string;
    color: string;
  }[] = [];
  if (hasReference) {
    comparisons.push({
      kind: "reference",
      label: referenceLabel,
      legend:
        lineAxes && reference
          ? `${competitorLabel}(${reference.count}명)`
          : referenceLabel,
      color: "#3973eb",
    });
  }
  if (acceptedReference && axes.every((axis) => axis.accepted !== null)) {
    comparisons.push({
      kind: "accepted",
      label: acceptedLabel,
      legend: `${acceptedLabel}(총 ${acceptedReference.count}명)`,
      color: "#ad6318",
    });
  }
  const mine = {
    kind: "mine" as const,
    label: "내 LV",
    legend: demo ? "내 LV (더미)" : "내 LV",
    color: "#479b45",
  };
  const series = pending ? [] : [...comparisons, mine];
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
        const p = point(index, (value(axis) / postingLvMax) * 118);
        return `${p.x},${p.y}`;
      })
      .join(" ");
  const description = axes
    .map((axis) => {
      if (axis.mine === null) return axis.name;
      const scores = comparisons.map(
        ({ kind, label }) => `${label} LV ${formatPostingLv(axis[kind]!)}`,
      );
      return `${axis.name}: ${[`내 LV ${formatPostingLv(axis.mine)}`, ...scores].join(", ")}`;
    })
    .join(". ");
  return (
    <section className={className} aria-label="공고별 LV 비교">
      {heading}
      {series.length > 0 && (
        <div className="saved-level-legend">
          {series.map(({ kind, legend }) => (
            <span key={kind}>
              <i className={kind} aria-hidden="true" />
              {legend}
            </span>
          ))}
        </div>
      )}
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
          {lvTicks
            .map((tick) => (
              <polygon
                key={tick}
                points={polygon(() => tick)}
                fill={tick === postingLvMax ? "#f7f9ff" : "none"}
                stroke="#dce4ef"
              />
            ))
            .reverse()}
          {axes.map((axis, index) => {
            const edge = point(index, 118),
              label = point(index, 159);
            const selected = primary?.code === axis.code;
            return (
              <g
                key={axis.code}
                data-analysis-axis={axis.code}
                data-highlighted={selected || undefined}
              >
                <line
                  x1="260"
                  y1="200"
                  x2={edge.x}
                  y2={edge.y}
                  stroke="#e0e7ef"
                />
                {selected && <RadarAxisHighlight x={edge.x} y={edge.y} />}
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
                  fill={selected ? "#165774" : "#43566d"}
                  fontWeight={selected ? 750 : undefined}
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
          {lvTicks.map((tick) => (
            <text
              key={tick}
              x="266"
              y={203 - (tick / postingLvMax) * 118}
              fontSize="9"
              fill="#536278"
            >
              {tick}
            </text>
          ))}
          {series.map(({ kind, color }) => (
            <polygon
              key={kind}
              data-series={kind}
              data-analysis-result=""
              points={polygon((axis) => axis[kind]!)}
              fill={color}
              fillOpacity={kind === "mine" ? ".23" : ".14"}
              stroke={color}
              strokeWidth="2.5"
              strokeLinejoin="round"
              strokeDasharray={kind === "accepted" ? "5 4" : undefined}
            />
          ))}
          {axes.flatMap((axis, index) =>
            series.map(({ kind, label, color }) => {
              const score = axis[kind]!;
              const p = point(index, (score / postingLvMax) * 118);
              return (
                <RadarPoint
                  key={`${axis.code}-${kind}`}
                  kind={kind}
                  x={p.x}
                  y={p.y}
                  color={color}
                  category={axis.name.replaceAll("·", ", ")}
                  series={kind === "mine" ? "내" : label}
                  score={score}
                />
              );
            }),
          )}
        </svg>
      ) : (
        <ul className="saved-level-bars" aria-label="카테고리별 LV">
          {axes.map((axis) => (
            <li
              key={axis.code}
              data-analysis-axis={axis.code}
              data-highlighted={primary?.code === axis.code || undefined}
            >
              <h5>{axis.name}</h5>
              {axis.mine === null && (
                <p className="saved-level-hint">평가 대기</p>
              )}
              {axis.mine !== null && (
                <>
                  <div className="saved-level-track" aria-hidden="true">
                    {series.map(({ kind }) => {
                      const position = `${(axis[kind]! / postingLvMax) * 100}%`;
                      return (
                        <span
                          key={kind}
                          data-series={kind}
                          style={
                            kind === "mine"
                              ? { width: position }
                              : { left: position }
                          }
                        />
                      );
                    })}
                  </div>
                  <div className="saved-level-bar-values">
                    {[mine, ...comparisons].map(({ kind, label }) => (
                      <span
                        key={kind}
                        role="meter"
                        aria-label={`${axis.name} ${label}`}
                        aria-valuemin={0}
                        aria-valuemax={postingLvMax}
                        aria-valuenow={axis[kind]!}
                      >
                        <i className={kind} aria-hidden="true" />
                        {kind === "mine" ? "내" : label}{" "}
                        <strong>{formatPostingLvLabel(axis[kind]!)}</strong>
                      </span>
                    ))}
                  </div>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
      {primary && (
        <div className="posting-competency-highlight">
          <i aria-hidden="true" /> 공고 핵심 축 <strong>{primary.name}</strong>
        </div>
      )}
      {!pending && axes.length >= 3 && (
        <p className="personal-comparison-note">
          점에 마우스를 올리거나 선택하면 LV 표시
        </p>
      )}
    </section>
  );
}
