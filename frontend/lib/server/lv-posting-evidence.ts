import "server-only";
import { names } from "@/lib/lv-stat/evidence-rules";
import {
  distinctLines,
  lineRow,
  lvScoredCodes,
  postingAxes,
  type LvCategorySelection,
  type LvSelectionInput,
} from "@/lib/lv-stat/lines";
import {
  branchLabel,
  kindLabel,
  nameLabel,
} from "@/lib/lv-stat/posting-evidence-labels";
import {
  publicPostingDetail,
  publicRequirements,
  type PublicRequirement,
} from "@/lib/server/backend-jobs";
import { timestamp } from "@/lib/server/lv-evidence";
import { postingRadarReferences } from "@/lib/server/lv-competitors";
import { postingLines } from "@/lib/server/lv-lines";
import { lineKey } from "@/lib/server/lv-mapping";
import { readProfile } from "@/lib/server/lv-stat";
import type {
  LvAnyProfile,
  LvCategoryCode,
  LvLineRecord,
} from "@/types/lv-stat";
import type {
  LvPostingEvidence,
  LvPostingEvidenceCategory,
  LvPostingEvidenceItem,
  LvPostingRadar,
} from "@/types/lv-posting-evidence";

type Original = Pick<LvPostingEvidenceItem, "text" | "requirements">;
function originalsByKey(requirements: PublicRequirement[]) {
  const originals = new Map<string, Original>();
  for (const { text, category } of requirements) {
    const key = lineKey(text);
    if (!key) continue;
    const original: Original = originals.get(key) ?? { text, requirements: [] };
    if (!original.requirements.includes(category)) {
      if (category === "필수") original.requirements.unshift(category);
      else original.requirements.push(category);
    }
    originals.set(key, original);
  }
  return originals;
}
function inputLabel(input: LvSelectionInput, code: LvCategoryCode) {
  switch (input.source) {
    case "category":
      return names[code] + " 전체";
    case "tech":
      return "기술 · " + nameLabel(input.key, false);
    case "language":
      return "언어 · " + nameLabel(input.key, true);
    case "branch":
      return "분야 · " + branchLabel(input.key);
    case "kind":
      return "종류 · " + kindLabel(input.key);
    case "pr_stage":
      return "검증된 AI PR 단계";
    case "trace":
      return input.lv ? "AI 코딩 도구 흔적 있음" : "AI 코딩 도구 흔적 없음";
  }
}
function describe(
  code: LvCategoryCode,
  record: LvLineRecord,
  selection: LvCategorySelection,
) {
  const named = record.names.filter((n) => n.category === code);
  const mapped = named.map((n) => nameLabel(n.name, n.kind === "language"));
  mapped.push(
    ...record.branches
      .filter((b) => b.category === code)
      .map((b) => branchLabel(b.branch)),
  );
  mapped.push(
    ...record.kinds
      .filter((k) => k.category === code)
      .map((k) => kindLabel(k.kind)),
  );
  let ruleLabel: string;
  switch (selection.rule) {
    case "ai_tool":
      mapped.push("AI 코딩 도구");
      ruleLabel = selection.inputs.some(
        (i) => i.source === "pr_stage" && i.selected,
      )
        ? "검증된 AI PR 단계가 1 이상이어서 그 단계를 반영합니다."
        : selection.level === 0.5
          ? "검증된 AI PR 단계가 0이고 AI 도구 흔적이 확인되어 LV 0.5를 반영합니다."
          : "검증된 AI PR 단계가 0이고 확인된 AI 도구 흔적이 없어 LV 0을 반영합니다.";
      break;
    case "name":
      ruleLabel = named.some((n) => n.relation === "example")
        ? "공고에 적힌 이름과 예시 기술의 같은 종류를 함께 비교해 가장 높은 LV를 반영합니다."
        : "공고에 적힌 언어·기술 이름별 분석값 중 가장 높은 LV를 반영합니다.";
      break;
    case "branch":
      ruleLabel = "공고에 매핑된 분야별 분석값 중 가장 높은 LV를 반영합니다.";
      break;
    case "kind":
      ruleLabel =
        "공고에 매핑된 기술 종류별 분석값 중 가장 높은 LV를 반영합니다.";
      break;
    case "highest":
      mapped.push(names[code]);
      ruleLabel = "카테고리 전체와 하위 분석값 중 가장 높은 LV를 반영합니다.";
      break;
  }
  const inputs = [];
  const seen = new Set<string>();
  for (const input of selection.inputs) {
    // 같은 종류가 예시 기술 둘에 해당해도 같은 후보는 한 번만 표시한다.
    const key = input.source + ":" + input.key;
    if (seen.has(key)) continue;
    seen.add(key);
    inputs.push({
      label: inputLabel(input, code),
      lv: input.lv,
      selected: input.selected,
    });
  }
  return {
    rule: selection.rule,
    ruleLabel,
    inputs,
    mapped: [...new Set(mapped)],
  };
}

