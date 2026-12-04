import "server-only";
import {
  lvScoredCodes,
  postingAxes,
  postingAxisCodes,
} from "@/lib/lv-stat/lines";
import { applicationCandidates } from "@/lib/server/job-applications";
import { lvDataDir, readProfile } from "@/lib/server/lv-stat";
import { profileNamespace } from "@/lib/server/notices";
import type {
  LvCategoryCode,
  LvLineRecord,
  LvProfileV2,
} from "@/types/lv-stat";
import type { LvReference, LvReferenceKind } from "@/types/posting-level";

// 각 집단은 공고의 모든 축을 평가할 수 있는 회원이 3명 이상일 때만 인원과 평균을 공개한다.
const minApplicants = 3;
// 「Claude 임시값」 공고별 지원자의 점수 목록을 읽은 뒤 이 시간 동안 다시 쓴다.
const cacheMs = 60_000;

// 지원자 한 명: 회원 id, GitHub 계정, 분석 시각(ms), 그 공고 축마다의 점수(값을 아는 축만). 메모리 목록에만 둔다.
interface Applicant {
  id: string;
  accepted: boolean;
  login: string;
  analyzedAt: number;
  axes: Partial<Record<LvCategoryCode, number>>;
}

// 공고 하나의 목록과 그것을 읽은 시각(ms).
interface ApplicantList {
  at: number;
  applicants: Applicant[];
}

// 스테이징 웹은 프로세스 하나라 store.ts의 연결처럼 globalThis에 둔다. 목록은 축이 있는 공고에서만 생긴다. 부르는
// 쪽(my-levels)이 그 공고의 줄 기록(postingLines)을 넘기므로 목록 수는 매핑된 공고 수를 넘지 않는다.
const shared = globalThis as unknown as {
  careerLvApplicantProfiles?: Map<string, ApplicantList>;
};

export function invalidateCompetitorProfiles() {
  // 진행 중인 조회는 자신이 읽던 Map에만 결과를 저장한다.
  shared.careerLvApplicantProfiles = new Map();
}

export async function applicantReferences(
  jobId: string,
  viewer: { subjectId: string; login: string },
  records: LvLineRecord[],
  now = Date.now(),
) {
  const codes = postingAxisCodes(records);
  // 매핑 전이거나 뺀 줄뿐인 공고는 축이 없다. 지원자를 읽지 않고 목록도 두지 않는다.
  if (!codes.length) return { reference: null, acceptedReference: null };
  // 목록은 보는 사람과 관계없이 공고마다 하나라, 나(id)와 내 GitHub 계정(대소문자 무시)은 요청마다 뺀다.
  // 그다음 계정마다 analyzedAt이 가장 늦은 하나를 남긴다(같으면 먼저 읽은 것).
  const mine = viewer.login.toLowerCase();
  const latest = new Map<string, Applicant>();
  for (const applicant of await applicants(jobId, records, now)) {
    const login = applicant.login.toLowerCase();
    if (applicant.id === viewer.subjectId || login === mine) continue;
    const kept = latest.get(login);
    if (!kept || applicant.analyzedAt > kept.analyzedAt)
      latest.set(login, applicant);
  }
  // 두 집단의 평균에서 같은 지원자가 중복 집계되지 않도록 합격 여부로 구분한다.
  const other: number[][] = [];
  const accepted: number[][] = [];
  for (const applicant of latest.values()) {
    const scores = codes.map((code) => applicant.axes[code]);
    if (scores.every((score): score is number => score !== undefined))
      (applicant.accepted ? accepted : other).push(scores);
  }
  return {
    reference: averageReference("APPLIED_MEMBERS", codes, other),
    acceptedReference: averageReference("ACCEPTED_MEMBERS", codes, accepted),
  };
}

function averageReference<Kind extends LvReferenceKind>(
  kind: Kind,
  codes: readonly LvCategoryCode[],
  rows: number[][],
): LvReference<Kind> | null {
  if (rows.length < minApplicants) return null;
  const axes: Partial<Record<LvCategoryCode, number>> = {};
  codes.forEach((code, i) => {
    axes[code] = Math.round(
      rows.reduce((sum, row) => sum + row[i], 0) / rows.length,
    );
  });
  return { kind, count: rows.length, axes };
}

// 그 공고에 지원한 회원의 2판 프로필 점수 목록. 읽은 뒤 cacheMs 동안은 같은 목록을 쓴다.
async function applicants(
  jobId: string,
  records: LvLineRecord[],
  now: number,
): Promise<Applicant[]> {
  const cache = (shared.careerLvApplicantProfiles ??= new Map<
    string,
    ApplicantList
  >());
  const namespace = profileNamespace();
  const key = `${lvDataDir()}\n${namespace}\n${jobId}`;
  const hit = cache.get(key);
  if (hit && now - hit.at < cacheMs) return hit.applicants;
  const candidates = await applicationCandidates(jobId).catch(() => null);
  // 조회 실패는 캐시하지 않는다. 본인 점수를 돌려주고 다음 요청에서 지원자를 다시 읽는다.
  if (candidates === null) return [];
  const list: Applicant[] = [];
  let skipped = 0;
  for (const { subject_id: id, is_accepted } of candidates) {
    // 없거나 모양이 틀린 프로필은 readProfile이 null을 준다. 읽다 던지면(권한 등) 그 사람만 빼고 센다.
    const profile = await readProfile(namespace, id).catch(() => undefined);
    if (profile === undefined) {
      skipped += 1;
      continue;
    }
    // 2판만 센다. 1판에는 기술·갈래·종류 값이 없어 이름·갈래·종류 줄을 같은 규칙으로 잴 수 없다.
    if (profile?.schema === "lv-stat-profile/2")
      list.push(applicantOf(id, is_accepted === true, profile, records));
  }
  // 경로·id는 남기지 않고 수만 한 줄 남긴다.
  if (skipped > 0)
    console.error("LV competitor profiles skipped", { count: skipped });
  cache.set(key, { at: now, applicants: list });
  return list;
}

// 회원 한 명의 그 공고 축 점수(postingAxes의 축마다 score만).
function applicantOf(
  id: string,
  accepted: boolean,
  profile: LvProfileV2,
  records: LvLineRecord[],
): Applicant {
  const found = postingAxes(records, profile).axes;
  const axes: Partial<Record<LvCategoryCode, number>> = {};
  for (const code of lvScoredCodes) {
    const axis = found[code];
    if (axis) axes[code] = axis.score;
  }
  return {
    id,
    accepted,
    login: profile.login,
    analyzedAt: Date.parse(profile.analyzedAt),
    axes,
  };
}
