import "server-only";
import { createHash, randomUUID } from "node:crypto";
import { mkdir, open, readFile, readdir, rename, rm } from "node:fs/promises";
import path from "node:path";
import { purgeDetailJobs } from "./posting-detail-queue";
import { QueueBusy, queueAdmission } from "./lv-queue-lock";
import { programmingLanguageCategoryName } from "@/lib/skill-categories";
import type {
  LvAnyProfile,
  LvCategoryCode,
  LvJob,
  LvJobStage,
  LvJobStatus,
  LvPhase2,
} from "@/types/lv-stat";

// 스테이징 LV 서비스에서 웹 쪽 파일 저장소. 웹과 분석 작업자(lv-stat/service)는 <CAREER_DATA_DIR>/lv-stat
// 아래 파일로 주고받는다(lv-stat/service/CONTRACT.md). 작업자는 웹과 같은 OS 사용자로 돈다.
// 파일 이름은 서버가 만든 값(요청 uuid, profileKey)으로만 짓는다.

export class LvStatError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

// 스테이징 스위치: 서버 설정 CAREER_LV_STAT가 정확히 'on'일 때만 켠다. 스테이징 웹 유닛만 on이고 운영(main)은 off다
// (deploy/web/deploy.sh). 꺼져 있으면 분석 API는 404이고 공고 화면은 분석 결과를 읽지 않는다. 작업자가 없는 운영에서
// 요청이 '대기'로 영영 남지 않게 한다. 빌드할 때나 불러올 때 굳지 않게 요청 때마다 읽는다.
export function lvStatEnabled() {
  return process.env.CAREER_LV_STAT === "on";
}

// store.ts의 db()와 같은 기준. 시험이 바꿀 수 있게 부를 때마다 환경 변수를 읽는다.
export function lvDataDir() {
  return path.join(
    process.env.CAREER_DATA_DIR || path.join(process.cwd(), ".career-data"),
    "lv-stat",
  );
}

// 결과 파일 이름(작업자 profile_key와 같음): sha256(namespace + ":" + subjectId)의 16진수 앞 32자.
export function profileKey(namespace: string, subjectId: string) {
  return createHash("sha256")
    .update(`${namespace}:${subjectId}`)
    .digest("hex")
    .slice(0, 32);
}

const statuses: readonly LvJobStatus[] = [
  "queued",
  "running",
  "done",
  "failed",
];
const stages: readonly LvJobStage[] = [
  "대기",
  "분석 재개 대기",
  "GitHub 호출 한도 대기",
  "기술별 계산",
  "레포 찾기",
  "레포 받기",
  "색인",
  "규칙 적용",
  "계산",
  "끝",
  "실패",
];
// 요청 파일 이름은 uuid v4 + .json뿐이다(작업자 list_jobs와 같음). 임시 파일과 다른 이름은 읽지 않는다.
const uuidV4 =
  /[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}/;
const jobName = new RegExp(`^(${uuidV4.source})\\.json$`);
const requestIdPattern = new RegExp(`^${uuidV4.source}$`);
const isClientRequestId = (value: unknown): value is string =>
  typeof value === "string" && requestIdPattern.test(value);
// 「Claude 임시값」 전체 대기(queued) 요청은 20건까지 받는다.
const maxQueued = 20;

const jobsDir = () => path.join(lvDataDir(), "jobs");
const profilesDir = () => path.join(lvDataDir(), "profiles");
const deletedDir = () => path.join(lvDataDir(), "deleted");
const profileFile = (ns: string, subject: string) =>
  path.join(profilesDir(), `${profileKey(ns, subject)}.json`);

type AnalysisRemoval = {
  analysisId: string;
  through: number;
  jobId: string | null;
  profileId: string | null;
};

async function readRemoval(
  ns: string,
  subject: string,
): Promise<AnalysisRemoval | null> {
  const removal = await readJson(
    path.join(deletedDir(), `${profileKey(ns, subject)}.json`),
    "strict",
  );
  if (removal === null) return null;
  if (
    !isRecord(removal) ||
    typeof removal.analysisId !== "string" ||
    typeof removal.through !== "number" ||
    !isCount(removal.through) ||
    (removal.jobId !== null && !isClientRequestId(removal.jobId)) ||
    (removal.profileId !== null && typeof removal.profileId !== "string")
  )
    throw new Error("Invalid LV analysis deletion record");
  return {
    analysisId: removal.analysisId,
    through: removal.through,
    jobId: removal.jobId,
    profileId: removal.profileId,
  };
}

