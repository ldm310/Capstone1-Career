import type {
  LvAnyProfile,
  LvCategoryCode,
  LvLineName,
  LvLineRecord,
  LvProfileV2,
  LvSubLevel,
} from "@/types/lv-stat";
import type { LvAxis, SavedPostingLevel } from "@/types/posting-level";

// 공고 줄 점수와 축 값(lv-stat/service/CONTRACT.md '공고 줄 점수', 약속 C4와 웹 보충 W1~W6).
// 서버와 화면이 같이 쓰는 순수 함수다. 줄 기록(약속 C2)과 프로필(1판·2판)만 보고, 줄 글은 없다.

// 이 서비스가 재는 카테고리이고, 이 차례가 축 차례다. 팀 코드 Q·S·H와 모르는 코드는 점수에 넣지 않는다.
export const lvScoredCodes: readonly LvCategoryCode[] = [
  "L",
  "O",
  "B",
  "E",
  "D",
  "F",
  "A",
];

// 줄 하나의 카테고리 값: 0~5 또는 모름.
export type LvLineValue = number | "unknown";

const isScored = (code: string): code is LvCategoryCode =>
  (lvScoredCodes as readonly string[]).includes(code);

// mapped 줄의 카테고리 중 재는 것(중복 없음, 기록 차례). mapped가 아닌 줄은 빈 목록이다.
export function lineCodes(record: LvLineRecord): LvCategoryCode[] {
  if (record.status !== "mapped") return [];
  const codes: LvCategoryCode[] = [];
  for (const code of record.categories)
    if (isScored(code) && !codes.includes(code)) codes.push(code);
  return codes;
}

// 줄에서 재는 카테고리마다 그 값(0~5 또는 모름). mapped가 아닌 줄은 빈 객체다.
export function lineValues(
  record: LvLineRecord,
  profile: LvAnyProfile,
): Partial<Record<LvCategoryCode, LvLineValue>> {
  const values: Partial<Record<LvCategoryCode, LvLineValue>> = {};
  for (const [code, value] of scored(record, profile)) values[code] = value;
  return values;
}

// 공고 LV 행 하나(약속 C5). 값을 낸 카테고리가 없는 줄은 행이 없다(null).
export function lineRow(
  record: LvLineRecord,
  profile: LvAnyProfile,
): SavedPostingLevel | null {
  const categoryCodes: LvCategoryCode[] = [];
  const usedCodes: LvCategoryCode[] = [];
  const unknownCodes: LvCategoryCode[] = [];
  const categoryValues: Partial<Record<string, number | null>> = {};
  let tenths = 0;
  for (const [code, value] of scored(record, profile)) {
    categoryCodes.push(code);
    if (value === "unknown") {
      unknownCodes.push(code);
      categoryValues[code] = null;
      continue;
    }
    // W5: 0.1 단위 정수로 더해 정확한 x.5가 부동소수 오차로 내림되지 않고 올림된다(1판 scoreKeyword와 같은 방식).
    const t = Math.round(value * 10);
    usedCodes.push(code);
    categoryValues[code] = t * 2;
    tenths += t;
  }
  if (!usedCodes.length) return null;
  return {
    keywordId: record.lineKey,
    text: "",
    categoryCodes,
    usedCodes,
    score: Math.round((tenths * 2) / usedCodes.length),
    referenceScore: null,
    referenceKind: null,
    evaluationKind: "CONFIRMED",
    evaluatedAt: profile.analyzedAt,
    categoryValues,
    unknownCodes,
  };
}

// 공고의 축(lvScoredCodes 차례): 그 공고 mapped 줄에서 재는 카테고리를 모두 합친 것.
// 어느 프로필로 재도 postingAxes의 axes와 unknownAxes의 키를 합친 것과 같다.
export function postingAxisCodes(records: LvLineRecord[]): LvCategoryCode[] {
  const codes = new Set(distinct(records).flatMap(lineCodes));
  return lvScoredCodes.filter((code) => codes.has(code));
}

