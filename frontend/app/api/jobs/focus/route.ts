import { profilePool } from "@/lib/server/posting-levels";
import { openPostingSql } from "@/lib/server/posting-metadata-sql";
import type { PostingFocus } from "@/types/public-job";

export const runtime = "nodejs";

export async function GET(request: Request) {
  const jobId = new URL(request.url).searchParams.get("jobId") ?? "";
  const id = Number(jobId.slice(3));
  if (!/^be:[1-9]\d*$/.test(jobId) || !Number.isSafeInteger(id)) {
    return Response.json({ error: "잘못된 공고 ID입니다." }, { status: 400 });
  }
  const unavailable = () =>
    Response.json(
      { error: "공고별 세부 역량을 불러오지 못했어요." },
      { status: 503 },
    );
  try {
    const db = profilePool();
    if (!db) return unavailable();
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
    return Response.json(
      { items: rows },
      { headers: { "Cache-Control": "no-store" } },
    );
  } catch {
    return unavailable();
  }
}
