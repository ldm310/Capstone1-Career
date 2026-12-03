import "server-only";
import { createHash } from "node:crypto";
import { constants } from "node:fs";
import { lstat, open } from "node:fs/promises";
import path from "node:path";
import supportedLanguages from "@/lib/lv-stat/evidence-languages.json";
import { checks } from "@/lib/lv-stat/evidence-rules";
import {
  branchLabel,
  kindLabel,
  postingEvidenceTechs,
  postingUsageCategories,
} from "@/lib/lv-stat/posting-evidence-labels";
import {
  memberEvidence,
  snapshotVariables,
  verifiedTechniqueParts,
} from "@/lib/server/lv-evidence";
import {
  isMissing,
  isRecord,
  isRemovedAnalysisProfile,
  lvDataDir,
  profileKey,
  readProfile,
} from "@/lib/server/lv-stat";
import { db, workspace } from "@/lib/server/store";
import type { LvEvidenceItem } from "@/types/lv-evidence";
import type { LvCategoryCode, LvProfileV2, LvSubLevel } from "@/types/lv-stat";
import type {
  PostingDetailEvidence,
  PostingDetailItem,
} from "@/types/posting-detail";
import type { PostingFocus } from "@/types/public-job";

export const policyVersion = "posting-detail/1";
const digest = (bytes: Buffer | string) =>
  createHash("sha256").update(bytes).digest("hex");
const uuid = (s: unknown): s is string =>
  typeof s === "string" &&
  s.length === 36 &&
  /^[\da-f]{8}-[\da-f]{4}-4[\da-f]{3}-[89ab][\da-f]{3}-[\da-f]{12}$/.test(s);
const supported = new Set(supportedLanguages);
const compare = (a: string, b: string) => (a < b ? -1 : a > b ? 1 : 0);
const validLevel = (v: unknown): v is number =>
  typeof v === "number" && v >= 0 && v <= 5 && Number.isInteger(10 * v);
const validCount = (v: unknown): v is number =>
  typeof v === "number" && Number.isSafeInteger(v) && v >= 0;
type Fact = Omit<PostingDetailEvidence, "id">;
type DocumentRef = { documentId: string; runId: string };
export class InputTooLarge extends Error {}
export function orderedFocus(rows: PostingFocus[]): PostingDetailItem[] {
  if (rows.length > 3 || new Set(rows.map((r) => r.seq)).size !== rows.length)
    throw new Error("Invalid focus");
  return rows
    .map(({ seq, focus, criterion }) => {
      if (
        !Number.isInteger(seq) ||
        seq < 1 ||
        seq > 3 ||
        typeof focus !== "string" ||
        !focus.trim() ||
        typeof criterion !== "string" ||
        !criterion.trim()
      )
        throw new Error("Invalid focus");
      return { seq, focus, criterion };
    })
    .sort((a, b) => a.seq - b.seq);
}
export function detailContext(
  subjectKey: string,
  jobId: string,
  focus: PostingFocus[],
  packetJson: string,
) {
  const focusHash = digest(
    JSON.stringify(
      orderedFocus(focus).map((f) => [f.seq, f.focus, f.criterion]),
    ),
  );
  const evidenceHash = digest(packetJson);
  const cacheKey = digest(
    [policyVersion, subjectKey, jobId, focusHash, evidenceHash].join("\n"),
  );
  return { subjectKey, jobId, focusHash, evidenceHash, cacheKey, packetJson };
}

async function regularPath(file: string, dir = false) {
  try {
    const s = await lstat(file);
    if (dir ? !s.isDirectory() : !s.isFile())
      throw new Error("Invalid profile storage");
  } catch (error) {
    if (!isMissing(error)) throw error;
  }
}

async function rawProfile(file: string) {
  try {
    const handle = await open(
      file,
      constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK,
    );
    try {
      if (!(await handle.stat()).isFile())
        throw new Error("Invalid profile storage");
      return await handle.readFile();
    } finally {
      await handle.close();
    }
  } catch (error) {
    if (isMissing(error)) return null;
    throw error;
  }
}