export async function isRemovedAnalysisProfile(
  ns: string,
  subject: string,
  jobId: string,
) {
  return (await readRemoval(ns, subject))?.profileId === jobId;
}

// The worker only reads job files with UUID names. Write job and deletion
// records atomically in their respective directories.
async function writeRecord(dir: string, name: string, value: unknown) {
  await mkdir(dir, { recursive: true, mode: 0o700 });
  const temp = path.join(dir, `.${randomUUID()}.tmp`);
  const file = await open(temp, "wx", 0o600);
  try {
    try {
      await file.writeFile(JSON.stringify(value));
      await file.sync();
    } finally {
      await file.close();
    }
    await rename(temp, path.join(dir, name));
  } finally {
    await rm(temp, { force: true });
  }
}

// 같은 웹 프로세스에서는 한 번에 한 연결만 큐 입장 잠금을 잡는다.
const shared = globalThis as unknown as { careerLvJobChain?: Promise<unknown> };
function oneAtATime<T>(task: () => Promise<T>): Promise<T> {
  const run = (shared.careerLvJobChain ?? Promise.resolve()).then(task);
  shared.careerLvJobChain = run.catch(() => undefined);
  return run;
}

function updateAnalysisQueue<T>(task: () => Promise<T>) {
  return oneAtATime(() => queueAdmission(lvDataDir(), task)).catch(
    (error: unknown) => {
      if (error instanceof QueueBusy)
        throw new LvStatError(
          "지금 분석 요청이 많아요. 잠시 뒤 다시 시도해 주세요.",
          503,
        );
      throw error;
    },
  );
}

export async function createJob(request: {
  namespace: string;
  subjectId: string;
  login: string;
  input: string;
  clientRequestId?: string;
  replaceQueuedId?: string;
}): Promise<LvJob> {
  const { namespace, subjectId, login, input } = request;
  return updateAnalysisQueue(async () => {
    const jobs = await readJobs();
    const removal = await readRemoval(namespace, subjectId);
    const member = jobs.filter(
      (job) =>
        job.namespace === namespace &&
        job.subjectId === subjectId &&
        Date.parse(job.createdAt) > (removal?.through ?? 0),
    );
    const current = mostRecentJob(member, 0);
    if (request.replaceQueuedId !== undefined) {
      if (
        !current ||
        current.id !== request.replaceQueuedId ||
        current.status !== "queued" ||
        current.startedAt ||
        member.some(
          ({ id, status }) =>
            id !== current.id && (status === "queued" || status === "running"),
        ) ||
        (await readProfile(namespace, subjectId))
      )
        throw new LvStatError(
          "등록 상태가 바뀌었어요. 현재 분석이 끝난 뒤 다시 시도해 주세요.",
          409,
        );
      const job: LvJob = { ...current, login, input };
      delete job.clientRequestId;
      if (isClientRequestId(request.clientRequestId))
        job.clientRequestId = request.clientRequestId;
      await writeRecord(jobsDir(), `${job.id}.json`, job);
      return job;
    }
    // 「Claude 임시값」 사람(namespace+subjectId)마다 진행 중(queued·running) 요청은 1건이다.
    if (
      member.some(({ status }) => status === "queued" || status === "running")
    )
      throw new LvStatError(
        "이미 분석 중이에요. 끝나면 다시 시도해 주세요.",
        409,
      );
    const registeredLogin =
      current?.login ?? (await readProfile(namespace, subjectId))?.login;
    if (
      registeredLogin &&
      registeredLogin.toLowerCase() !== login.toLowerCase()
    )
      throw new LvStatError(
        "다른 계정을 등록하려면 기존 GitHub 링크를 먼저 삭제해 주세요.",
        409,
      );
    const queued = jobs.filter((job) => job.status === "queued");
    const visibleQueued = await Promise.all(
      queued.map(async (job) => {
        try {
          const deleted = await readRemoval(job.namespace, job.subjectId);
          return Date.parse(job.createdAt) > (deleted?.through ?? 0);
        } catch {
          // A corrupt record for another member must not prevent registration.
          return true;
        }
      }),
    );
    if (visibleQueued.filter(Boolean).length >= maxQueued)
      throw new LvStatError(
        "지금 분석 요청이 많아요. 잠시 뒤 다시 시도해 주세요.",
        503,
      );
    const previousTime = current ? Date.parse(current.createdAt) : 0;
    const job: LvJob = {
      id: randomUUID(),
      namespace,
      subjectId,
      login,
      input,
      status: "queued",
      createdAt: new Date(
        Math.max(Date.now(), previousTime + 1, (removal?.through ?? 0) + 1),
      ).toISOString(),
    };
    if (isClientRequestId(request.clientRequestId))
      job.clientRequestId = request.clientRequestId;
    await writeRecord(jobsDir(), `${job.id}.json`, job);
    return job;
  });
}

