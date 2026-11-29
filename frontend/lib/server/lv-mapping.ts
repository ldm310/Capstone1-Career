import "server-only";
import { createHash } from "node:crypto";
import { backendUrl } from "@/lib/server/backend-jobs";
import { readLineRecord, readPostingIndex } from "@/lib/server/lv-lines";
import { isRecord } from "@/lib/server/lv-stat";
import type {
  LvLineListStatus,
  LvLineRecord,
  LvLineSource,
  LvMappingLines,
} from "@/types/lv-stat";

// 관리자 전용 매핑 줄 목록(lv-stat/service/CONTRACT.md '매핑 점검 (웹)'). 목록은 작업자가 쓴 공고 색인과 줄 기록으로
// 그때 만들고, 줄 글은 그 쪽의 줄마다 그 줄이 있는 공고 상세를 백엔드에서 그때 받아 찾는다(첫 공고에서 못 찾으면 다음
// 공고). 줄 글은 저장·캐시하지 않고 서버 기록에도 남기지 않는다.

export const lineListStatuses = [
  "excluded_none",
  "undecided",
  "failed",
] as const satisfies readonly LvLineListStatus[];

// 「Claude 임시값」 쪽마다 줄 수, 줄마다 공고 링크 수, 한 번에 읽는 줄 기록 수(파일 열기 상한을 넘지 않게)
const pageSize = 20;
const linkLimit = 3;
const readBatch = 64;
// 「Claude 임시값」 줄 글을 받는 시간 상한: 공고 상세 한 번(detailMs, backendJob과 같다)과 한 요청 전체(budgetMs).
// 전체는 스테이징 nginx가 답을 기다리는 기본 60초(proxy_read_timeout)보다 넉넉히 짧아, 백엔드가 멈춰도 쪽 전체를
// 잃지 않는다. 시험은 이 값을 줄였다가 되돌린다.
export const lineTextTimes = { detailMs: 5000, budgetMs: 25000 };

// Unicode White_Space 25자(U+0009–000D, 0020, 0085, 00A0, 1680, 2000–200A, 2028, 2029, 202F, 205F, 3000)의 묶음과
// 앞뒤의 U+0000–U+0020. JS의 \s·trim()은 쓰지 않는다(U+0085를 공백으로 보지 않고 U+FEFF는 공백으로 보며, 끝의
// U+0001–U+0008·U+000E–U+001F를 지우지 않는다). 날 글자 대신 이스케이프로 쓴다.
const whiteSpace =
  /[\t\n\v\f\r \x85\xa0\u{1680}\u{2000}-\u{200a}\u{2028}\u{2029}\u{202f}\u{205f}\u{3000}]+/gu;
const edges = /^[\x00-\x20]+|[\x00-\x20]+$/gu;
// 짝 없는 surrogate 하나. u 깃발이라 짝이 맞는 둘(그림 글자 등)은 한 글자로 읽혀 걸리지 않는다.
const loneSurrogate = /\p{Cs}/gu;

// 줄 키(약속 C2, 작업자 lines.line_key·백엔드 SkillCategoryService.fingerprint와 같다): NFC → 공백 묶음을 한 칸 →
// 앞뒤 U+0000–U+0020을 지운 글의 UTF-8 sha256 16진수. 정리한 글이 비면 null이다. 짝 없는 surrogate는 백엔드
// getBytes(UTF_8)·작업자 backend_api._key처럼 하나마다 '?'로 바꿔 잰다(Node의 UTF-8은 U+FFFD로 바꾼다).
export function lineKey(text: string): string | null {
  const normalized = text
    .normalize("NFC")
    .replace(whiteSpace, " ")
    .replace(edges, "")
    .replace(loneSurrogate, "?");
  return normalized
    ? createHash("sha256").update(normalized, "utf8").digest("hex")
    : null;
}

// 백엔드 공고 번호(색인의 공고 키)
const postingNumber = /^[1-9]\d*$/;

function isListed(record: LvLineRecord, status: LvLineListStatus) {
  if (status === "excluded_none")
    return record.status === "excluded" && record.reason === "none";
  return record.status === status;
}

