export type ReviewExplanation = {
  title: string;
  facts: [string, string][];
  check: string;
  original: string;
  target?: { name: string; job: string };
};

function savedText(reason: unknown) {
  if (typeof reason === "object" && reason !== null && !Array.isArray(reason)) {
    const fields = reason as Record<string, unknown>;
    for (const field of [fields["내용"], fields.message]) {
      if (typeof field === "string" && field.trim()) return field;
      if (typeof field === "number") return String(field);
    }
  }
  if (typeof reason === "string" && reason.trim()) return reason;
  return JSON.stringify(reason) ?? "검토 사유 기록 없음";
}

export function explainReviewReason(reason: unknown): ReviewExplanation {
  const original = savedText(reason);
  const roles = original
    .trim()
    .match(/^모집 직무 칸 (\d+)개\s*\/\s*만든 자리 이름 (\d+)개$/);
  if (roles) {
    return {
      title: "모집 직무 구분 확인 필요",
      original,
      facts: [
        ["입력에서 감지한 모집부문 머리말", roles[1] + "개"],
        ["추출한 직무 이름 종류", roles[2] + "개"],
      ],
      check:
        "공고 표에서 같은 머리말이 반복됐는지, 서로 다른 직무가 하나로 묶였는지 확인하세요. 이름 종류는 신입·경력 표기를 떼고 센 값입니다.",
    };
  }
  const career = original
    .trim()
    .match(/^경력 조건 '(.+)'\s*\/\s*만든 자리 경력:\s*(.*)$/);
  if (career) {
    return {
      title: "경력 조건 확인 필요",
      original,
      facts: [
        ["사이트 경력 조건", career[1]],
        ["추출된 경력", career[2] || "기록 없음"],
      ],
      check: `공고에서 직무별 지원 대상을 확인하고, 사이트 경력 조건 ‘${career[1]}’이 추출 결과에 반영됐는지 대조하세요.`,
    };
  }
  const empty = original
    .trim()
    .match(
      /^(IT|백엔드|데이터 엔지니어) 자리 '(.+)'의 필수·우대·업무가 비어 있음$/,
    );
  if (empty) {
    return {
      title: "직무별 추출 내용 확인 필요",
      original,
      target: { name: empty[2], job: empty[1] },
      facts: [
        ["확인할 자리", empty[2]],
        ["검사 대상", empty[1]],
        ["비어 있는 항목", "자격요건 · 우대사항 · 담당업무"],
      ],
      check:
        "이 자리의 공고 본문과 이미지에서 세 항목을 찾아, 적혀 있는 문구가 빠졌는지 확인하세요.",
    };
  }
  return {
    title: "검토 사유 확인",
    original,
    facts: [["저장된 검토 사유", original]],
    check:
      "저장된 사유와 공고 본문·이미지를 읽고 추출한 직무와 항목을 대조하세요.",
  };
}