function mostRecentJob(jobs: LvJob[], through: number): LvJob | null {
  let latest: LvJob | null = null;
  for (const job of jobs)
    if (
      Date.parse(job.createdAt) >
      (latest ? Date.parse(latest.createdAt) : through)
    )
      latest = job;
  return latest;
}

async function memberJobs(namespace: string, subjectId: string) {
  return (await readJobs()).filter(
    (job) => job.namespace === namespace && job.subjectId === subjectId,
  );
}

// A deletion hides the earlier requests for this member, so deleting the
// latest link does not make an older registration current again.
export async function latestJob(namespace: string, subjectId: string) {
  const jobs = await memberJobs(namespace, subjectId);
  const removal = await readRemoval(namespace, subjectId);
  return mostRecentJob(jobs, removal?.through ?? Number.NEGATIVE_INFINITY);
}

export async function deleteAnalysis(
  namespace: string,
  subjectId: string,
  analysisId: string,
) {
  return updateAnalysisQueue(async () => {
    const previous = await readRemoval(namespace, subjectId);
    const jobs = (await memberJobs(namespace, subjectId)).filter(
      (request) =>
        Date.parse(request.createdAt) >
        (previous?.through ?? Number.NEGATIVE_INFINITY),
    );
    const job = mostRecentJob(jobs, Number.NEGATIVE_INFINITY);
    const profile = await readProfile(namespace, subjectId);
    if (
      jobs.some(
        (request) =>
          request.status === "running" ||
          (request.status === "queued" &&
            (request.id !== analysisId || request.startedAt || profile)),
      ) ||
      (profile?.schema === "lv-stat-profile/2" && profile.phase2 === "running")
    )
      throw new LvStatError(
        "분석이 끝난 뒤 GitHub 링크를 삭제할 수 있어요.",
        409,
      );

    const selected = job?.id ?? profile?.jobId;
    let removal = previous;
    if (selected === analysisId) {
      removal = {
        analysisId,
        through: Math.max(
          previous?.through ?? 0,
          job ? Date.parse(job.createdAt) : 0,
        ),
        jobId: job?.id ?? null,
        profileId: profile?.jobId ?? null,
      };
      // Commit the deletion before removing files. A repeated DELETE can
      // finish the cleanup if a filesystem error interrupted it.
      await writeRecord(
        deletedDir(),
        `${profileKey(namespace, subjectId)}.json`,
        removal,
      );
    } else if (selected || removal?.analysisId !== analysisId) {
      throw new LvStatError(
        "등록된 GitHub 분석이 바뀌었어요. 화면을 확인해 주세요.",
        409,
      );
    }
    if (!removal) return;
    await rm(profileFile(namespace, subjectId), { force: true });
    if (removal.jobId)
      await rm(path.join(jobsDir(), `${removal.jobId}.json`), { force: true });
    purgeDetailJobs(lvDataDir(), profileKey(namespace, subjectId));
  });
}

export type LvReadMode = "tolerant" | "strict";

