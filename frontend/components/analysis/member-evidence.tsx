"use client";

import Link from "next/link";
import {
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type KeyboardEvent,
} from "react";
import { LoadingSpinner } from "@/components/shared/loading-spinner";
import type { DemoReportItem } from "@/mock/analysis-report-demo";
import { visibleSkillCategories } from "@/lib/skill-categories";
import type { LvCategoryCode } from "@/types/lv-stat";
import { BasicLvSummary } from "./basic-lv-summary";
import type {
  LvEvidenceCategory,
  LvEvidenceItem,
  LvEvidenceResponse,
  LvMemberEvidence,
} from "@/types/lv-evidence";

const numbers = new Intl.NumberFormat("ko-KR");
const unmeasured = visibleSkillCategories.map(({ code, name }) => ({
  code: code as LvCategoryCode,
  name,
  lv: null,
}));
const dates = new Intl.DateTimeFormat("ko-KR", {
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  timeZone: "Asia/Seoul",
});

type Selection = {
  code?: LvEvidenceCategory["code"];
  language?: string;
  item?: string;
};

function resolveSelection(
  evidence: LvMemberEvidence | null,
  requested: Selection,
): Selection {
  const categories = evidence?.categories ?? [];
  const category =
    categories.find((entry) => entry.code === requested.code) ?? categories[0];
  if (!category) return {};
  const saved = category.code === requested.code ? requested : {};
  const languages = category.languages ?? [];
  const language =
    languages.find((entry) => entry.name === saved.language) ??
    languages.find((entry) => entry.name === category.bestLanguage) ??
    languages[0];
  const items = language?.items ?? category.items;
  const item =
    (language?.name === saved.language
      ? items.find((entry) => entry.id === saved.item)
      : undefined) ?? items[0];
  return { code: category.code, language: language?.name, item: item?.id };
}

function RepositoryLink({
  name,
  href,
  check = "",
}: {
  name: string;
  href: string;
  check?: string;
}) {
  const valid =
    /^[a-z0-9-]+\/[a-z0-9._-]+$/i.test(name) &&
    !/\/\.{1,2}$/.test(name) &&
    href === "https://github.com/" + name;
  return valid ? (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      data-focus-key={`repo:${check}:${name}`}
    >
      {name}
    </a>
  ) : (
    <span>{name}</span>
  );
}