// s2/cat_backend_a.login_mine/was_mine and cat_backend_b.mine_pts.
const memberCheckIds = new Set([
  "SEC2",
  "SEC3",
  "SEC4",
  "SEC5",
  "SEC7",
  "WAS1",
  "WAS2",
  "WAS3",
  "WAS4",
  "WAS5",
  "API1",
  "API2",
  "API3",
  "API4",
  "API5",
  "API6",
  "API7",
  "API8",
  "API9",
  "LOG2",
  "LOG3",
  "LOG4",
  "LOG5",
  "LOG6",
]);

function isMemberCheck(component: string, label: string) {
  if (!Object.hasOwn(checks, component)) return false;
  // memberEvidence publishes canonical labels. Recover the validated ID only
  // when the component's fixed definitions give this label exactly one ID.
  const matches = Object.entries(
    checks[component as keyof typeof checks],
  ).filter(([, definition]) => definition.label === label);
  return matches.length === 1 && memberCheckIds.has(matches[0][0]);
}

function codeFacts(p: LvProfileV2) {
  const member = memberEvidence(p),
    facts: Fact[] = [];
  const variables = snapshotVariables(p, member.analyzedAt);
  const measuredTechs = new Set<string>();
  const incompleteRepos =
    p.repos.failed > 0 || p.repos.analyzed < p.repos.found;
  let partial =
    p.phase2 !== "done" || incompleteRepos || p.aiTool.trace === null;
  function addObserved(fact: Fact, incomplete: boolean) {
    if (incomplete) {
      partial = true;
      if (fact.value === 0) return false;
      // 같은 고정 표시명을 모델 입력과 사용자의 인용 근거에 함께 쓴다.
      fact.label += " (일부 확인)";
    }
    facts.push(fact);
    return true;
  }
  function hasUnknown(code: LvCategoryCode, id: string) {
    if (code === "B" && id === "deploy.lv") return p.categories.O.unknown > 0;
    const cells =
      p.categories[code === "B" && id === "database.depth" ? "D" : code]
        .variables;
    const cell = isRecord(cells) ? cells[id] : null;
    return isRecord(cell) && cell.unknown === true;
  }
  function addMetric(
    code: LvCategoryCode,
    item: LvEvidenceItem,
    language?: string,
  ) {
    if (item.value === null) {
      partial = true;
      return;
    }
    if (!item.included && item.id !== "backend.gate") return;
    const detail = variables[item.id];
    const incomplete =
      hasUnknown(code, item.id) ||
      (item.id === "ai.techniques" && incompleteRepos);
    if (item.id === "ai.techniques") {
      const parts = verifiedTechniqueParts(item, detail);
      if (parts) {
        for (const part of parts)
          addObserved(
            {
              kind: "code_metric",
              category: code,
              label: part.label + " 수",
              value: part.count,
              unit: item.unit,
              level: part.stage,
              sources: [], // 총 기법의 저장소 목록은 LLM/ML별 출처를 구분하지 않는다.
            },
            incomplete,
          );
        return;
      }
    }
    addObserved(
      {
        kind: "code_metric",
        category: code,
        label: language ? `${language} ${item.label}` : item.label,
        value: item.value,
        unit: item.unit,
        level: item.level,
        sources: item.sources.map(({ name, href }) => ({ name, href })),
      },
      incomplete,
    );
    if (!item.checks?.length) return;
    // memberEvidence binds these checks to this job and measurement. A project
    // can earn check points even when the member's component score is zero.
    const score =
      isRecord(detail) && isRecord(detail.score) ? detail.score : null;
    if (score?.ownPointsZero !== false) {
      if (score?.ownPointsZero !== true) partial = true;
      return;
    }
    for (const check of item.checks) {
      if (!isMemberCheck(item.id, check.label)) continue;
      facts.push({
        kind: "code_check",
        category: code,
        label: check.label,
        value: check.points,
        unit: "점",
        level: null,
        sources: check.repositories,
      });
    }
  }
  for (const cat of member.categories) {
    const code = cat.code,
      box = p.categories[code];
    if (cat.status !== "available" || box.unknown > 0) partial = true;
    if (code === "L") {
      for (const language of cat.languages ?? []) {
        const incomplete =
          !language.items.length ||
          language.items.some(
            (item) => item.value === null || hasUnknown(code, item.id),
          );
        const measured = addObserved(
          {
            kind: "technology",
            category: code,
            label: language.name,
            value: language.lv,
            unit: "LV",
            level: language.lv,
            sources: [],
          },
          incomplete,
        );
        if (measured) measuredTechs.add(language.name);
        for (const item of language.items) addMetric(code, item, language.name);
      }
    } else {
      for (const item of cat.items) addMetric(code, item);
    }
    function addLevels(
      entries: Record<string, LvSubLevel>,
      labelOf: (key: string) => string | null,
      dimension: "technology" | "language" | "group" = "group",
    ) {
      for (const [key, entry] of Object.entries(entries)) {
        const label = labelOf(key);
        if (!label) continue;
        if (
          !validLevel(entry.lv) ||
          !validCount(entry.unknown) ||
          !validCount(entry.repos)
        ) {
          partial = true;
          continue;
        }
        // Phase 2 explicitly records a measured deployment zero for technology
        // used elsewhere. Empty kind/branch slots carry no such observation.
        const deploymentZero =
          dimension === "technology" && code === "O" && entry.lv === 0;
        if (entry.repos === 0 && !deploymentZero) {
          if (entry.unknown > 0) partial = true;
          continue;
        }
        const measured = addObserved(
          {
            kind: "technology",
            category: code,
            label,
            value: entry.lv,
            unit: "LV",
            level: entry.lv,
            sources: [],
          },
          entry.unknown > 0,
        );
        if (measured && dimension !== "group" && entry.repos > 0)
          measuredTechs.add(key);
      }
    }
    addLevels(
      box.byTech,
      (key) => (postingEvidenceTechs.has(key) ? key : null),
      "technology",
    );
    addLevels(box.byKind, (key) =>
      kindLabel(key) === "기타 종류" ? null : kindLabel(key),
    );
    addLevels(box.byBranch, (key) =>
      branchLabel(key) === "기타 분야" ? null : branchLabel(key),
    );
    if (code !== "L")
      addLevels(
        p.categories[code].byLanguage,
        (key) => (supported.has(key) ? key : null),
        "language",
      );
  }
  if (p.aiTool.prStage > 0)
    addObserved(
      {
        kind: "code_metric",
        category: "A",
        label: "AI 코딩 도구 검증 PR 단계",
        value: p.aiTool.prStage,
        unit: "단계",
        level: null,
        sources: [],
      },
      incompleteRepos,
    );
  if (p.aiTool.trace === true)
    addObserved(
      {
        kind: "code_metric",
        category: "A",
        label: "AI 코딩 도구 흔적 확인",
        value: 1,
        unit: "건",
        level: null,
        sources: [],
      },
      incompleteRepos,
    );
  if (p.phase2 === "done" || p.phase2 === "cut") {
    for (const name of new Set(p.usedTechs)) {
      if (measuredTechs.has(name)) continue;
      const codes = supported.has(name)
        ? ["L" as const]
        : postingUsageCategories.get(name);
      if (!codes?.length) continue;
      // 여러 분야의 기술은 실제 사용 단위가 있는 분야에서 한 번만 전달한다.
      const category = codes.find((code) => {
        const entry = p.categories[code].byTech[name];
        if (!entry) return codes.length === 1;
        return (
          validCount(entry.unknown) &&
          validCount(entry.repos) &&
          entry.repos > 0
        );
      });
      if (category)
        addObserved(
          {
            kind: "technology",
            category,
            label: name + " 사용 관측",
            value: 1,
            unit: "건",
            level: null,
            sources: [],
          },
          p.phase2 === "cut" || incompleteRepos,
        );
    }
  }
  return { facts, partial, analyzedAt: member.analyzedAt };
}

