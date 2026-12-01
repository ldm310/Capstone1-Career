import { visibleSkillCategories } from "@/lib/skill-categories";
import type { LvMemberEvidence } from "@/types/lv-evidence";
import type { LvCategoryCode } from "@/types/lv-stat";

const demoLevels: Record<LvCategoryCode, number> = {
  L: 3.4,
  B: 4.2,
  D: 3.8,
  E: 2.1,
  O: 3.1,
  F: 2.6,
  A: 1.8,
};

export const demoBasicLvEvidence: LvMemberEvidence = {
  analyzedAt: "2026-12-01T03:00:00.000Z",
  repositoriesAnalyzed: 20,
  categories: visibleSkillCategories.map(({ code, name }) => {
    const category = code as LvCategoryCode;
    return {
      code: category,
      name,
      lv: demoLevels[category],
      status: "available",
      summary: "화면 확인용 예시 점수입니다.",
      items: [],
    };
  }),
};
