import "server-only";
import {
  distinctLines,
  lineRow,
  lvScoredCodes,
  postingAxes,
  postingAxisCodes,
} from "@/lib/lv-stat/lines";
import { demoAccount } from "@/lib/server/demo-account";
import { lvDataDir, readProfile } from "@/lib/server/lv-stat";
import { profileNamespace } from "@/lib/server/notices";
import { db } from "@/lib/server/store";
import type {
  LvCategoryCode,
  LvLineRecord,
  LvProfileV2,
} from "@/types/lv-stat";
import type { LvReference } from "@/types/posting-level";
import type {
  LvPostingRadar,
  LvPostingRadarReference,
} from "@/types/lv-posting-evidence";

// 경쟁자 평균(약속 C5의 경쟁자 규칙, 설계 3장·5.4). 그 공고를 ★한(웹 SQLite saved_jobs) 다른 회원의 프로필 2판으로
// 공고 축마다 점수(postingAxes)를 내 평균한다. 게스트·데모 계정·나·나와 같은 GitHub 계정은 빼고, 계정마다 가장 늦은
// 분석 하나만 센다. 답에는 인원과 축마다의 정수 평균만 두고, 다른 회원의 id·계정·사람마다의 값은 두지 않는다.

// 「사용자 결정」 공고의 모든 축에 값이 있는 경쟁자가 이 수보다 적으면 평균도 인원 수도 보이지 않는다(null).
const minCompetitors = 3;
// 「Claude 임시값」 공고마다 ★한 회원의 점수 목록을 읽은 뒤 이 시간 동안 다시 쓴다.
const cacheMs = 60_000;

// ★한 회원 한 명: 회원 id, GitHub 계정, 분석 시각(ms), 그 공고 축마다의 점수(값을 아는 축만). 메모리 목록에만 둔다.
interface Saver {
  id: string;
  login: string;
  analyzedAt: number;
  axes: Partial<Record<LvCategoryCode, number>>;
  basic: LvPostingRadar["basic"];
  lines: Map<string, number>;
}

// 공고 하나의 목록과 그것을 읽은 시각(ms).
interface SaverList {
  at: number;
  savers: Saver[];
}

// 스테이징 웹은 프로세스 하나라 store.ts의 연결처럼 globalThis에 둔다. 목록은 축이 있는 공고에서만 생긴다. 부르는
// 쪽(my-levels)이 그 공고의 줄 기록(postingLines)을 넘기므로 목록 수는 매핑된 공고 수를 넘지 않는다.
const shared = globalThis as unknown as {
  careerLvCompetitors?: Map<string, SaverList>;
};

// 그 공고를 ★한 회원을 회원 id 차례로 고른다. 게스트를 빼고, 데모 계정은 이메일(users 줄)과 id 둘 다로 뺀다.
const saversSql = `SELECT s.user_id AS id FROM saved_jobs s
 WHERE s.job_id=? AND s.user_id <> 'demo-user'
 AND NOT EXISTS (SELECT 1 FROM guests g WHERE g.user_id=s.user_id)
 AND NOT EXISTS (SELECT 1 FROM users u WHERE u.id=s.user_id AND u.email=?)
 ORDER BY s.user_id`;

export async function competitorReference(
  jobId: string,
  viewer: { subjectId: string; login: string },
  records: LvLineRecord[],
  now = Date.now(),
): Promise<LvReference | null> {
  const codes = postingAxisCodes(records);
  // 매핑 전이거나 뺀 줄뿐인 공고는 축이 없다. ★한 회원을 읽지 않고 목록도 두지 않는다.
  if (!codes.length) return null;
  const latest = await eligibleSavers(jobId, viewer, records, now);
  const result = average(codes, latest, (saver, code) => saver.axes[code]);
  return (
    result && {
      kind: "SAVED_MEMBERS",
      count: result.count,
      axes: result.scores,
    }
  );
}