export function postingEvidenceCategories(
  records: LvLineRecord[],
  profile: LvAnyProfile,
  requirements: PublicRequirement[],
): LvPostingEvidenceCategory[] {
  const originals = originalsByKey(requirements);
  const { axes } = postingAxes(records, profile);
  const categories = new Map<LvCategoryCode, LvPostingEvidenceCategory>();
  for (const code of lvScoredCodes) {
    const axis = axes[code];
    if (axis)
      categories.set(code, {
        code,
        name: names[code],
        score: axis.score,
        lines: axis.lines,
        items: [],
      });
  }
  for (const record of distinctLines(records)) {
    const selections = new Map<LvCategoryCode, LvCategorySelection>();
    const row = lineRow(record, profile, (code, selection) =>
      selections.set(code, selection),
    );
    if (!row) continue;
    for (const [code, selection] of selections) {
      const score = row.categoryValues?.[code];
      if (typeof score !== "number" || selection.level === "unknown") continue;
      categories.get(code)!.items.push({
        id: record.lineKey,
        ...(originals.get(record.lineKey) ?? { text: null, requirements: [] }),
        level: selection.level,
        score,
        lineScore: row.score,
        ...describe(code, record, selection),
      });
    }
  }
  return [...categories.values()];
}

const koreaDay = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Asia/Seoul",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});

async function postingRadar(
  jobId: string,
  profile: LvAnyProfile,
  records: LvLineRecord[],
  categories: LvPostingEvidenceCategory[],
): Promise<LvPostingRadar> {
  const basic = Object.fromEntries(
    lvScoredCodes.map((code) => [code, profile.categories[code].lv]),
  ) as LvPostingRadar["basic"];
  const lines = new Map<string, LvPostingRadar["axes"][number]>();
  const labels = new Map<string, Set<string>>();
  for (const category of categories) {
    for (const item of category.items) {
      // 줄 색인에 남아 있어도 현재 공고의 요구사항에서 빠진 줄은 제외한다.
      if (!item.text || !item.requirements.length) continue;
      if (!lines.has(item.id)) {
        lines.set(item.id, {
          id: item.id,
          text: item.text,
          label: "",
          score: item.lineScore,
          requirements: item.requirements,
        });
        labels.set(item.id, new Set());
      }
      const selected = labels.get(item.id)!;
      for (const label of item.mapped) selected.add(label);
    }
  }
  const scored = Array.from(lines.values());
  const axes = [
    ...scored.filter(({ requirements }) => requirements.includes("필수")),
    ...scored.filter(({ requirements }) => !requirements.includes("필수")),
  ].slice(0, 7);
  for (const axis of axes) axis.label = [...labels.get(axis.id)!].join(", ");
  return {
    basic,
    axes,
    fitScore: scored.length
      ? Math.round(
          scored.reduce((sum, line) => sum + line.score, 0) / scored.length,
        )
      : null,
    scoredRequirements: scored.length,
    references: records.length
      ? await postingRadarReferences(
          jobId,
          profile,
          records,
          axes.map(({ id }) => id),
        )
      : { basic: null, posting: null },
  };
}

export async function readPostingEvidence(
  jobId: string,
  namespace: string,
  subject: string,
  includeRadar = false,
): Promise<LvPostingEvidence | null> {
  const posting = await publicPostingDetail(Number(jobId.slice(3)));
  if (!posting) return null;
  const { detail } = posting;
  if (
    detail.status !== "진행" ||
    (detail.deadline !== null && detail.deadline < koreaDay.format(new Date()))
  )
    return null;
  const profile = await readProfile(namespace, subject, "strict");
  if (!profile)
    return { jobId, analyzedAt: null, status: "no_profile", categories: [] };
  const analyzedAt = timestamp(profile.analyzedAt) || null;
  const mapping = await postingLines(jobId, "strict");
  const categories = postingEvidenceCategories(
    mapping.records,
    profile,
    publicRequirements(detail),
  );
  return {
    jobId,
    analyzedAt,
    status:
      mapping.status === "not_mapped_yet"
        ? "not_mapped"
        : categories.length
          ? "ready"
          : "no_scores",
    categories,
    ...(includeRadar && {
      radar: await postingRadar(jobId, profile, mapping.records, categories),
    }),
  };
}
