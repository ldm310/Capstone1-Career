import {
  githubAccountHelp,
  parseGithubAccount,
  submissionIdHeader,
} from "@/lib/lv-stat/github-account";
import { canReadOwnDiagnostics, publicProfile } from "@/lib/server/lv-public";
import { demoAccount } from "@/lib/server/demo-account";
import { invalidateCompetitorProfiles } from "@/lib/server/lv-competitors";
import {
  refuse,
  reply,
  signIn,
  switchedOff,
  unexpected,
} from "@/lib/server/lv-route";
import {
  createJob,
  deleteAnalysis,
  latestJob,
  LvStatError,
  lvStatEnabled,
  readProfile,
} from "@/lib/server/lv-stat";
import { profileNamespace } from "@/lib/server/notices";
import {
  isGuest,
  jsonBody,
  originCheck,
  rateLimit,
  user,
} from "@/lib/server/store";

// 스테이징 LV 서비스: 로그인한 회원이 GitHub 계정 주소를 넣으면 분석 요청 파일을 만들고(작업자가 집는다), GET은
// 그 사람의 마지막 요청과 분석 결과를 준다(lv-stat/service/CONTRACT.md). 요청·결과는 로그인한 본인
// (profileNamespace() + 회원 id) 것만 다루고, 클라이언트가 준 값으로 파일 경로를 만들지 않는다.
// 스테이징 스위치가 꺼진 서버(운영, 작업자 없음)에서는 둘 다 404다.
export const runtime = "nodejs";

// store.ts rateLimit이 한도를 넘었을 때 던지는 글. 그 밖의 오류(DB 등)는 500으로 간다.
const limited = "요청이 많습니다. 15분 후 다시 시도해 주세요.";

export async function GET() {
  if (!lvStatEnabled()) return refuse(404, switchedOff);
  try {
    const current = await user();
    if (!current || isGuest(current.id)) return refuse(401, signIn);
    // 데모 계정은 누구나 같이 쓰는 로그인이라 파일을 읽지 않는다(결과는 분석을 요청한 사람에게만 보인다).
    if (current.email === demoAccount.email)
      return reply(200, { job: null, profile: null });
    const namespace = profileNamespace();
    // 요청을 먼저, 프로필을 나중에 읽는다. 작업자는 프로필을 다 쓴 뒤에 요청을 done으로 바꾸므로(CONTRACT '쓰는 차례')
    // done인 요청을 읽었으면 그 요청의 프로필이 이미 있다. 함께 읽으면 done인 요청과 옛 프로필이 올 수 있다.
    const job = await latestJob(namespace, current.id);
    const profile = await readProfile(namespace, current.id);
    const result =
      profile && !(await canReadOwnDiagnostics(current.id))
        ? publicProfile(profile)
        : profile;
    return reply(200, { job, profile: result });
  } catch (error) {
    return unexpected(
      "LV analysis lookup failed",
      error,
      "분석 결과를 불러오지 못했어요.",
    );
  }
}

export async function POST(req: Request) {
  if (!lvStatEnabled()) return refuse(404, switchedOff);
  try {
    try {
      originCheck(req);
    } catch {
      // Origin이 없거나, 다른 사이트이거나, 주소가 아닌 것(Origin: null)은 모두 같은 403이다.
      return refuse(403, "요청 출처를 확인할 수 없습니다.");
    }
    const current = await user();
    if (!current || isGuest(current.id)) return refuse(401, signIn);
    if (current.email === demoAccount.email)
      return refuse(403, "데모 계정은 GitHub 분석을 할 수 없어요.");
    try {
      // 「Claude 임시값」 회원마다 15분에 6번(store.ts rateLimit의 15분 창), 넘으면 429
      rateLimit(`lv-stat:${current.id}`, 6);
    } catch (error) {
      if (error instanceof Error && error.message === limited)
        return refuse(429, limited);
      throw error;
    }
    const body = await jsonBody(req).catch(() => null);
    const account = parseGithubAccount(body?.url);
    if (!account) return refuse(400, githubAccountHelp);
    const replaceQueuedId = body?.replaceQueuedId;
    if (
      replaceQueuedId !== undefined &&
      (typeof replaceQueuedId !== "string" ||
        !replaceQueuedId.trim() ||
        replaceQueuedId.length > 128)
    )
      return refuse(400, "변경할 GitHub 등록 정보를 확인해 주세요.");
    const job = await createJob({
      namespace: profileNamespace(),
      subjectId: current.id,
      login: account.login,
      input: account.url,
      clientRequestId: req.headers.get(submissionIdHeader) ?? undefined,
      replaceQueuedId,
    });
    return reply(202, { job });
  } catch (error) {
    // createJob이 거절한 것(409 진행 중, 503 전체 대기 상한)은 그 상태와 글 그대로 준다.
    if (error instanceof LvStatError)
      return refuse(error.status, error.message);
    return unexpected(
      "LV analysis request failed",
      error,
      "분석 요청을 처리하지 못했어요.",
    );
  }
}

export async function DELETE(req: Request) {
  if (!lvStatEnabled()) return refuse(404, switchedOff);
  try {
    try {
      originCheck(req);
    } catch {
      return refuse(403, "요청 출처를 확인할 수 없습니다.");
    }
    const current = await user();
    if (!current || isGuest(current.id)) return refuse(401, signIn);
    if (current.email === demoAccount.email)
      return refuse(403, "데모 계정의 분석은 삭제할 수 없어요.");
    const body = await jsonBody(req).catch(() => null);
    const analysisId = body?.analysisId;
    if (
      typeof analysisId !== "string" ||
      !analysisId.trim() ||
      analysisId.length > 128
    )
      return refuse(400, "삭제할 GitHub 등록 정보를 확인해 주세요.");
    await deleteAnalysis(profileNamespace(), current.id, analysisId);
    invalidateCompetitorProfiles();
    return reply(200, { job: null, profile: null });
  } catch (error) {
    if (error instanceof LvStatError)
      return refuse(error.status, error.message);
    return unexpected(
      "LV analysis deletion failed",
      error,
      "GitHub 링크를 삭제하지 못했어요. 다시 시도해 주세요.",
    );
  }
}