async function eligibleSavers(
  jobId: string,
  viewer: { subjectId: string; login: string },
  records: LvLineRecord[],
  now: number,
) {
  const mine = viewer.login.toLowerCase();
  const latest = new Map<string, Saver>();
  for (const saver of await savers(jobId, records, now)) {
    const login = saver.login.toLowerCase();
    if (saver.id === viewer.subjectId || login === mine) continue;
    const kept = latest.get(login);
    if (!kept || saver.analyzedAt > kept.analyzedAt) latest.set(login, saver);
  }
  return [...latest.values()];
}

function average<Key extends string>(
  keys: readonly Key[],
  savers: Saver[],
  score: (saver: Saver, key: Key) => number | null | undefined,
): LvPostingRadarReference<Key> | null {
  if (!keys.length) return null;
  const rows: number[][] = [];
  for (const saver of savers) {
    const scores = keys.map((key) => score(saver, key));
    if (scores.every((value): value is number => typeof value === "number"))
      rows.push(scores);
  }
  if (rows.length < minCompetitors) return null;
  const scores: Partial<Record<Key, number>> = {};
  keys.forEach((key, i) => {
    scores[key] = Math.round(
      rows.reduce((sum, row) => sum + row[i], 0) / rows.length,
    );
  });
  return { count: rows.length, scores };
}

export async function postingRadarReferences(
  jobId: string,
  viewer: { subjectId: string; login: string },
  records: LvLineRecord[],
  lineIds: string[],
): Promise<LvPostingRadar["references"]> {
  const latest = await eligibleSavers(jobId, viewer, records, Date.now());
  return {
    basic: average(lvScoredCodes, latest, (saver, code) => {
      const lv = saver.basic[code];
      return lv === null ? null : lv * 20;
    }),
    posting: average(lineIds, latest, (saver, id) => saver.lines.get(id)),
  };
}

// 그 공고를 ★한 회원의 2판 프로필 점수 목록. 읽은 뒤 cacheMs 동안은 같은 목록을 쓴다.
async function savers(
  jobId: string,
  records: LvLineRecord[],
  now: number,
): Promise<Saver[]> {
  const cache = (shared.careerLvCompetitors ??= new Map<string, SaverList>());
  const namespace = profileNamespace();
  const key = `${lvDataDir()}\n${namespace}\n${jobId}`;
  const hit = cache.get(key);
  if (hit && now - hit.at < cacheMs) return hit.savers;
  const ids = db().prepare(saversSql).all(jobId, demoAccount.email) as {
    id: string;
  }[];
  const list: Saver[] = [];
  let skipped = 0;
  for (const { id } of ids) {
    // 없거나 모양이 틀린 프로필은 readProfile이 null을 준다. 읽다 던지면(권한 등) 그 사람만 빼고 센다.
    const profile = await readProfile(namespace, id).catch(() => undefined);
    if (profile === undefined) {
      skipped += 1;
      continue;
    }
    // 2판만 센다. 1판에는 기술·갈래·종류 값이 없어 이름·갈래·종류 줄을 같은 규칙으로 잴 수 없다.
    if (profile?.schema === "lv-stat-profile/2")
      list.push(saverOf(id, profile, records));
  }
  // 경로·id는 남기지 않고 수만 한 줄 남긴다.
  if (skipped > 0)
    console.error("LV competitor profiles skipped", { count: skipped });
  cache.set(key, { at: now, savers: list });
  return list;
}

// 회원 한 명의 그 공고 축 점수(postingAxes의 축마다 score만).
function saverOf(
  id: string,
  profile: LvProfileV2,
  records: LvLineRecord[],
): Saver {
  const found = postingAxes(records, profile).axes;
  const axes: Partial<Record<LvCategoryCode, number>> = {};
  for (const code of lvScoredCodes) {
    const axis = found[code];
    if (axis) axes[code] = axis.score;
  }
  const basic = Object.fromEntries(
    lvScoredCodes.map((code) => [code, profile.categories[code].lv]),
  ) as LvPostingRadar["basic"];
  const lines = new Map<string, number>();
  for (const record of distinctLines(records)) {
    const row = lineRow(record, profile);
    if (row) lines.set(row.keywordId, row.score);
  }
  return {
    id,
    login: profile.login,
    analyzedAt: Date.parse(profile.analyzedAt),
    axes,
    basic,
    lines,
  };
}