// 축마다 그 값을 아는 줄의 평균 × 20(W5와 같은 정수 계산), 아는 줄 수, 모름인 줄 수.
// 줄이 모두 모름인 카테고리는 axes가 아니라 unknownAxes(모름인 줄 수)에 둔다. 같은 줄 키는 한 번만 센다(W5).
export function postingAxes(
  records: LvLineRecord[],
  profile: LvAnyProfile,
): {
  axes: Partial<Record<LvCategoryCode, LvAxis>>;
  unknownAxes: Partial<Record<LvCategoryCode, number>>;
} {
  const sums = new Map<
    LvCategoryCode,
    { tenths: number; lines: number; unknownLines: number }
  >();
  for (const record of distinct(records))
    for (const [code, value] of scored(record, profile)) {
      const sum = sums.get(code) ?? { tenths: 0, lines: 0, unknownLines: 0 };
      if (value === "unknown") sum.unknownLines += 1;
      else {
        sum.tenths += Math.round(value * 10);
        sum.lines += 1;
      }
      sums.set(code, sum);
    }
  const axes: Partial<Record<LvCategoryCode, LvAxis>> = {};
  const unknownAxes: Partial<Record<LvCategoryCode, number>> = {};
  for (const code of lvScoredCodes) {
    const sum = sums.get(code);
    if (!sum) continue;
    if (sum.lines)
      axes[code] = {
        score: Math.round((sum.tenths * 2) / sum.lines),
        lines: sum.lines,
        unknownLines: sum.unknownLines,
      };
    else unknownAxes[code] = sum.unknownLines;
  }
  return { axes, unknownAxes };
}

// 같은 줄 키는 처음 것만 둔다.
function distinct(records: LvLineRecord[]): LvLineRecord[] {
  const seen = new Set<string>();
  return records.filter((record) => {
    if (seen.has(record.lineKey)) return false;
    seen.add(record.lineKey);
    return true;
  });
}

// 줄에서 재는 카테고리마다 그 값(lineCodes 차례).
function scored(
  record: LvLineRecord,
  profile: LvAnyProfile,
): [LvCategoryCode, LvLineValue][] {
  return lineCodes(record).map((code) => [
    code,
    categoryValue(record, profile, code),
  ]);
}

// 줄의 카테고리 c 값(약속 C4). 1~5번 중 처음 맞는 규칙이 정한다.
function categoryValue(
  record: LvLineRecord,
  profile: LvAnyProfile,
  code: LvCategoryCode,
): LvLineValue {
  const aiTool = code === "A" && record.aiTool;
  const names = record.names.filter((n) => n.category === code);
  const branches = record.branches.filter((b) => b.category === code);
  const kinds = record.kinds.filter((k) => k.category === code);
  // 1판 프로필에는 기술·종류·갈래·AI 도구 값이 없다. 그런 근거가 적힌 줄의 c는 모름(다시 분석하면 나온다), 아니면 5번.
  if (profile.schema === "lv-stat-profile/1")
    return aiTool || names.length || branches.length || kinds.length
      ? "unknown"
      : highest(profile, code);
  if (aiTool) return aiToolValue(profile.aiTool);
  if (names.length) return best(names.map((n) => nameValue(profile, code, n)));
  const { byBranch, byKind } = profile.categories[code];
  if (branches.length)
    return best(branches.map((b) => evidenceValue(byBranch, b.branch)));
  if (kinds.length)
    return best(kinds.map((k) => evidenceValue(byKind, k.kind)));
  return highest(profile, code);
}

// 1번: AI 코딩 도구 줄의 A. 검증된 AI PR 단계가 1 이상이면 그 단계, 아니면 도구 흔적이 있으면 0.5,
// 없으면 0이다. 작업자가 흔적을 확인하지 못했으면(trace null) 모름이다(거짓 0 금지, 약속 C3·C4 고침).
function aiToolValue({ prStage, trace }: LvProfileV2["aiTool"]): LvLineValue {
  if (prStage >= 1) return prStage;
  if (trace === null) return "unknown";
  return trace ? 0.5 : 0;
}

// 2번: 적힌 이름 하나. 그 이름의 칸이 후보이고, '예시' 이름은 같은 종류(byKind)도 lv가 숫자일 때만 후보다(W4).
function nameValue(
  profile: LvProfileV2,
  code: LvCategoryCode,
  name: LvLineName,
): LvLineValue {
  const candidates = [nameEntryValue(profile, code, name)];
  if (name.relation === "example") {
    const kind = entry(profile.categories[code].byKind, name.kind);
    if (kind && kind.lv !== null) candidates.push(kind.lv);
  }
  return best(candidates);
}

