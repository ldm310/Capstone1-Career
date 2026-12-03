import "server-only";
import { profilePool } from "@/lib/server/posting-levels";
import { openPostingSql } from "@/lib/server/posting-metadata-sql";
import type { PostingFocus } from "@/types/public-job";

export function backendPostingNumber(jobId: unknown) {
  if (typeof jobId !== "string") return null;
  const id = Number(jobId.slice(3));
  return Number.isSafeInteger(id) && id > 0 && jobId === `be:${id}` ? id : null;
}

export async function readPostingFocus(id: number): Promise<PostingFocus[]> {
  const db = profilePool();
  if (!db) throw new Error("Focus unavailable");
  const { rows } = await db.query<PostingFocus>(
    `SELECT f.seq, f.focus, f.criterion, f.reason,
            f.company_quote AS "companyQuote", f.posting_quote AS "postingQuote"
     FROM public.posting p
     JOIN public.extraction_run e ON e.posting_id=p.id AND e.is_current
     JOIN public.posting_focus f ON f.posting_id=p.id AND f.run_id=e.id
     WHERE p.id=$1 AND ${openPostingSql("p")}
     ORDER BY f.seq LIMIT 3`,
    [id],
  );
  return rows;
}
