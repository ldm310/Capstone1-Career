import {
  backendPostingNumber,
  readPostingFocus,
} from "@/lib/server/posting-focus";
export const runtime = "nodejs";

export async function GET(request: Request) {
  const jobId = new URL(request.url).searchParams.get("jobId") ?? "";
  const id = backendPostingNumber(jobId);
  if (id === null) {
    return Response.json({ error: "잘못된 공고 ID입니다." }, { status: 400 });
  }
  const unavailable = () =>
    Response.json(
      { error: "공고별 세부 역량을 불러오지 못했어요." },
      { status: 503 },
    );
  try {
    const rows = await readPostingFocus(id);
    return Response.json(
      { items: rows },
      { headers: { "Cache-Control": "no-store" } },
    );
  } catch {
    return unavailable();
  }
}