// 그 사람의 마지막 분석 결과(프로필 1판 또는 2판). 파일 이름은 profileKey뿐이고, 파일이 없거나 깨졌거나,
// 안의 사람이 다르거나, CONTRACT 모양이 아니면 기본값은 null이다. strict에서는 부재만 null이다.
export async function readProfile(
  namespace: string,
  subjectId: string,
  mode: LvReadMode = "tolerant",
): Promise<LvAnyProfile | null> {
  const value = await readJson(profileFile(namespace, subjectId), mode);
  if (value === null) return null;
  if (isProfileOf(value, namespace, subjectId)) {
    if (await isRemovedAnalysisProfile(namespace, subjectId, value.jobId))
      return null;
    // Read old worker profiles using the current display label for category L.
    value.categories.L.name = programmingLanguageCategoryName;
    return value;
  }
  if (mode === "strict") throw new Error("Invalid LV profile");
  // 있는 파일을 모양 때문에 버린다. 첫 배포에서 작업자와 약속이 어긋나면 보이게 서버 기록에 한 줄 남긴다(경로·내용은 남기지 않음).
  console.error("LV profile ignored", { error: "ShapeMismatch" });
  return null;
}

async function readJobs(): Promise<LvJob[]> {
  const dir = jobsDir();
  let names: string[];
  try {
    names = await readdir(dir);
  } catch (error) {
    if (isMissing(error)) return [];
    throw error;
  }
  const jobs = await Promise.all(
    names.map(async (name) => {
      const id = jobName.exec(name)?.[1];
      return id ? toJob(await readJson(path.join(dir, name)), id) : null;
    }),
  );
  return jobs.filter((job) => job !== null);
}

// 요청 파일을 CONTRACT 칸만으로 다시 짠다. 웹이 쓴 칸이 틀리면 null이다. 작업자가 더하는 칸은
// 모양이 맞을 때만 옮겨서, 그 칸 하나가 틀려도 요청은 그대로 진행 중으로 센다.
function toJob(value: unknown, id: string): LvJob | null {
  if (!isRecord(value) || value.id !== id) return null;
  const { namespace, subjectId, login, input, status, createdAt } = value;
  if (
    typeof namespace !== "string" ||
    typeof subjectId !== "string" ||
    typeof login !== "string" ||
    typeof input !== "string" ||
    !isOneOf(statuses, status) ||
    !isTime(createdAt)
  )
    return null;
  const job: LvJob = {
    id,
    namespace,
    subjectId,
    login,
    input,
    status,
    createdAt,
  };
  if (isClientRequestId(value.clientRequestId))
    job.clientRequestId = value.clientRequestId;
  if (isOneOf(stages, value.stage)) job.stage = value.stage;
  if (value.progress === null || isProgress(value.progress))
    job.progress = value.progress;
  for (const key of [
    "startedAt",
    "finishedAt",
    "error",
    "profileKey",
  ] as const) {
    const field = value[key];
    if (typeof field === "string") job[key] = field;
  }
  return job;
}

const categoryCodes: readonly LvCategoryCode[] = [
  "L",
  "O",
  "B",
  "E",
  "D",
  "F",
  "A",
];

const phases: readonly LvPhase2[] = ["done", "running", "cut", "skipped"];

// 1판과 2판 모두 1판 칸을 보고, 2판이면 웹이 읽는 칸을 더 본다.
function isProfileOf(
  value: unknown,
  namespace: string,
  subjectId: string,
): value is LvAnyProfile {
  if (
    !isRecord(value) ||
    (value.schema !== "lv-stat-profile/1" &&
      value.schema !== "lv-stat-profile/2") ||
    value.namespace !== namespace ||
    value.subjectId !== subjectId
  )
    return false;
  const { repos, categories } = value;
  return (
    typeof value.method === "string" &&
    isStrings(value.labels) &&
    typeof value.login === "string" &&
    typeof value.jobId === "string" &&
    isTime(value.analyzedAt) &&
    isRecord(repos) &&
    isCount(repos.found) &&
    isCount(repos.analyzed) &&
    isCount(repos.failed) &&
    isStrings(repos.notes) &&
    isRecord(categories) &&
    categoryCodes.every((code) => isCategory(categories[code])) &&
    isProgramming(categories.L) &&
    (value.schema === "lv-stat-profile/1" || hasV2Fields(value, categories))
  );
}