// 이름의 칸: L은 languages, L 밖의 언어는 byLanguage, 그 밖은 byTech. 칸이 있으면 그 lv(null이면 모름)다.
// 칸이 없으면 L의 언어는 L LV가 숫자일 때만 0(안 쓴 언어)이고, L LV가 null이면(작업자가 L을 재지 못해 languages가
// 빔) 모름이다. 그 밖은 내가 쓴 이름이면 모름(W1), 작업자가 잴 수 있으면 0, 잴 수 없으면 모름이다(거짓 0 금지).
function nameEntryValue(
  profile: LvProfileV2,
  code: LvCategoryCode,
  name: LvLineName,
): LvLineValue {
  if (code === "L") {
    const { languages, lv } = profile.categories.L;
    if (Object.hasOwn(languages, name.name)) return languages[name.name];
    if (name.kind === "language") return lv === null ? "unknown" : 0;
  } else {
    const category = profile.categories[code];
    const found = entry(
      name.kind === "language" ? category.byLanguage : category.byTech,
      name.name,
    );
    if (found) return found.lv ?? "unknown";
  }
  if (profile.usedTechs.includes(name.name)) return "unknown";
  return profile.detectable[code]?.includes(name.name) ? 0 : "unknown";
}

// 3·4번: 갈래·종류 칸 하나. 칸이 있으면 그 lv이고 null이면 모름이다(W6). 칸이 없어도 모름이다(W2).
// 둘 다 phase2와 관계없다. 작업자는 done·cut 프로필에 정의의 종류·갈래 칸을 모두 쓰고 쓰지 않은 것은
// lv 0 칸이라, 칸이 없는 것은 옛 정의 판으로 잰 프로필뿐이다. 그래서 0은 lv 0 칸에서만 나온다.
function evidenceValue(
  map: Record<string, LvSubLevel>,
  key: string,
): LvLineValue {
  return entry(map, key)?.lv ?? "unknown";
}

// 5번: 카테고리 LV와 그 카테고리의 기술·종류·갈래·언어 칸(L은 languages도) 중 가장 높은 값. lv가 null인 칸은
// 빼고, 카테고리 LV가 null이면 모름이다(W3). 1판 프로필은 카테고리 LV와 L의 languages만 있다.
function highest(profile: LvAnyProfile, code: LvCategoryCode): LvLineValue {
  const { lv } = profile.categories[code];
  if (lv === null) return "unknown";
  const values = [lv];
  if (code === "L")
    values.push(...Object.values(profile.categories.L.languages));
  if (profile.schema === "lv-stat-profile/2")
    for (const map of subLevels(profile, code))
      for (const item of Object.values(map))
        if (item.lv !== null) values.push(item.lv);
  return Math.max(...values);
}

// 2판 카테고리의 기술·종류·갈래 칸과, L이 아니면 언어 칸(L의 언어 값은 languages에 있다).
function subLevels(
  profile: LvProfileV2,
  code: LvCategoryCode,
): Record<string, LvSubLevel>[] {
  if (code === "L") {
    const { byTech, byKind, byBranch } = profile.categories.L;
    return [byTech, byKind, byBranch];
  }
  const { byTech, byKind, byBranch, byLanguage } = profile.categories[code];
  return [byTech, byKind, byBranch, byLanguage];
}

// 맵의 자기 칸만 읽는다(JSON 키가 constructor·toString 같아도 Object.prototype을 읽지 않게).
function entry(
  map: Record<string, LvSubLevel>,
  key: string,
): LvSubLevel | undefined {
  return Object.hasOwn(map, key) ? map[key] : undefined;
}

// 모름이 아닌 후보 중 가장 큰 값. 모두 모름이면 모름.
function best(candidates: LvLineValue[]): LvLineValue {
  const known = candidates.filter(
    (value): value is number => value !== "unknown",
  );
  return known.length ? Math.max(...known) : "unknown";
}
