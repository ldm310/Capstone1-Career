import "server-only";
import { lstatSync } from "node:fs";
import path from "node:path";
import { DatabaseSync } from "node:sqlite";
import { rateLimit } from "@/lib/server/store";
import type {
  PostingDetailItem,
  PostingDetailStatus,
} from "@/types/posting-detail";

export const detailRateMessage = "요청이 많습니다. 15분 후 다시 시도해 주세요.";
export class DetailAdmissionError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

interface QueueContext {
  subjectKey: string;
  jobId: string;
  focusHash: string;
  evidenceHash: string;
  cacheKey: string;
  packetJson: string;
}
type VerifyResult = (json: string) => PostingDetailItem[] | null;
export type QueueState =
  | { status: "complete"; items: PostingDetailItem[]; updatedAt: number }
  | {
      status: Extract<
        PostingDetailStatus,
        "absent" | "queued" | "running" | "failed" | "blocked" | "unavailable"
      >;
      error?: string;
      retryable?: true;
    };
const unavailable: QueueState = { status: "unavailable" };
const offline: QueueState = { status: "unavailable", error: "worker_offline" };
const recoverableBlocks = new Set([
  "budget_exhausted",
  "disabled",
  "no_key",
  "no_sdk",
]);

// The worker creates the schema and heartbeat before accepting work. The web
// never creates a queue on a host without a worker, including on read-only GET.
function openQueue(root: string, readOnly: boolean) {
  const dir = path.join(root, "detail"),
    file = path.join(dir, "queue.sqlite");
  for (const item of [path.dirname(root), root, dir]) {
    const stat = lstatSync(item, { throwIfNoEntry: false });
    if (!stat) return null;
    if (
      !stat.isDirectory() ||
      (item === dir &&
        ((stat.mode & 0o777) !== 0o700 || stat.uid !== process.getuid?.()))
    )
      throw new Error("Invalid detail directory");
  }
  for (const suffix of ["", "-wal", "-shm", "-journal"]) {
    const stat = lstatSync(file + suffix, { throwIfNoEntry: false });
    if (!stat) {
      if (!suffix) return null;
      continue;
    }
    if (
      !stat.isFile() ||
      stat.nlink !== 1 ||
      stat.uid !== process.getuid?.() ||
      (stat.mode & 0o777) !== 0o600
    )
      throw new Error("Invalid detail file");
  }
  const sql = new DatabaseSync(file, { readOnly, timeout: 150 });
  try {
    sql.exec("PRAGMA trusted_schema=OFF");
    return sql;
  } catch (error) {
    sql.close();
    throw error;
  }
}

export function purgeDetailJobs(root: string, subjectKey: string) {
  const sql = openQueue(root, false);
  if (!sql) return;
  try {
    sql.prepare("DELETE FROM detail_jobs WHERE subject_key=?").run(subjectKey);
  } finally {
    sql.close();
  }
}

