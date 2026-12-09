import type {
  LvCategory,
  LvCategoryCode,
  LvPhase2,
  LvProfile,
} from "@/types/lv-stat";
import type {
  LvAxis,
  PostingLevels,
  SavedPostingLevel,
} from "@/types/posting-level";

// 회원이 받는 분석 요약. 2판은 결과가 갱신될 때까지 phase2를 읽는다.
export type PublicProfile = Pick<
  LvProfile,
  "login" | "jobId" | "analyzedAt"
> & {
  repos: Pick<LvProfile["repos"], "found" | "analyzed" | "failed">;
  categories: Record<LvCategoryCode, Pick<LvCategory, "name" | "lv">>;
} & (
    | { schema: "lv-stat-profile/1" }
    | { schema: "lv-stat-profile/2"; phase2: LvPhase2 }
  );

// 저장 점수(RDS)와 분석 점수를 같은 레이더에 표시할 때 읽는 행 필드. RDS에는 usedCodes가 없다.
export type DisplayPostingRow = Pick<
  SavedPostingLevel,
  | "keywordId"
  | "text"
  | "categoryCodes"
  | "usedCodes"
  | "score"
  | "referenceScore"
  | "referenceKind"
  | "evaluationKind"
  | "evaluatedAt"
>;

export type PublicPostingRow = DisplayPostingRow & {
  usedCodes: string[];
  categoryValues: Partial<Record<string, number>>;
};

export type PublicPostingLevels = Pick<
  PostingLevels,
  "jobId" | "taxonomyVersion" | "sources" | "acceptedReference"
> & {
  source: "LV_STAT";
  levels: PublicPostingRow[];
  axes: Partial<Record<LvCategoryCode, Pick<LvAxis, "score" | "lines">>>;
  reference: NonNullable<PostingLevels["reference"]> | null;
  mapping?: Pick<NonNullable<PostingLevels["mapping"]>, "status">;
};