// 2판 칸 중 웹이 읽는 것만 본다(약속 C3·C4). variables와 항목마다의 unknown·repos는 웹이 읽지 않아 보지 않는다.
// aiTool.trace는 true·false 또는 null(작업자가 흔적을 확인하지 못함)이고, 칸이 없으면 버린다.
function hasV2Fields(
  value: Record<string, unknown>,
  categories: Record<string, unknown>,
) {
  const { detectable, aiTool } = value;
  return (
    typeof value.dictVersion === "string" &&
    isOneOf(phases, value.phase2) &&
    isStrings(value.usedTechs) &&
    isRecord(detectable) &&
    Object.values(detectable).every(isStrings) &&
    isRecord(aiTool) &&
    isLevel(aiTool.prStage) &&
    Number.isInteger(aiTool.prStage) &&
    (aiTool.trace === null || typeof aiTool.trace === "boolean") &&
    categoryCodes.every((code) => hasBreakdown(categories[code], code))
  );
}

// 카테고리 하나의 byTech·byKind·byBranch와, L이 아니면 byLanguage(L의 언어 값은 1판 칸 languages에 있다).
function hasBreakdown(value: unknown, code: LvCategoryCode) {
  return (
    isRecord(value) &&
    isSubLevels(value.byTech) &&
    isSubLevels(value.byKind) &&
    isSubLevels(value.byBranch) &&
    (code === "L" || isSubLevels(value.byLanguage))
  );
}

// 이름 → {lv: 0.0~5.0 또는 null(판정 불가), …}
function isSubLevels(value: unknown) {
  return (
    isRecord(value) &&
    Object.values(value).every(
      (item) => isRecord(item) && (item.lv === null || isLevel(item.lv)),
    )
  );
}

// lv는 0.0~5.0 또는 null(판정 불가), unknown은 '모름 n개'의 n.
function isCategory(value: unknown) {
  return (
    isRecord(value) &&
    typeof value.name === "string" &&
    (value.lv === null || isLevel(value.lv)) &&
    isCount(value.unknown)
  );
}

// L은 언어 이름 → 그 언어 LV와 가장 높은 언어(없으면 null)가 더 있다.
function isProgramming(value: unknown) {
  return (
    isRecord(value) &&
    isRecord(value.languages) &&
    Object.values(value.languages).every(isLevel) &&
    (value.best === null || typeof value.best === "string")
  );
}

function isProgress(value: unknown): value is { done: number; total: number } {
  return isRecord(value) && isCount(value.done) && isCount(value.total);
}

export const isLevel = (value: unknown) =>
  typeof value === "number" && value >= 0 && value <= 5;
export const isCount = (value: unknown) =>
  typeof value === "number" && Number.isInteger(value) && value >= 0;
export const isTime = (value: unknown): value is string =>
  typeof value === "string" && !Number.isNaN(Date.parse(value));
export const isStrings = (value: unknown) =>
  Array.isArray(value) && value.every((item) => typeof item === "string");

export function isOneOf<T extends string>(
  list: readonly T[],
  value: unknown,
): value is T {
  return (list as readonly unknown[]).includes(value);
}

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export const isMissing = (error: unknown) =>
  error instanceof Error && (error as NodeJS.ErrnoException).code === "ENOENT";

// 파일 부재는 null이다. strict는 JSON 파손·null 문서를 오류로 구분한다.
export async function readJson(
  file: string,
  mode: LvReadMode = "tolerant",
): Promise<unknown> {
  let text: string;
  try {
    text = await readFile(file, "utf8");
  } catch (error) {
    if (isMissing(error)) return null;
    throw error;
  }
  let value: unknown;
  try {
    value = JSON.parse(text);
  } catch {
    // 구문 오류 메시지에 파일 내용이 포함될 수 있으므로 전달하지 않는다.
    value = null;
  }
  if (value === null && mode === "strict") throw new Error("Invalid LV JSON");
  return value;
}