function queueState(
  sql: DatabaseSync,
  c: QueueContext,
  version: string,
  post: boolean,
  retry: boolean,
  verify: VerifyResult,
): QueueState {
  const row = sql
    .prepare("SELECT * FROM detail_jobs WHERE cache_key=?")
    .get(c.cacheKey);
  if (
    row &&
    (row.subject_key !== c.subjectKey ||
      row.job_id !== c.jobId ||
      row.focus_hash !== c.focusHash ||
      row.evidence_hash !== c.evidenceHash ||
      row.policy_version !== version ||
      row.packet_json !== c.packetJson)
  )
    return { status: "failed", error: "invalid_result" };
  if (row?.status === "complete") {
    const items =
      typeof row.result_json === "string" ? verify(row.result_json) : null;
    // JSON.parse keeps the last occurrence of a duplicate key. The worker
    // rejects duplicates. Verify the stored JSON has the same interpretation.
    if (
      items &&
      typeof row.updated_at === "number" &&
      Number.isSafeInteger(row.updated_at) &&
      Number.isFinite(new Date(row.updated_at).getTime()) &&
      !sql
        .prepare(
          "SELECT 1 FROM json_tree(?) GROUP BY fullkey HAVING COUNT(*)>1 LIMIT 1",
        )
        .get(row.result_json)
    ) {
      return { status: "complete", items, updatedAt: row.updated_at };
    }
    if (!(post && retry)) return { status: "failed", error: "invalid_result" };
  }
  if (
    row &&
    row.status !== "queued" &&
    row.status !== "running" &&
    row.status !== "failed" &&
    row.status !== "complete" &&
    row.status !== "blocked"
  )
    return unavailable;
  const error =
    typeof row?.error_code === "string" ? row.error_code : undefined;
  if (row?.status === "failed") {
    if (error === "input_too_large") return { status: "blocked", error };
    if (!(post && retry)) return { status: "failed", error };
  }
  if (row?.status === "blocked" && !(error && recoverableBlocks.has(error)))
    return { status: "blocked", error };
  const heartbeat = sql
    .prepare("SELECT enabled,reason,updated_at FROM detail_runtime WHERE id=1")
    .get();
  const now = Date.now();
  if (
    !heartbeat ||
    typeof heartbeat.updated_at !== "number" ||
    !Number.isSafeInteger(heartbeat.updated_at) ||
    heartbeat.updated_at > now ||
    now - heartbeat.updated_at > 180_000
  )
    return offline;
  if (heartbeat.enabled !== 1)
    return {
      status: "unavailable",
      error:
        typeof heartbeat.reason === "string" ? heartbeat.reason : "disabled",
    };
  if (row?.status === "blocked" && !(post && retry))
    return { status: "blocked", error, retryable: true };
  if (row?.status === "queued" || row?.status === "running")
    return { status: row.status };
  if (!post) return { status: "absent" };
  const active = sql
    .prepare(
      "SELECT COUNT(*) AS total,COUNT(CASE WHEN subject_key=? THEN 1 END) AS own FROM detail_jobs WHERE status IN ('queued','running')",
    )
    .get(c.subjectKey)!;
  if (Number(active.own) >= 1)
    throw new DetailAdmissionError(
      409,
      "다른 공고를 평가하고 있어요. 평가가 끝나면 다시 시도해 주세요.",
    );
  if (Number(active.total) >= 20)
    throw new DetailAdmissionError(
      503,
      "평가 대기가 많아요. 잠시 뒤 다시 시도해 주세요.",
    );
  try {
    rateLimit("posting-detail:" + c.subjectKey, 6);
  } catch (error) {
    if (error instanceof Error && error.message === detailRateMessage)
      throw new DetailAdmissionError(429, detailRateMessage);
    throw error;
  }
  if (row)
    sql
      .prepare(
        "UPDATE detail_jobs SET status='queued',result_json=NULL,error_code=NULL,run_token=NULL,updated_at=? WHERE cache_key=? AND status IN ('failed','complete','blocked')",
      )
      .run(now, c.cacheKey);
  else
    sql
      .prepare(
        "INSERT INTO detail_jobs(cache_key,subject_key,job_id,policy_version,focus_hash,evidence_hash,packet_json,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,'queued',?,?)",
      )
      .run(
        c.cacheKey,
        c.subjectKey,
        c.jobId,
        version,
        c.focusHash,
        c.evidenceHash,
        c.packetJson,
        now,
        now,
      );
  return { status: "queued" };
}

export function detailQueue(
  root: string,
  c: QueueContext,
  version: string,
  post: boolean,
  retry: boolean,
  verify: VerifyResult,
) {
  const sql = openQueue(root, !post);
  if (!sql) return offline;
  try {
    if (post) sql.exec("BEGIN IMMEDIATE");
    const value = queueState(sql, c, version, post, retry, verify);
    if (post) sql.exec("COMMIT");
    return value;
  } finally {
    sql.close();
  } // close rolls back an interrupted admission.
}
