"use client";

import Link from "next/link";
import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type KeyboardEvent,
} from "react";
import { LoadingSpinner } from "@/components/shared/loading-spinner";
import { formatPostingLvLabel, postingLv } from "@/lib/job-evidence";
import { signInUrl } from "@/lib/login-destination";
import {
  analysisEvidenceHref,
  evidenceHref,
} from "@/lib/lv-evidence-navigation";
import type {
  LvPostingEvidence,
  LvPostingEvidenceCategory,
  LvPostingEvidenceItem,
  LvPostingEvidenceResponse,
} from "@/types/lv-posting-evidence";

const missingText = "현재 공고에서 원문을 확인할 수 없습니다.";
const emptyMessages = {
  no_profile: "아직 완료된 GitHub 분석이 없습니다.",
  not_mapped: "아직 이 공고에 연결된 요구사항이 없습니다.",
  no_scores: "현재 분석 결과로 계산할 수 있는 카테고리 LV가 없습니다.",
};

type Selection = { code?: LvPostingEvidenceCategory["code"]; item?: string };

function selectedItems(
  categories: LvPostingEvidenceCategory[],
  selection: Selection,
) {
  const category =
    categories.find((c) => c.code === selection.code) ?? categories[0];
  const item =
    (category?.code === selection.code
      ? category?.items.find((i) => i.id === selection.item)
      : undefined) ?? category?.items[0];
  return { category, item };
}

