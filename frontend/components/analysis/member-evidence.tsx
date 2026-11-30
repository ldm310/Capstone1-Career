"use client";

import Link from "next/link";
import {
  useCallback,
  useEffect,
  useId,
  useState,
  type KeyboardEvent,
} from "react";
import { LoadingSpinner } from "@/components/shared/loading-spinner";
import type {
  LvEvidenceCategory,
  LvEvidenceItem,
  LvEvidenceResponse,
  LvMemberEvidence,
} from "@/types/lv-evidence";

const numbers = new Intl.NumberFormat("ko-KR");
const dates = new Intl.DateTimeFormat("ko-KR", {
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  timeZone: "Asia/Seoul",
});

function RepositoryLink({ name, href }: { name: string; href: string }) {
  const valid =
    /^[a-z0-9-]+\/[a-z0-9._-]+$/i.test(name) &&
    !/\/\.{1,2}$/.test(name) &&
    href === "https://github.com/" + name;
  return valid ? (
    <a href={href} target="_blank" rel="noopener noreferrer">
      {name}
    </a>
  ) : (
    <span>{name}</span>
  );
}

function ItemDetail({ item, id }: { item: LvEvidenceItem; id: string }) {
  return (
    <section
      id={id}
      className="evidence-detail"
      aria-labelledby={id + "-title"}
    >
      <h3 id={id + "-title"}>{item.label} 근거</h3>
      <p>{item.explanation}</p>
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
                        <RepositoryLink {...repo} />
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

function MetricSelection({ items }: { items: LvEvidenceItem[] }) {
  const [id, setId] = useState(items[0]?.id);
  const active = items.find((item) => item.id === id) ?? items[0];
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
            onClick={() => setId(item.id)}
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

function CategoryPanel({ category }: { category: LvEvidenceCategory }) {
  const languages = category.languages ?? [];
  const [languageName, setLanguageName] = useState(category.bestLanguage);
  const language =
    languages.find((entry) => entry.name === languageName) ?? languages[0];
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
              onChange={(event) => setLanguageName(event.target.value)}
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
        key={language?.name ?? category.code}
        items={language?.items ?? category.items}
      />
    </>
  );
}

function EvidenceResult({ evidence }: { evidence: LvMemberEvidence }) {
  const { categories } = evidence;
  const [code, setCode] = useState(categories[0]?.code);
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
    setCode(categories[next].code);
    document.getElementById("evidence-tab-" + categories[next].code)?.focus();
  }
  return (
    <div className="member-evidence">
      <div role="tablist" aria-label="역량 카테고리" className="evidence-tabs">
        {categories.map((category, index) => (
          <button
            type="button"
            role="tab"
            key={category.code}
            id={"evidence-tab-" + category.code}
            aria-controls={"evidence-panel-" + category.code}
            aria-selected={category.code === code}
            tabIndex={category.code === code ? 0 : -1}
            onKeyDown={(event) => moveTab(event, index)}
            onClick={() => setCode(category.code)}
          >
            {category.name}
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
          {category.code === code && <CategoryPanel category={category} />}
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
        <span>
          분석한 저장소 {numbers.format(evidence.repositoriesAnalyzed)}개
        </span>
      </footer>
    </div>
  );
}

type EvidenceState =
  | { status: "loading" | "error" }
  | { status: "ready"; evidence: LvMemberEvidence | null };

export function MemberEvidence() {
  const [state, setState] = useState<EvidenceState>({ status: "loading" });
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
        if (!response.ok) throw new Error();
        const data: LvEvidenceResponse = await response.json();
        if (data.evidence !== null && !Array.isArray(data.evidence?.categories))
          throw new Error();
        if (!controller.signal.aborted)
          setState({ status: "ready", evidence: data.evidence });
      } catch {
        if (!controller.signal.aborted) setState({ status: "error" });
      }
    }
    function refreshSession() {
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
  }, [attempt, reload]);
  if (state.status === "loading")
    return (
      <div className="member-evidence">
        <LoadingSpinner inline />
      </div>
    );
  if (state.status === "ready" && state.evidence)
    return <EvidenceResult evidence={state.evidence} />;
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
