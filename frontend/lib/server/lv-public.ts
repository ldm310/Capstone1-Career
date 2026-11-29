import "server-only";
import { lvScoredCodes } from "@/lib/lv-stat/lines";
import { memberRole } from "@/lib/server/notices";
import type {
  PublicPostingLevels,
  PublicPostingRow,
  PublicProfile,
} from "@/types/lv-public";
import type { LvAnyProfile, LvCategory } from "@/types/lv-stat";
import type { PostingLevels, SavedPostingLevel } from "@/types/posting-level";

// 역할 저장소에 문제가 있어도 본인의 공개 요약은 볼 수 있다. 관리자 진단은 역할이 확인된 경우에만 준다.
export async function canReadOwnDiagnostics(subjectId: string) {
  try {
    return (await memberRole(subjectId)) === "ADMIN";
  } catch (error) {
    console.error("LV role lookup failed", {
      error: error instanceof Error ? error.name : "UnknownError",
    });
    return false;
  }
}

export function publicProfile(profile: LvAnyProfile): PublicProfile {
  const {
    login,
    jobId,
    analyzedAt,
    repos: { found, analyzed, failed },
  } = profile;
  const { L, O, B, E, D, F, A } = profile.categories;
  const summary = ({ name, lv }: LvCategory) => ({ name, lv });
  return {
    ...(profile.schema === "lv-stat-profile/2"
      ? { schema: profile.schema, phase2: profile.phase2 }
      : { schema: profile.schema }),
    login,
    jobId,
    analyzedAt,
    repos: { found, analyzed, failed },
    categories: {
      L: summary(L),
      O: summary(O),
      B: summary(B),
      E: summary(E),
      D: summary(D),
      F: summary(F),
      A: summary(A),
    },
  };
}

function publicRow(row: SavedPostingLevel): PublicPostingRow {
  const {
    keywordId,
    text,
    score,
    referenceScore,
    referenceKind,
    evaluationKind,
    evaluatedAt,
  } = row;
  const categoryValues: PublicPostingRow["categoryValues"] = {};
  const usedCodes: string[] = [];
  for (const code of row.usedCodes ?? []) {
    const value = row.categoryValues?.[code];
    if (typeof value === "number") {
      usedCodes.push(code);
      categoryValues[code] = value;
    }
  }
  return {
    keywordId,
    text,
    categoryCodes: usedCodes,
    usedCodes,
    score,
    referenceScore,
    referenceKind,
    evaluationKind,
    evaluatedAt,
    categoryValues,
  };
}

export function publicPostingLevels(
  levels: PostingLevels,
): PublicPostingLevels {
  const { jobId, taxonomyVersion, mapping, reference } = levels;
  const axes: PublicPostingLevels["axes"] = {};
  const referenceAxes: NonNullable<PublicPostingLevels["reference"]>["axes"] =
    {};
  for (const code of lvScoredCodes) {
    const axis = levels.axes?.[code];
    if (axis) axes[code] = { score: axis.score, lines: axis.lines };
    const average = reference?.axes[code];
    if (typeof average === "number") referenceAxes[code] = average;
  }
  return {
    jobId,
    taxonomyVersion,
    source: "LV_STAT",
    levels: levels.levels.map(publicRow),
    sources: levels.sources.map(({ id, kind, title, simulated }) => ({
      id,
      kind,
      title,
      simulated,
    })),
    axes,
    reference: reference
      ? { kind: reference.kind, count: reference.count, axes: referenceAxes }
      : null,
    ...(mapping && { mapping: { status: mapping.status } }),
  };
}
