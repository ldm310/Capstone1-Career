import type { LvCategoryCode } from "./lv-stat";

export type LvPostingEvidenceRule =
  "ai_tool" | "name" | "branch" | "kind" | "highest";

export interface LvPostingEvidenceInput {
  label: string;
  lv: number;
  selected: boolean;
}

export interface LvPostingEvidenceItem {
  id: string;
  text: string | null;
  requirements: ("필수" | "우대")[];
  mapped: string[];
  level: number;
  score: number;
  lineScore: number;
  rule: LvPostingEvidenceRule;
  ruleLabel: string;
  inputs: LvPostingEvidenceInput[];
}

export interface LvPostingEvidenceCategory {
  code: LvCategoryCode;
  name: string;
  score: number;
  lines: number;
  items: LvPostingEvidenceItem[];
}

export interface LvPostingRadarReference<Key extends string = string> {
  count: number;
  scores: Partial<Record<Key, number>>;
}

export interface LvPostingRadar {
  basic: Record<LvCategoryCode, number | null>;
  axes: {
    id: string;
    label: string;
    text: string;
    score: number;
    requirements: LvPostingEvidenceItem["requirements"];
  }[];
  fitScore: number | null;
  scoredRequirements: number;
  references: {
    basic: LvPostingRadarReference<LvCategoryCode> | null;
    posting: LvPostingRadarReference | null;
  };
}

export interface LvPostingEvidence {
  jobId: string;
  analyzedAt: string | null;
  status: "ready" | "no_profile" | "not_mapped" | "no_scores";
  categories: LvPostingEvidenceCategory[];
  radar?: LvPostingRadar;
}

export interface LvPostingEvidenceResponse {
  evidence: LvPostingEvidence;
}
