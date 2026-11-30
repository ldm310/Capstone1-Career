import type { LvCategoryCode } from "./lv-stat";

export interface LvEvidenceSource {
  name: string;
  value: number;
  unit: string;
  href: string;
}

export interface LvEvidenceDetail {
  label: string;
  value: string;
}

export interface LvEvidenceItem {
  id: string;
  label: string;
  value: number | null;
  unit: string;
  level: number | null;
  included: boolean;
  explanation: string;
  thresholds?: number[];
  sources: LvEvidenceSource[];
  sourceNote: string;
  details: LvEvidenceDetail[];
  checks?: {
    label: string;
    points: number;
    repositories: { name: string; href: string }[];
  }[];
}

export interface LvEvidenceCategory {
  code: LvCategoryCode;
  name: string;
  lv: number | null;
  status: "available" | "partial" | "unavailable";
  summary: string;
  items: LvEvidenceItem[];
  languages?: {
    name: string;
    lv: number;
    items: LvEvidenceItem[];
    summary: string;
  }[];
  bestLanguage?: string | null;
}

export interface LvMemberEvidence {
  analyzedAt: string;
  repositoriesAnalyzed: number;
  categories: LvEvidenceCategory[];
}

export interface LvEvidenceResponse {
  evidence: LvMemberEvidence | null;
}
