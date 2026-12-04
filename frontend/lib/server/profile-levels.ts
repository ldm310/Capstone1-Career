import "server-only";
import { lineRow, postingAxes } from "@/lib/lv-stat/lines";
import { applicantReferences } from "@/lib/server/lv-competitors";
import { postingLines } from "@/lib/server/lv-lines";
import { readProfile } from "@/lib/server/lv-stat";
import { profileNamespace } from "@/lib/server/notices";
import type { PostingLevels, SavedPostingLevel } from "@/types/posting-level";

// 스테이징 LV 서비스 2판(약속 C5): 로그인한 사람의 분석 결과(프로필 1판·2판, lv-stat/service/CONTRACT.md)와 그 공고의
// 줄 기록(lines/, 약속 C2)으로 줄마다 점수와 공고 축 값을 그 자리에서 계산해 저장된 LV(RDS)와 같은 모양에 2판 칸을 더해
// 준다. 공고 문장(백엔드)은 읽지 않고 DB에는 쓰지 않는다. 결과 파일이 없으면 줄 기록을 읽지 않고 null이다.
// 분류 버전(version)은 계산에 쓰지 않고 taxonomyVersion으로 돌려주기만 한다(없으면 빈 글). RDS 길에서만 쓴다.
// The caller supplies only the authenticated session subject, never a query userId.
export async function profilePostingLevels(
  subject: string,
  jobId: string,
  version: string | null,
): Promise<PostingLevels | null> {
  const profile = await readProfile(profileNamespace(), subject);
  if (!profile) return null;
  const { status, lines, records } = await postingLines(jobId);
  // 값을 낸 카테고리가 없는 줄(모두 모름, 뺀 줄)은 행이 없다.
  const levels = records
    .map((record) => lineRow(record, profile))
    .filter((row): row is SavedPostingLevel => row !== null);
  const { axes, unknownAxes } = postingAxes(records, profile);
  const { reference, acceptedReference } = await applicantReferences(
    jobId,
    { subjectId: subject, login: profile.login },
    records,
  );
  const v2 = profile.schema === "lv-stat-profile/2";
  return {
    jobId,
    taxonomyVersion: version ?? "",
    source: "LV_STAT",
    levels,
    sources: [
      {
        id: `lv-stat:${profile.login}`,
        kind: "GITHUB",
        title: profile.login,
        simulated: false,
      },
    ],
    labels: profile.labels,
    identityVerified: false,
    methodVersion: profile.method,
    axes,
    unknownAxes,
    reference,
    ...(acceptedReference && { acceptedReference }),
    mapping: { status, lines },
    profileVersion: v2 ? 2 : 1,
    phase2: v2 ? profile.phase2 : null,
  };
}