function RequirementDetail({
  item,
  id,
}: {
  item: LvPostingEvidenceItem;
  id: string;
}) {
  return (
    <section
      className="evidence-detail"
      id={id}
      aria-labelledby={id + "-title"}
    >
      <h3 id={id + "-title"}>선택한 요구사항</h3>
      <p className="posting-original">{item.text ?? missingText}</p>
      <dl className="evidence-facts">
        {item.requirements.length > 0 && (
          <div>
            <dt>요구사항 구분</dt>
            <dd>{item.requirements.join(" · ")}</dd>
          </div>
        )}
        <div>
          <dt>매핑된 기술·분야</dt>
          <dd>{item.mapped.join(" · ") || "기술·분야 지정 없음"}</dd>
        </div>
        <div>
          <dt>카테고리 반영 LV</dt>
          <dd>
            <strong>{formatPostingLvLabel(postingLv(item.score))}</strong>
          </dd>
        </div>
        <div>
          <dt>문장 전체 LV</dt>
          <dd>{formatPostingLvLabel(postingLv(item.lineScore))}</dd>
        </div>
      </dl>
      <div className="evidence-block">
        <h4>적용 규칙</h4>
        <p>{item.ruleLabel}</p>
      </div>
      {!!item.inputs.length && (
        <div className="evidence-block">
          <h4>내 분석값</h4>
          <ul className="evidence-sources" aria-label="내 분석값">
            {item.inputs.map((input, index) => (
              <li key={index}>
                <span>{input.label}</span>
                <span>
                  {formatPostingLvLabel(input.lv)}
                  {input.selected && <strong> · 선택</strong>}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

function CategoryPanel({
  category,
  item,
  onSelect,
}: {
  category: LvPostingEvidenceCategory;
  item: LvPostingEvidenceItem | undefined;
  onSelect: (id: string) => void;
}) {
  return (
    <>
      <div className="evidence-category-heading">
        <div>
          <h2>
            {category.name}{" "}
            <span>{formatPostingLvLabel(postingLv(category.score))}</span>
          </h2>
        </div>
      </div>
      <p className="evidence-summary">
        요구사항 {category.lines}개에 반영된 LV의 평균입니다.
      </p>
      {item && (
        <div className="evidence-columns">
          <div
            className="evidence-metrics posting-requirements"
            role="group"
            aria-label="반영된 요구사항"
          >
            {category.items.map((row) => (
              <button
                type="button"
                key={row.id}
                aria-pressed={row.id === item.id}
                data-focus-key={"item:" + row.id}
                aria-controls="posting-detail"
                onClick={() => onSelect(row.id)}
              >
                <strong>{row.text ?? "원문 확인 불가"}</strong>
                <span className="evidence-measure">
                  {formatPostingLvLabel(postingLv(row.score))}
                </span>
              </button>
            ))}
          </div>
          <RequirementDetail item={item} id="posting-detail" />
        </div>
      )}
    </>
  );
}

function CategoryResult({
  evidence,
  selection,
  onSelect,
}: {
  evidence: LvPostingEvidence;
  selection: Selection;
  onSelect: (selection: Selection) => void;
}) {
  const { categories } = evidence;
  const { category, item } = selectedItems(categories, selection);
  function activate(next: LvPostingEvidenceCategory) {
    if (next.code !== category.code)
      onSelect({ code: next.code, item: next.items[0]?.id });
  }
  function moveTab(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    let next: number;
    switch (event.key) {
      case "ArrowRight":
        next = (index + 1) % categories.length;
        break;
      case "ArrowLeft":
        next = (index + categories.length - 1) % categories.length;
        break;
      case "Home":
        next = 0;
        break;
      case "End":
        next = categories.length - 1;
        break;
      default:
        return;
    }
    event.preventDefault();
    activate(categories[next]);
    document.getElementById("posting-tab-" + categories[next].code)?.focus();
  }
  return (
    <>
      <div className="evidence-tabs" role="tablist" aria-label="공고 카테고리">
        {categories.map((entry, index) => (
          <button
            type="button"
            role="tab"
            key={entry.code}
            id={"posting-tab-" + entry.code}
            data-focus-key={"tab:" + entry.code}
            aria-controls={"posting-panel-" + entry.code}
            aria-selected={category.code === entry.code}
            tabIndex={category.code === entry.code ? 0 : -1}
            onClick={() => activate(entry)}
            onKeyDown={(e) => moveTab(e, index)}
          >
            {entry.name}
            <span className="posting-tab-score">
              {formatPostingLvLabel(postingLv(entry.score))}, {entry.lines}문장
            </span>
          </button>
        ))}
      </div>
      {categories.map((entry) => (
        <section
          role="tabpanel"
          hidden={category.code !== entry.code}
          key={entry.code}
          id={"posting-panel-" + entry.code}
          aria-labelledby={"posting-tab-" + entry.code}
        >
          {category.code === entry.code && (
            <CategoryPanel
              category={category}
              item={item}
              onSelect={(id) => onSelect({ code: category.code, item: id })}
            />
          )}
        </section>
      ))}
    </>
  );
}

type LoadState =
  | { status: "loading" }
  | { status: "error"; httpStatus?: number }
  | { status: "ready"; evidence: LvPostingEvidence };

function ErrorMessage({
  httpStatus,
  jobId,
  retry,
}: {
  httpStatus?: number;
  jobId: string;
  retry: () => void;
}) {
  if (httpStatus === 401)
    return (
      <>
        <p role="alert">로그인 후 공고별 역량 근거를 확인해 주세요.</p>
        <Link href={signInUrl(evidenceHref(jobId))} data-focus-key="login">
          로그인하기
        </Link>
      </>
    );
  if (httpStatus === 403)
    return (
      <p role="alert">이 계정에서는 공고별 역량 근거를 이용할 수 없습니다.</p>
    );
  if (httpStatus === 404 || httpStatus === 400)
    return (
      <>
        <p role="alert">이 공고를 찾을 수 없습니다.</p>
        <Link href="/comparison" data-focus-key="comparison">
          공고 선택하기
        </Link>
      </>
    );
  return (
    <>
      <p role="alert">공고별 역량 근거를 불러오지 못했습니다.</p>
      <button type="button" data-focus-key="retry" onClick={retry}>
        다시 시도
      </button>
    </>
  );
}

export function PostingEvidence({
  jobId,
  embedded = false,
}: {
  jobId: string;
  embedded?: boolean;
}) {
  const [state, setState] = useState<LoadState>({ status: "loading" });
  const [selection, setSelection] = useState<Selection>({});
  const [attempt, setAttempt] = useState(0);
  const container = useRef<HTMLDivElement>(null);
  const restoreFocus = useRef<string | undefined>(undefined);
  function reload(keepFocus: boolean) {
    const focused = document.activeElement;
    if (!keepFocus) {
      restoreFocus.current = undefined;
    } else if (
      focused instanceof HTMLElement &&
      container.current?.contains(focused)
    ) {
      restoreFocus.current = focused.dataset.focusKey;
    }
    setState({ status: "loading" });
    setAttempt((n) => n + 1);
  }
  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const response = await fetch(
          "/api/lv-stat/posting-evidence?" + new URLSearchParams({ jobId }),
          { cache: "no-store", signal: controller.signal },
        );
        if (controller.signal.aborted) return;
        if (!response.ok) {
          setState({ status: "error", httpStatus: response.status });
          return;
        }
        const { evidence }: LvPostingEvidenceResponse = await response.json();
        if (controller.signal.aborted) return;
        if (
          evidence?.jobId !== jobId ||
          !Array.isArray(evidence.categories) ||
          (evidence.status === "ready"
            ? !evidence.categories.length
            : !Object.hasOwn(emptyMessages, evidence.status))
        )
          throw new Error();
        setSelection((previous) => {
          const { category, item } = selectedItems(
            evidence.categories,
            previous,
          );
          return { code: category?.code, item: item?.id };
        });
        setState({ status: "ready", evidence });
      } catch {
        if (!controller.signal.aborted) setState({ status: "error" });
      }
    }
    function refresh(event: Event) {
      controller.abort();
      const sameAccount = event.type !== "career:account";
      if (!sameAccount) setSelection({});
      reload(sameAccount);
    }
    window.addEventListener("focus", refresh);
    window.addEventListener("career:account", refresh);
    void load();
    return () => {
      controller.abort();
      window.removeEventListener("focus", refresh);
      window.removeEventListener("career:account", refresh);
    };
  }, [jobId, attempt]);
  useLayoutEffect(() => {
    if (state.status === "loading") return;
    const key = restoreFocus.current;
    restoreFocus.current = undefined;
    const root = container.current;
    if (!key || !root || document.activeElement !== document.body) return;
    const target =
      Array.from(root.querySelectorAll<HTMLElement>("[data-focus-key]")).find(
        (el) => el.dataset.focusKey === key,
      ) ??
      (key === "retry"
        ? null
        : root.querySelector<HTMLElement>('[aria-pressed="true"]'));
    target?.focus();
  }, [state]);
  if (state.status === "loading")
    return (
      <div className="member-evidence">
        <LoadingSpinner inline />
      </div>
    );
  if (state.status === "error")
    return (
      <div ref={container} className="member-evidence evidence-message">
        <ErrorMessage
          httpStatus={state.httpStatus}
          jobId={jobId}
          retry={() => reload(true)}
        />
      </div>
    );
  const { evidence } = state;
  const personal = !embedded && (
    <Link href={analysisEvidenceHref} data-focus-key="personal">
      내 전체 역량 근거
    </Link>
  );
  if (evidence.status !== "ready")
    return (
      <div ref={container} className="member-evidence evidence-message">
        <p>{emptyMessages[evidence.status]}</p>
        {evidence.status === "no_profile" ? (
          <Link href="/analysis" data-focus-key="analysis">
            분석 화면으로
          </Link>
        ) : (
          personal
        )}
      </div>
    );
  return (
    <div ref={container} className="member-evidence posting-evidence">
      <CategoryResult
        evidence={evidence}
        selection={selection}
        onSelect={setSelection}
      />
      {personal && <footer className="evidence-meta">{personal}</footer>}
    </div>
  );
}
