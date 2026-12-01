import "server-only";
import { collectedJobs } from "./job-feed";
import { profileNamespace } from "./notices";
import { profilePool } from "./posting-levels";
import { closedPostingSql, openPostingSql } from "./posting-metadata-sql";
import type { AppliedJob } from "@/types/job-application";

export function validApplicationJobId(id: string) {
  return (
    id.length <= 300 &&
    !!id.trim() &&
    !id.startsWith("dummy:") &&
    (!id.startsWith("be:") ||
      (/^be:[1-9]\d*$/.test(id) && Number.isSafeInteger(Number(id.slice(3)))))
  );
}

function applicationDatabase() {
  const db = profilePool();
  if (!db || process.env.CAREER_ACCOUNT_STORE !== "rds")
    throw new Error("APPLICATION_DATABASE_UNAVAILABLE");
  return db;
}

export async function hasApplication(subject: string, jobId: string) {
  const found = await applicationDatabase().query(
    `SELECT 1 FROM public.career_job_application WHERE namespace=$1 AND subject_id=$2 AND job_id=$3`,
    [profileNamespace(), subject, jobId],
  );
  return Boolean(found.rowCount);
}

export async function applications(subject: string) {
  const { rows } = await applicationDatabase().query<AppliedJob>(
    `SELECT a.job_id AS id, a.title, a.company, a.applied_at AS "appliedAt",
       CASE WHEN p.id IS NOT NULL THEN COALESCE(${closedPostingSql("p")},FALSE)
         ELSE COALESCE(a.closes_at<=now(),FALSE) END AS closed,
       CASE WHEN left(a.job_id,3)='be:' THEN p.id IS NOT NULL AND COALESCE(${openPostingSql("p")},FALSE)
         ELSE a.closes_at IS NULL OR a.closes_at>now() END AS available
     FROM public.career_job_application a
     LEFT JOIN public.posting p ON p.id=CASE WHEN a.job_id ~ '^be:[1-9][0-9]{0,15}$' THEN substring(a.job_id from 4)::bigint END
     WHERE a.namespace=$1 AND a.subject_id=$2 ORDER BY a.applied_at DESC,a.job_id`,
    [profileNamespace(), subject],
  );
  return rows;
}

export async function recordApplication(subject: string, jobId: string) {
  const db = applicationDatabase();
  const key = [profileNamespace(), subject, jobId];
  if (jobId.startsWith("be:")) {
    const postingId = Number(jobId.slice(3));
    const saved = await db.query(
      `INSERT INTO public.career_job_application(namespace,subject_id,job_id,title,company,closes_at)
       SELECT $1,$2,$3,p.title,c.name,(p.deadline + time '23:59:59') AT TIME ZONE 'Asia/Seoul'
       FROM public.posting p JOIN public.company c ON c.id=p.company_id
       WHERE p.id=$4 AND ${openPostingSql("p")}
       ON CONFLICT(namespace,subject_id,job_id) DO NOTHING RETURNING 1`,
      [...key, postingId],
    );
    if (saved.rowCount || (await hasApplication(subject, jobId)))
      return "applied";
    const { rows } = await db.query<{ closed: boolean }>(
      `SELECT COALESCE(${closedPostingSql("p")},FALSE) AS closed FROM public.posting p WHERE p.id=$1`,
      [postingId],
    );
    return rows[0]?.closed ? "closed" : "unavailable";
  }

  if (await hasApplication(subject, jobId)) return "applied";
  const job = (await collectedJobs()).jobs.find(
    (entry) => entry.id === jobId && !entry.dummy,
  );
  if (!job) return "unavailable";
  const deadline = job.closesAt ? Date.parse(job.closesAt) : NaN;
  if (deadline <= Date.now()) return "closed";
  await db.query(
    `INSERT INTO public.career_job_application(namespace,subject_id,job_id,title,company,closes_at)
     VALUES ($1,$2,$3,$4,$5,$6) ON CONFLICT(namespace,subject_id,job_id) DO NOTHING`,
    [
      ...key,
      job.title,
      job.company,
      Number.isFinite(deadline) ? new Date(deadline) : null,
    ],
  );
  return "applied";
}
