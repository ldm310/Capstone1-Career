import type { LvCategoryCode } from "./lv-stat";
import type { PostingFocus } from "./public-job";

export type PostingDetailStatus =
  | "absent"
  | "queued"
  | "running"
  | "complete"
  | "failed"
  | "blocked"
  | "unavailable"
  | "no_analysis"
  | "no_criteria";
export type PostingDetailKind =
  "code_metric" | "code_check" | "technology" | "document_claim";
export interface PostingDetailEvidence {
  id: string;
  kind: PostingDetailKind;
  category: LvCategoryCode;
  label: string;
  value: number;
  unit: string;
  level: number | null;
  sources: { name: string; href: string }[];
}
export interface PostingDetailItem extends Pick<
  PostingFocus,
  "seq" | "focus" | "criterion"
> {
  score?: number;
  coverage?: "full" | "partial" | "none";
  gaps?: string[];
  evidence?: PostingDetailEvidence[];
}
export interface PostingDetailEvaluation {
  jobId: string;
  contextKey?: string;
  status: PostingDetailStatus;
  retryable?: boolean;
  analyzedAt?: string;
  evaluatedAt?: string;
  message?: string;
  items: PostingDetailItem[];
}
export interface PostingDetailResponse {
  evaluation: PostingDetailEvaluation;
}
