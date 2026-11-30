import type { LvPostingEvidenceRule } from "@/types/lv-posting-evidence";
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
  onSelection?: SelectionListener,
): SavedPostingLevel | null {
  const categoryCodes: LvCategoryCode[] = [];
  const usedCodes: LvCategoryCode[] = [];
  const unknownCodes: LvCategoryCode[] = [];
  const categoryValues: Partial<Record<string, number | null>> = {};
  let tenths = 0;
  for (const [code, value] of scored(record, profile, onSelection)) {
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
  const codes = new Set(distinctLines(records).flatMap(lineCodes));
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
  for (const record of distinctLines(records))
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
export function distinctLines(records: LvLineRecord[]): LvLineRecord[] {
  const seen = new Set<string>();
  return records.filter((record) => {
    if (seen.has(record.lineKey)) return false;
    seen.add(record.lineKey);
    return true;
  });
}

type LvInputSource =
  "category" | "tech" | "language" | "kind" | "branch" | "pr_stage" | "trace";

export interface LvSelectionInput {
  source: LvInputSource;
  key: string;
  lv: number;
  selected: boolean;
}

export interface LvCategorySelection {
  rule: LvPostingEvidenceRule;
  level: LvLineValue;
  inputs: LvSelectionInput[];
}

type SelectionListener = (
  code: LvCategoryCode,
  selection: LvCategorySelection,
) => void;

function scored(
  record: LvLineRecord,
  profile: LvAnyProfile,
  onSelection?: SelectionListener,
): [LvCategoryCode, LvLineValue][] {
  return lineCodes(record).map((code) => [
    code,
    categoryValue(record, profile, code, onSelection),
  ]);
}

// C4의 우선순위와 후보 선택은 점수·근거 양쪽에서 이 함수 하나로 결정한다.
// 일반 점수/경쟁자 계산에서는 후보 목록을 만들지 않는다.
function categoryValue(
  record: LvLineRecord,
  profile: LvAnyProfile,
  code: LvCategoryCode,
  onSelection?: SelectionListener,
): LvLineValue {
  const names = record.names.filter((n) => n.category === code);
  const branches = record.branches.filter((b) => b.category === code);
  const kinds = record.kinds.filter((k) => k.category === code);
  let rule: LvPostingEvidenceRule;
  if (code === "A" && record.aiTool) rule = "ai_tool";
  else if (names.length) rule = "name";
  else if (branches.length) rule = "branch";
  else if (kinds.length) rule = "kind";
  else rule = "highest";

  let best = -Infinity;
  const inputs: LvSelectionInput[] | undefined = onSelection ? [] : undefined;
  function consider(
    source: LvInputSource,
    key: string,
    lv: LvLineValue | null,
    eligible = true,
  ) {
    if (lv === null || lv === "unknown") return;
    if (eligible && lv > best) best = lv;
    inputs?.push({ source, key, lv, selected: eligible });
  }
  if (rule === "highest") {
    highestInputs(profile, code, consider);
  } else if (profile.schema === "lv-stat-profile/2") {
    // 1판에는 이름·종류·갈래·AI 도구 근거가 없으므로 해당 규칙은 모름으로 남긴다.
    const c = profile.categories[code];
    switch (rule) {
      case "ai_tool": {
        const { prStage, trace } = profile.aiTool;
        consider("pr_stage", "", prStage, prStage >= 1);
        if (trace !== null) consider("trace", "", trace ? 0.5 : 0, prStage < 1);
        break;
      }
      case "name":
        for (const n of names) {
          consider(
            n.kind === "language" || code === "L" ? "language" : "tech",
            n.name,
            nameEntryValue(profile, code, n),
          );
          if (n.relation === "example")
            consider("kind", n.kind, evidenceValue(c.byKind, n.kind));
        }
        break;
      case "branch":
        for (const { branch } of branches)
          consider("branch", branch, evidenceValue(c.byBranch, branch));
        break;
      case "kind":
        for (const { kind } of kinds)
          consider("kind", kind, evidenceValue(c.byKind, kind));
        break;
    }
  }
  const level = best === -Infinity ? "unknown" : best;
  if (inputs && onSelection) {
    for (const input of inputs)
      input.selected = input.selected && input.lv === best;
    onSelection(code, { rule, level, inputs });
  }
  return level;
}

// W3: 카테고리 자체가 모름이면 숫자 하위 칸이 있어도 축을 만들지 않는다.
function highestInputs(
  profile: LvAnyProfile,
  code: LvCategoryCode,
  consider: (source: LvInputSource, key: string, lv: number | null) => void,
) {
  const { lv } = profile.categories[code];
  if (lv === null) return;
  consider("category", code, lv);
  if (code === "L")
    for (const [key, level] of Object.entries(profile.categories.L.languages))
      consider("language", key, level);
  if (profile.schema === "lv-stat-profile/1") return;
  function addMap(source: LvInputSource, map: Record<string, LvSubLevel>) {
    for (const [key, item] of Object.entries(map))
      consider(source, key, item.lv);
  }
  const c = profile.categories[code];
  addMap("tech", c.byTech);
  addMap("kind", c.byKind);
  addMap("branch", c.byBranch);
  if (code !== "L") addMap("language", profile.categories[code].byLanguage);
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

// 맵의 자기 칸만 읽는다(JSON 키가 constructor·toString 같아도 Object.prototype을 읽지 않게).
function entry(
  map: Record<string, LvSubLevel>,
  key: string,
): LvSubLevel | undefined {
  return Object.hasOwn(map, key) ? map[key] : undefined;
}