export async function mappingLines(
  status: LvLineListStatus,
  offset: number,
): Promise<LvMappingLines> {
  // 줄 키 → 그 줄이 있는 공고 번호(색인 차례: 공고 번호 순). 공고마다 같은 키는 한 번 센다.
  const postingsOf = new Map<string, string[]>();
  const index = await readPostingIndex();
  for (const [id, entry] of Object.entries(index?.postings ?? {})) {
    if (!postingNumber.test(id)) continue;
    for (const key of new Set(entry.lineKeys)) {
      const ids = postingsOf.get(key);
      if (ids) ids.push(id);
      else postingsOf.set(key, [id]);
    }
  }
  const keys = [...postingsOf.keys()];
  const listed: { lineKey: string; source: LvLineSource; ids: string[] }[] = [];
  for (let start = 0; start < keys.length; start += readBatch) {
    const records = await Promise.all(
      keys.slice(start, start + readBatch).map(readLineRecord),
    );
    for (const record of records)
      if (record && isListed(record, status))
        listed.push({
          lineKey: record.lineKey,
          source: record.source,
          ids: postingsOf.get(record.lineKey)!,
        });
  }
  // 공고가 많은 줄 먼저, 같으면 줄 키 순
  listed.sort(
    (a, b) =>
      b.ids.length - a.ids.length ||
      (a.lineKey < b.lineKey ? -1 : a.lineKey > b.lineKey ? 1 : 0),
  );
  const page = listed.slice(offset, offset + pageSize);
  const texts = await lineTexts(page);
  return {
    status,
    total: listed.length,
    offset,
    items: page.map((line) => ({
      lineKey: line.lineKey,
      source: line.source,
      postingCount: line.ids.length,
      postings: line.ids.slice(0, linkLimit).map((id) => {
        const jobId = `be:${id}`;
        return {
          jobId,
          href: `/jobs?job=${encodeURIComponent(jobId)}&view=posting`,
        };
      }),
      text: texts.get(line.lineKey) ?? null,
    })),
  };
}

// 쪽의 줄(줄 키와 그 줄이 있는 공고 번호, 색인 차례) → 줄 키마다 찾은 글. 백엔드 주소가 없으면 받지 않는다.
// 쪽의 줄 차례로 돌며, 글을 아직 못 찾은 줄마다 그 줄의 공고 중 아직 받지 않은 첫 공고를 받는다(첫 바퀴는 줄마다 첫 공고).
// 받은 상세마다 쪽의 모든 줄을 찾으므로, 상세를 받지 못했거나 그 상세에 그 줄이 없을 때만 그 줄의 다음 공고를 받는다.
// 한 요청에서 공고마다 한 번만 받는다. 상세 한 번은 min(detailMs, 전체에서 남은 시간)까지 기다린다. 전체(budgetMs)를 다
// 쓰면 더 받지 않고, 글을 못 찾았는데 받지 않은 공고가 남은 줄의 수만 서버 기록에 남긴다.
async function lineTexts(
  lines: { lineKey: string; ids: string[] }[],
): Promise<Map<string, string>> {
  const found = new Map<string, string>();
  const base = backendUrl();
  if (!base) return found;
  const wanted = new Set(lines.map((line) => line.lineKey));
  const fetched = new Set<string>();
  const nextId = (line: { lineKey: string; ids: string[] }) =>
    found.has(line.lineKey)
      ? undefined
      : line.ids.find((id) => !fetched.has(id));
  const { detailMs, budgetMs } = lineTextTimes;
  const budget = AbortSignal.timeout(budgetMs);
  let pending = true;
  while (pending && !budget.aborted) {
    pending = false;
    for (const line of lines) {
      if (budget.aborted) break;
      const id = nextId(line);
      if (id === undefined) continue;
      fetched.add(id);
      pending = true;
      const signal = AbortSignal.any([AbortSignal.timeout(detailMs), budget]);
      const detail = await postingDetail(base, id, signal);
      if (detail === undefined) continue;
      for (const [key, text] of itemTexts(detail))
        if (wanted.has(key) && !found.has(key)) found.set(key, text);
    }
  }
  const skipped = lines.filter((line) => nextId(line) !== undefined).length;
  if (skipped > 0) console.error("LV line text skipped", { count: skipped });
  return found;
}

// 공고 상세 JSON. 받지 못하면 서버 기록(공고 번호와 오류. 회원 id·계정·글은 남기지 않는다)을 남기고 undefined다.
// 오류는 상태 오류면 'Error: 백엔드 응답 <상태>', 그 밖은 오류 이름(TimeoutError 등)이다.
async function postingDetail(
  base: string,
  postingId: string,
  signal: AbortSignal,
) {
  let error: string;
  try {
    const response = await fetch(`${base}/api/postings/${postingId}`, {
      signal,
      cache: "no-store",
    });
    if (response.ok) return (await response.json()) as unknown;
    await response.body?.cancel();
    error = `Error: 백엔드 응답 ${response.status}`;
  } catch (caught) {
    error = caught instanceof Error ? caught.name : "UnknownError";
  }
  console.error("LV posting detail failed", { postingId, error });
  return undefined;
}

// 모든 모집 단위의 필수·우대 항목마다 [줄 키, 글]. 키가 없는 항목(빈 글)과 모양이 틀린 항목은 건너뛴다.
function* itemTexts(detail: unknown): Generator<[string, string]> {
  const analysis = isRecord(detail) ? detail.analysis : null;
  const units = isRecord(analysis) ? analysis.recruitUnits : null;
  if (!Array.isArray(units)) return;
  for (const unit of units) {
    if (!isRecord(unit) || !Array.isArray(unit.items)) continue;
    for (const item of unit.items) {
      if (
        !isRecord(item) ||
        (item.category !== "필수" && item.category !== "우대") ||
        typeof item.text !== "string"
      )
        continue;
      const key = lineKey(item.text);
      if (key) yield [key, item.text];
    }
  }
}
