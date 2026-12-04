import {
  applications,
  hasApplication,
  recordApplication,
  validApplicationJobId,
} from "@/lib/server/job-applications";
import { invalidateCompetitorProfiles } from "@/lib/server/lv-competitors";
import {
  isGuest,
  jsonBody,
  originCheck,
  rateLimit,
  user,
} from "@/lib/server/store";

export const runtime = "nodejs";

const response = (body: object, status = 200) =>
  Response.json(body, { status, headers: { "Cache-Control": "no-store" } });
const loginRequired = () => response({ error: "로그인이 필요해요." }, 401);
const badJob = () => response({ error: "공고를 다시 확인해 주세요." }, 400);

export async function GET(request: Request) {
  try {
    const account = await user();
    if (!account || isGuest(account.id)) return loginRequired();
    const jobId = new URL(request.url).searchParams.get("jobId");
    if (jobId === null)
      return response({ jobs: await applications(account.id) });
    if (!validApplicationJobId(jobId)) return badJob();
    return response({ applied: await hasApplication(account.id, jobId) });
  } catch {
    return response({ error: "지원 기록을 불러오지 못했어요." }, 503);
  }
}

export async function POST(request: Request) {
  try {
    originCheck(request);
  } catch {
    return response({ error: "요청 출처를 확인할 수 없어요." }, 403);
  }
  try {
    const account = await user();
    if (!account || isGuest(account.id)) return loginRequired();
    const input = await jsonBody(request).catch(() => null);
    if (typeof input?.jobId !== "string" || !validApplicationJobId(input.jobId))
      return badJob();
    try {
      rateLimit("job-application:" + account.id, 100);
    } catch {
      return response({ error: "잠시 후 다시 시도해 주세요." }, 429);
    }
    const result = await recordApplication(account.id, input.jobId);
    if (result === "applied") {
      invalidateCompetitorProfiles();
      return response({ applied: true });
    }
    if (result === "closed")
      return response({ closed: true, error: "마감된 공고예요." }, 409);
    return response({ error: "현재 지원할 수 없는 공고예요." }, 404);
  } catch {
    return response(
      { error: "지원 기록을 저장하지 못했어요. 다시 시도해 주세요." },
      503,
    );
  }
}
