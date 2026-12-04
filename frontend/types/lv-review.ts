// 스테이징 관리자에게만 반환하는 DTO. 합성 예제는 lv-review-contract.json에 있다.
import type { LvCategoryCode } from "./lv-stat";

export type ReviewScope = "common" | "individual" | "unavailable";
export type ReviewVerdict = "accept" | "fail" | "exempt" | "needs_evidence";
export type ReviewState =
  | "received" | "saved" | "queued" | "applied" | "needsEvidence"
  | "needsReanalysis" | "conflict" | "failed";
export type ReviewItemState = "open" | "pending" | "applied" | "needsEvidence" | "needsReanalysis";
export type ReviewAvailability = "available" | "needsReanalysis";
export type ReviewReason =
  | "s5_pending" | "source_missing" | "authorship_unverified" | "unsupported_meter"
  | "candidate_omitted" | "extract_failed" | "finalize_failed" | "phase2_cut"
  | "context_incomplete" | "evidence_changed" | "legacy_profile" | "unsupported_template"
  | "sensitive_source";
export type ReviewReceiptCode =
  | "common_rule_conflict" | "stale_rule_revision" | "stale_observation" | "stale_catalog" | "account_changed"
  | "job_changed" | "queue_full" | "job_failed" | "evidence_changed" | "decision_inactive"
  | "invalid_command" | "invalid_evidence" | "invalid_selection" | "invalid_semantic"
  | "incompatible_option" | "insufficient_evidence" | "unrelated_evidence" | "duplicate_unit"
  | "unbound_unit" | "inconsistent_verdict" | "write_failed" | "request_conflict";

interface ReviewPage {
  offset: number;
  pageSize: number;
  total: number;
}
interface ReviewMemberJob {
  memberId: string;
  jobId: string;
}
export interface ReviewMember extends ReviewMemberJob {
  label: string;
  analyzedAt: string;
  newAnalysisPending: boolean;
  detailAvailability: ReviewAvailability;
  counts: Record<"open" | "pending" | "needsEvidence" | "needsReanalysis", number | null>;
}
export interface ReviewMemberPage extends ReviewPage {
  members: ReviewMember[];
}

export interface ReviewUnitSpec {
  anchorKind: string;
  min: number;
  max: number;
  enums?: Record<string, string[]>;
  identifiers?: string[];
  targetIdentifier?: string;
  boundEnums?: Record<string, string>;
}
export type ReviewSemanticField = { key: string; required: boolean } & (
  | { type: "enum" | "enumList" | "flags"; allowed: string[] }
  | { type: "routeList" | "unitList"; allowed: ReviewUnitSpec }
);
export interface ReviewOption {
  id: string;
  label: string;
  verdicts: ReviewVerdict[];
  semanticFields: ReviewSemanticField[];
  requiredFactKinds: string[];
  conditionalFactKinds?: Record<string, string[]>;
  sdkOperations?: Record<string, string[]>;
  sdkTargetOperations?: Record<string, Record<string, string[]>>;
  excludedAuthOperations?: string[];
}
export interface ReviewVariable {
  id: string;
  label: string;
  description: string;
  unit: string;
  dedupe: string;
  usage: "score" | "gate" | "component" | "cap" | "derived" | "supplemental" | "posting";
  parameter?: "language";
  parentId?: string;
  options: ReviewOption[];
}
export interface ReviewCatalog {
  catalogRevision: string;
  categories: { code: LvCategoryCode; label: string; variables: ReviewVariable[] }[];
}

export interface ReviewSummary {
  category: LvCategoryCode;
  unknown: number;
}
export interface ReviewItem {
  itemId: string;
  itemRevision: number;
  category: LvCategoryCode;
  reason: ReviewReason;
  state: ReviewItemState;
  title: string;
}
export interface ReviewItemPage extends ReviewMemberJob, ReviewPage {
  catalogRevision: string | null;
  ruleRevision: number;
  detailAvailability: ReviewAvailability;
  summary: ReviewSummary[];
  items: ReviewItem[];
}
export interface ReviewChoice {
  variableId: string;
  optionId: string;
  availability: "available" | "needsEvidence";
  verdicts: ReviewVerdict[];
  semanticFields: ReviewSemanticField[];
  factIds: string[];
}
export interface ReviewItemDetail extends ReviewMemberJob, ReviewItem {
  catalogRevision: string | null;
  ruleRevision: number;
  scope: ReviewScope;
  facts: { id: string; kind: string; label: string; sourceRefIds: string[] }[];
  relations: { from: string; to: string; kind: string }[];
  sources: { id: string; label: string; url: string }[];
  choices: ReviewChoice[];
  history: ReviewHistoryEvent[];
}

export type ReviewSemantic = Record<string,
  string | string[] | Record<string, boolean> | { anchorFactId: string; [key: string]: string }[]
>;
interface ReviewRequest extends ReviewMemberJob {
  requestId: string;
}
export interface ReviewLink extends ReviewRequest {
  action: "link";
  itemId: string;
  expectedItemRevision: number;
  expectedRuleRevision: number;
  catalogRevision: string;
  variableId: string;
  optionId: string;
  verdict: ReviewVerdict;
  selectedFactIds: string[];
  semantic: ReviewSemantic;
}
export type ReviewCommand =
  | ReviewLink
  | (ReviewRequest & { action: "revoke"; decisionId: string; expectedRuleRevision: number })
  | (ReviewRequest & { action: "reanalyse" });
export interface ReviewReceipt extends ReviewRequest {
  state: ReviewState;
  code: ReviewReceiptCode | null;
  decisionId: string | null;
  revision: number | null;
  targetJobId: string | null;
  observedJobId: string | null;
}
export interface ReviewHistoryEvent {
  action: "link" | "revoke" | "apply";
  decisionId: string;
  revision: number;
  at: string;
  jobId: string;
  itemId: string;
  category: LvCategoryCode;
  variableId: string;
  source: "admin" | "auto" | "llm";
  state: ReviewState;
  canRevoke: boolean;
}
export interface ReviewHistoryPage extends ReviewMemberJob, ReviewPage {
  events: ReviewHistoryEvent[];
}