function FileFindings({
  findings,
}: {
  findings: NonNullable<DemoReportItem["findings"]>;
}) {
  const sources = new Map<string, typeof findings>();
  for (const finding of findings) {
    const key = JSON.stringify([
      finding.kind,
      finding.project,
      finding.document,
    ]);
    const group = sources.get(key);
    if (group) group.push(finding);
    else sources.set(key, [finding]);
  }
  return (
    <section className="evidence-block" aria-label="프로젝트별 분석 내역">
      <div className="evidence-files-heading">
        <h4>프로젝트별 분석 내역</h4>
        <span>근거 출처 {numbers.format(sources.size)}개</span>
      </div>
      <ul className="evidence-file-list" aria-label="반영된 근거 출처">
        {Array.from(sources, ([key, group], index) => {
          const { project, kind, document } = group[0];
          return (
            <li key={key}>
              <details open={index === 0}>
                <summary>
                  <span>
                    <strong>{project}</strong>
                    <small>
                      {kind}, 근거 {group.length}건
                    </small>
                  </span>
                </summary>
                {document !== project && (
                  <p className="evidence-file-document">{document}</p>
                )}
                {group.map((finding) => {
                  const separator = finding.location.lastIndexOf("/");
                  const folder =
                    separator < 0
                      ? "저장소 최상위"
                      : finding.location.slice(0, separator);
                  const file = finding.location.slice(separator + 1);
                  return (
                    <dl key={`${finding.location}:${finding.method}`}>
                      {kind === "GitHub" ? (
                        <>
                          <div>
                            <dt>폴더</dt>
                            <dd>
                              <code>{folder}</code>
                            </dd>
                          </div>
                          <div>
                            <dt>파일</dt>
                            <dd>
                              <code>{file}</code>
                            </dd>
                          </div>
                        </>
                      ) : (
                        <div>
                          <dt>위치</dt>
                          <dd>{finding.location}</dd>
                        </div>
                      )}
                      <div>
                        <dt>분석 기준</dt>
                        <dd>{finding.method}</dd>
                      </div>
                      <div>
                        <dt>확인한 작업</dt>
                        <dd>{finding.result}</dd>
                      </div>
                    </dl>
                  );
                })}
              </details>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function ItemDetail({ item, id }: { item: DemoReportItem; id: string }) {
  const repositories = new Set([
    ...item.sources.map(({ name }) => name.toLowerCase()),
    ...(item.checks ?? []).flatMap(({ repositories }) =>
      repositories.map(({ name }) => name.toLowerCase()),
    ),
  ]);
  return (
    <section
      id={id}
      className="evidence-detail"
      aria-labelledby={id + "-title"}
    >
      <h3 id={id + "-title"}>{item.label} 근거</h3>
      <p>{item.explanation}</p>
      {!!item.findings?.length && (
        <FileFindings key={item.id} findings={item.findings} />
      )}
      {repositories.size > 0 && (
        <p className="evidence-repository-count">
          이 항목의 근거 저장소 {numbers.format(repositories.size)}개
        </p>
      )}
      {item.details.length > 0 && (
        <dl className="evidence-facts">
          {item.details.map((detail) => (
            <div key={detail.label}>
              <dt>{detail.label}</dt>
              <dd>{detail.value}</dd>
            </div>
          ))}
        </dl>
      )}
      {item.sources.length > 0 && (
        <div className="evidence-block">
          <h4>저장소별 내역</h4>
          <ul className="evidence-sources">
            {item.sources.map((source) => (
              <li key={source.name}>
                <RepositoryLink {...source} />
                <span>
                  {numbers.format(source.value)}
                  {source.unit}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {!!item.checks?.length && (
        <div className="evidence-block">
          <h4>확인 항목</h4>
          <ul className="evidence-checks">
            {item.checks.map((check) => (
              <li key={check.label}>
                <div>
                  <span>{check.label}</span>
                  <strong>{numbers.format(check.points)}점</strong>
                </div>
                {check.repositories.length > 0 && (
                  <ul>
                    {check.repositories.map((repo) => (
                      <li key={repo.name}>
                        <RepositoryLink {...repo} check={check.label} />
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
      {item.sourceNote && (
        <p className="evidence-source-note">{item.sourceNote}</p>
      )}
      {!!item.thresholds?.length && (
        <div className="evidence-block">
          <h4>단계별 시작값</h4>
          <ol className="evidence-thresholds">
            {item.thresholds.map((value, i) => (
              <li
                key={i}
                aria-current={item.level === i + 1 ? "step" : undefined}
              >
                <span>{i + 1}단계</span>
                <strong>
                  {numbers.format(value)}
                  {item.unit}
                </strong>
              </li>
            ))}
          </ol>
        </div>
      )}
    </section>
  );
}

function MetricSelection({
  items,
  id,
  onSelect,
}: {
  items: LvEvidenceItem[];
  id?: string;
  onSelect: (id: string) => void;
}) {
  const active = items.find((item) => item.id === id);
  const detailId = useId();
  if (!active)
    return (
      <p className="evidence-unavailable">
        이 분석에서는 세부 항목을 보관하지 않았습니다.
      </p>
    );
  return (
    <div className="evidence-columns">
      <div className="evidence-metrics" role="group" aria-label="측정 항목">
        {items.map((item) => (
          <button
            type="button"
            key={item.id}
            onClick={() => onSelect(item.id)}
            data-focus-key={"item:" + item.id}
            aria-pressed={item.id === active.id}
            aria-controls={detailId}
          >
            <strong>{item.label}</strong>
            <span className="evidence-stage">
              {item.level !== null
                ? `${numbers.format(item.level)}단계`
                : item.unit === "점"
                  ? "점수"
                  : null}
            </span>
            <span className="evidence-measure">
              {item.value === null
                ? "값 없음"
                : numbers.format(item.value) + item.unit}
            </span>
            {!item.included && <small>평균 제외</small>}
          </button>
        ))}
      </div>
      <ItemDetail id={detailId} item={active} />
    </div>
  );
}

function CategoryPanel({
  category,
  selection,
  onSelect,
}: {
  category: LvEvidenceCategory;
  selection: Selection;
  onSelect: (selection: Selection) => void;
}) {
  const languages = category.languages ?? [];
  const language = languages.find((entry) => entry.name === selection.language);
  const lv = language?.lv ?? category.lv;
  return (
    <>
      <div className="evidence-category-heading">
        <div>
          <p className="evidence-scale">내 카테고리 LV · 5점 기준</p>
          <h2>
            {language?.name ?? category.name}{" "}
            <span>LV {lv === null ? "미산정" : lv.toFixed(1)}</span>
          </h2>
        </div>
        {languages.length > 1 && (
          <label className="evidence-language">
            언어
            <select
              value={language?.name}
              data-focus-key="language"
              onChange={(event) =>
                onSelect({ code: category.code, language: event.target.value })
              }
            >
              {languages.map((entry) => (
                <option key={entry.name}>{entry.name}</option>
              ))}
            </select>
          </label>
        )}
      </div>
      {language && category.lv !== null && language.lv !== category.lv && (
        <p className="evidence-overall">
          프로그래밍 활용 전체 LV {category.lv.toFixed(1)}
        </p>
      )}
      <p className="evidence-summary">
        {language?.summary ?? category.summary}
      </p>
      <MetricSelection
        items={language?.items ?? category.items}
        id={selection.item}
        onSelect={(item) =>
          onSelect({ code: category.code, language: language?.name, item })
        }
      />
    </>
  );
}

function EvidenceResult({
  evidence,
  selection,
  onSelect,
  showChart,
}: {
  evidence: LvMemberEvidence;
  selection: Selection;
  onSelect: (selection: Selection) => void;
  showChart?: boolean;
}) {
  const { categories } = evidence;
  const code = selection.code;
  function selectCategory(next: LvEvidenceCategory["code"]) {
    if (code !== next) onSelect({ code: next });
  }
  const date = new Date(evidence.analyzedAt);
  function moveTab(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    let next: number;
    switch (event.key) {
      case "Home":
        next = 0;
        break;
      case "End":
        next = categories.length - 1;
        break;
      case "ArrowLeft":
        next = (index + categories.length - 1) % categories.length;
        break;
      case "ArrowRight":
        next = (index + 1) % categories.length;
        break;
      default:
        return;
    }
    event.preventDefault();
    selectCategory(categories[next].code);
    document.getElementById("evidence-tab-" + categories[next].code)?.focus();
  }
  return (
    <>
      <header className="evidence-report-heading">
        <h2>기본 역량 분석 결과</h2>
        <span>
          분석한 저장소 {numbers.format(evidence.repositoriesAnalyzed)}개
        </span>
      </header>
      {showChart && <BasicLvSummary categories={categories} />}
      <div role="tablist" aria-label="역량 카테고리" className="evidence-tabs">
        {categories.map((category, index) => (
          <button
            type="button"
            role="tab"
            key={category.code}
            id={"evidence-tab-" + category.code}
            data-focus-key={"tab:" + category.code}
            aria-controls={"evidence-panel-" + category.code}
            aria-selected={category.code === code}
            aria-label={category.name}
            aria-describedby={"evidence-score-" + category.code}
            tabIndex={category.code === code ? 0 : -1}
            onKeyDown={(event) => moveTab(event, index)}
            onClick={() => selectCategory(category.code)}
          >
            <span>{category.name}</span>
            <strong id={"evidence-score-" + category.code}>
              {category.lv === null ? "미산정" : `LV ${category.lv.toFixed(1)}`}
            </strong>
          </button>
        ))}
      </div>
      {categories.map((category) => (
        <section
          key={category.code}
          role="tabpanel"
          hidden={category.code !== code}
          id={"evidence-panel-" + category.code}
          aria-labelledby={"evidence-tab-" + category.code}
        >
          {category.code === code && (
            <CategoryPanel
              category={category}
              selection={selection}
              onSelect={onSelect}
            />
          )}
        </section>
      ))}
      <footer className="evidence-meta">
        <span>
          {Number.isFinite(date.getTime()) ? (
            <>
              분석일{" "}
              <time dateTime={evidence.analyzedAt}>{dates.format(date)}</time>
            </>
          ) : (
            "분석일 정보 없음"
          )}
        </span>
      </footer>
    </>
  );
}

export function MemberEvidencePreview({
  evidence,
  showChart,
}: {
  evidence: LvMemberEvidence;
  showChart?: boolean;
}) {
  const [selection, setSelection] = useState(() =>
    resolveSelection(evidence, { code: "B" }),
  );
  return (
    <div
      className={
        showChart ? "member-evidence member-evidence-inline" : "member-evidence"
      }
    >
      <EvidenceResult
        evidence={evidence}
        selection={selection}
        onSelect={(next) => setSelection(resolveSelection(evidence, next))}
        showChart={showChart}
      />
    </div>
  );
}

type EvidenceState =
  | { status: "loading" | "error" }
  | { status: "ready"; evidence: LvMemberEvidence | null };

export function MemberEvidence({
  showChart = false,
}: { showChart?: boolean } = {}) {
  const [state, setState] = useState<EvidenceState>({ status: "loading" });
  const [selection, setSelection] = useState<Selection>({});
  const container = useRef<HTMLDivElement>(null);
  const focusKey = useRef<string | undefined>(undefined);
  const [attempt, setAttempt] = useState(0);
  const reload = useCallback(() => {
    setState({ status: "loading" });
    setAttempt((n) => n + 1);
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const response = await fetch("/api/lv-stat/evidence", {
          cache: "no-store",
          signal: controller.signal,
        });
        if (showChart && response.status === 404) {
          if (!controller.signal.aborted)
            setState({ status: "ready", evidence: null });
          return;
        }
        if (!response.ok) throw new Error();
        const data: LvEvidenceResponse = await response.json();
        if (data.evidence !== null && !Array.isArray(data.evidence?.categories))
          throw new Error();
        if (!controller.signal.aborted) {
          setSelection((previous) => resolveSelection(data.evidence, previous));
          setState({ status: "ready", evidence: data.evidence });
        }
      } catch {
        if (!controller.signal.aborted) setState({ status: "error" });
      }
    }
    function refreshSession(event: Event) {
      const focused = document.activeElement;
      if (event.type === "career:account") {
        setSelection({});
        focusKey.current = undefined;
      } else if (
        focused instanceof HTMLElement &&
        container.current?.contains(focused)
      ) {
        focusKey.current = focused.dataset.focusKey;
      }
      controller.abort();
      reload();
    }
    window.addEventListener("focus", refreshSession);
    window.addEventListener("career:account", refreshSession);
    void load();
    return () => {
      controller.abort();
      window.removeEventListener("focus", refreshSession);
      window.removeEventListener("career:account", refreshSession);
    };
  }, [attempt, reload, showChart]);
  useLayoutEffect(() => {
    if (state.status === "loading") return;
    const key = focusKey.current;
    focusKey.current = undefined;
    const root = container.current;
    if (!key || !root || document.activeElement !== document.body) return;
    // 새 응답에 실제로 나타난 위치만 복원한다. 링크가 사라졌으면 현재 선택 항목으로 돌아간다.
    const target =
      Array.from(root.querySelectorAll<HTMLElement>("[data-focus-key]")).find(
        (node) => node.dataset.focusKey === key,
      ) ??
      root.querySelector<HTMLElement>('[aria-pressed="true"]') ??
      root.querySelector<HTMLElement>('[role="tab"][aria-selected="true"]');
    target?.focus();
  }, [state]);
  if (state.status === "loading")
    return (
      <div className="member-evidence">
        <LoadingSpinner inline />
      </div>
    );
  if (state.status === "ready" && state.evidence)
    return (
      <div
        ref={container}
        className={
          showChart
            ? "member-evidence member-evidence-inline"
            : "member-evidence"
        }
      >
        <EvidenceResult
          evidence={state.evidence}
          selection={selection}
          onSelect={(next) =>
            setSelection(resolveSelection(state.evidence, next))
          }
          showChart={showChart}
        />
      </div>
    );
  if (showChart && state.status === "ready")
    return (
      <section
        className="member-evidence member-evidence-inline"
        aria-label="기본 역량 분석 결과"
      >
        <header className="evidence-report-heading">
          <h2>기본 역량 분석 결과</h2>
        </header>
        <p>기본 역량 LV는 GitHub 계정 분석을 완료하면 표시돼요.</p>
        <BasicLvSummary categories={unmeasured} />
      </section>
    );
  return (
    <div className="member-evidence evidence-message">
      {state.status === "error" ? (
        <>
          <p role="alert">역량 근거를 불러오지 못했습니다.</p>
          <button type="button" onClick={reload}>
            다시 시도
          </button>
        </>
      ) : (
        <>
          <p>아직 완료된 GitHub 분석이 없습니다.</p>
          <Link href="/analysis">분석 화면으로</Link>
        </>
      )}
    </div>
  );
}
