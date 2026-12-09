import {
  expectedMemberHeader,
  checkedMemberHeader,
  memberChangedMessage,
} from "@/lib/lv-member-condition";
import { demoAccount } from "@/lib/server/demo-account";
import { refuse, reply, signIn, switchedOff } from "@/lib/server/lv-route";
import { isRecord, lvStatEnabled } from "@/lib/server/lv-stat";
import { profileNamespace } from "@/lib/server/notices";
import { postingDetail } from "@/lib/server/posting-detail";
import { DetailAdmissionError } from "@/lib/server/posting-detail-queue";
import { backendPostingNumber } from "@/lib/server/posting-focus";
import { isGuest, jsonBody, originCheck, user } from "@/lib/server/store";

export const runtime = "nodejs";
async function handle(request: Request, post: boolean) {
  if (!lvStatEnabled()) return refuse(404, switchedOff);
  try {
    const url = new URL(request.url);
    if (post) {
      try {
        originCheck(request);
        const scheme =
          request.headers.get("x-forwarded-proto") ?? url.protocol.slice(0, -1);
        if (
          !["https", "http"].includes(scheme) ||
          request.headers.get("origin") !==
            scheme + "://" + request.headers.get("host")
        )
          throw new Error();
      } catch {
        return refuse(403, "요청 출처를 확인할 수 없습니다.");
      }
    }
    const member = await user();
    if (!member || isGuest(member.id)) return refuse(401, signIn);
    if (member.email === demoAccount.email)
      return refuse(403, "데모 계정은 공고별 세부 평가를 사용할 수 없어요.");
    const expectedMember = request.headers.get(expectedMemberHeader);
    if (
      expectedMember !== null &&
      expectedMember !== encodeURIComponent(member.id)
    )
      return refuse(412, memberChangedMessage);
    let id: number | null = null,
      retry = false;
    if (post) {
      const body: unknown = await jsonBody(request).catch(() => null);
      if (
        !url.search &&
        isRecord(body) &&
        Object.keys(body).every((k) => k === "jobId" || k === "retry") &&
        (body.retry === undefined || typeof body.retry === "boolean")
      ) {
        id = backendPostingNumber(body.jobId);
        retry = body.retry === true;
      }
    } else if (url.searchParams.size === 1) {
      id = backendPostingNumber(url.searchParams.get("jobId"));
    }
    if (id === null)
      return refuse(400, "올바른 공고 번호와 요청 형식이 필요해요.");
    const evaluation = await postingDetail(
      id,
      profileNamespace(),
      member.id,
      post,
      retry,
      post ? request.headers.get("if-match") : null,
    );
    const response = reply(post && evaluation.status === "queued" ? 202 : 200, {
      evaluation,
    });
    if (expectedMember !== null) response.headers.set(checkedMemberHeader, "1");
    return response;
  } catch (error) {
    if (error instanceof DetailAdmissionError)
      return refuse(error.status, error.message);
    return refuse(503, "세부 역량 평가를 사용할 수 없어요.");
  }
}
export const GET = (request: Request) => handle(request, false);
export const POST = (request: Request) => handle(request, true);