// Existing PDF extractor's canonical, scoreable skills and their techs.json categories.
const documentSkills: Record<string, LvCategoryCode[]> = {
  "REST API": ["B"],
  Java: ["L"],
  "Spring Boot": ["B"],
  "Node.js": ["B"],
  PostgreSQL: ["D"],
  Python: ["L"],
  Docker: ["O"],
  LangGraph: ["A"],
  LangChain: ["A"],
  RAG: ["A"],
  MCP: ["A"],
  SQL: ["L", "D"],
  PyTorch: ["A"],
  Airflow: ["E"],
  Spark: ["E"],
  AWS: ["O"],
  Kubernetes: ["O"],
};
function documentFacts(subject: string) {
  const state = workspace(subject),
    documents: DocumentRef[] = [],
    bySkill = new Map<string, Fact>();
  const owned = new Set(
    db()
      .prepare(
        "SELECT id FROM documents WHERE user_id=? AND mime='application/pdf'",
      )
      .all(subject)
      .map((r) => r.id),
  );
  const visible = new Set(
    state.documents
      .filter((d) => uuid(d?.id) && owned.has(d.id))
      .map((d) => d.id),
  );
  const processed = new Set<string>();
  for (const run of state.runs) {
    if (
      !uuid(run?.id) ||
      !(run.simulated === false || run.simulated === undefined) ||
      typeof run.sourceId !== "string" ||
      !run.sourceId.startsWith("document:") ||
      !Array.isArray(run.findings)
    )
      continue;
    const documentId = run.sourceId.slice(9);
    if (!visible.has(documentId) || processed.has(documentId)) continue;
    processed.add(documentId);
    const seenSkills = new Set<string>();
    for (const finding of run.findings) {
      if (
        !isRecord(finding) ||
        typeof finding.skill !== "string" ||
        !Object.hasOwn(documentSkills, finding.skill)
      )
        continue;
      const label =
        finding.skill === "Airflow" ? "Apache Airflow" : finding.skill;
      if (!postingEvidenceTechs.has(label) || seenSkills.has(label)) continue;
      seenSkills.add(label);
      for (const category of documentSkills[finding.skill]) {
        const key = category + " " + label;
        const fact: Fact = bySkill.get(key) ?? {
          kind: "document_claim",
          category,
          label,
          value: 1,
          unit: "건",
          level: null,
          sources: [],
        };
        fact.sources.push({
          name: "본인 PDF",
          href: "/documents/" + documentId,
        });
        bySkill.set(key, fact);
      }
    }
    if (seenSkills.size) documents.push({ documentId, runId: run.id });
  }
  documents.sort((a, b) => compare(a.documentId, b.documentId));
  return { documents, facts: [...bySkill.values()] };
}
export async function readDetailInput(namespace: string, subject: string) {
  const root = lvDataDir(),
    subjectKey = profileKey(namespace, subject),
    filename = subjectKey + ".json";
  for (const dir of [
    path.dirname(root),
    root,
    path.join(root, "profiles"),
    path.join(root, "deleted"),
  ])
    await regularPath(dir, true);
  await regularPath(path.join(root, "deleted", filename));
  const file = path.join(root, "profiles", filename);
  const before = await rawProfile(file);
  if (!before) return null;
  const p = await readProfile(namespace, subject, "strict");
  if (
    !p ||
    p.schema !== "lv-stat-profile/2" ||
    !uuid(p.jobId) ||
    p.repos.analyzed === 0
  )
    return null;
  const after = await rawProfile(file);
  if (!after || !before.equals(after)) throw new Error("Analysis changed");
  const { facts, partial, analyzedAt } = codeFacts(p);
  if (!analyzedAt || !facts.length) return null;
  const careerFile = path.join(path.dirname(root), "career.sqlite");
  for (const suffix of ["", "-shm", "-wal", "-journal"])
    await regularPath(careerFile + suffix);
  const docs = documentFacts(subject);
  const documentSnapshot = JSON.stringify(docs);
  const { documents, facts: claims } = docs;
  facts.push(...claims);
  facts.sort(
    (a, b) =>
      compare(a.category, b.category) ||
      compare(a.kind, b.kind) ||
      compare(a.label, b.label),
  );
  const evidence = facts.map((fact, i) => ({
    id: "e" + String(i + 1).padStart(4, "0"),
    ...fact,
  }));
  const profileSha = digest(before);
  const packetJson = JSON.stringify({
    schema: "posting-detail-input/1",
    profileId: p.jobId,
    profileSha,
    analyzedAt,
    availability: partial ? "partial" : "available",
    documents,
    evidence: evidence.map(
      ({ id, kind, category, label, value, unit, level }) => ({
        id,
        kind,
        category,
        label,
        value,
        unit,
        level,
      }),
    ),
  });
  if (Buffer.byteLength(packetJson) > 128 * 1024) throw new InputTooLarge();
  const profileId = p.jobId;
  async function stillCurrent() {
    if (await isRemovedAnalysisProfile(namespace, subject, profileId))
      return false;
    const now = await rawProfile(file);
    return (
      !!now &&
      digest(now) === profileSha &&
      JSON.stringify(documentFacts(subject)) === documentSnapshot
    );
  }
  return { subjectKey, packetJson, evidence, analyzedAt, stillCurrent };
}
