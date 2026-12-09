"use client";

import Link from "next/link";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type Ref,
} from "react";
import { LoadingSpinner } from "@/components/shared/loading-spinner";
import { formatPostingLvLabel, postingLv } from "@/lib/job-evidence";
import { detailEvidenceHref } from "@/lib/lv-evidence-navigation";
import { signInUrl } from "@/lib/login-destination";
import {
  coverageLabel,
  usePostingDetail,
  type ScoredItem,
} from "@/lib/posting-detail-client";
import type { PostingDetailKind } from "@/types/posting-detail";

const kinds: Record<PostingDetailKind, string> = {
  code_metric: "코드 측정값",
  code_check: "코드 확인 항목",
  technology: "확인된 기술",
  document_claim: "문서에 기재된 기술",
};

function ItemDetail({ item }: { item: ScoredItem }) {
  return (
    <section
      className="evidence-detail"
      id="detail-criterion"
      aria-labelledby="detail-criterion-title"
    >
      <h3 id="detail-criterion-title">{item.focus}</h3>
      <p>{item.criterion}</p>
      <dl className="evidence-facts">
        <div>
          <dt>평가 LV</dt>
          <dd>
            <strong>{formatPostingLvLabel(postingLv(item.score))}</strong>
          </dd>
        </div>
        <div>
          <dt>충족 범위</dt>
          <dd>{coverageLabel[item.coverage]}</dd>
        </div>
      </dl>
      <div className="evidence-block">
        <h4>확인된 근거</h4>
        {item.evidence.length ? (
          <ul className="evidence-checks">
            {item.evidence.map((fact) => (
              <li key={fact.id}>
                <div>
                  <strong>{fact.label}</strong>
                  <span>
                    {fact.unit === "LV"
                      ? formatPostingLvLabel(fact.value)
                      : `${fact.value}${fact.unit}`}
                  </span>
                </div>
                <p className="evidence-source-note">
                  {kinds[fact.kind]}
                  {fact.level !== null &&
                    fact.unit !== "LV" &&
                    `, ${formatPostingLvLabel(fact.level)}`}
                </p>
                {fact.sources.length > 0 && (
                  <ul aria-label={fact.label + " 출처"}>
                    {fact.sources.map((source) => (
                      <li key={source.href}>
                        <a href={source.href}>{source.name}</a>
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <p>이 기준과 연결된 확인값이 없어요.</p>
        )}
      </div>
      <div className="evidence-block">
        <h4>추가로 확인할 근거</h4>
        {item.gaps.length ? (
          <ul>
            {item.gaps.map((gap) => (
              <li key={gap}>{gap}</li>
            ))}
          </ul>
        ) : (
          <p>추가로 확인할 항목이 없어요.</p>
        )}
      </div>
    </section>
  );
}

export function PostingDetailEvidence({
  jobId,
  memberId,
}: {
  jobId: string;
  memberId: string;
}) {
  const [selected, select] = useState<number>();
  const choices = useRef<HTMLDivElement>(null);
  const restore = useRef<ScoredItem | undefined>(undefined);
  const viewer = useRef<string | null>(memberId);
  const verifySession = useCallback(async (signal: AbortSignal) => {
    let id: string | null = null;
    try {
      const response = await fetch("/api/account", {
        cache: "no-store",
        signal,
      });
      const account = response.ok ? await response.json() : null;
      if (account?.guest === false && typeof account.user?.id === "string")
        id = account.user.id;
    } catch {
      // 회원을 확인하지 못한 경우에도 이전 선택을 새 조회에 적용하지 않는다.
    }
    if (signal.aborted) return;
    if (!id || id !== viewer.current) {
      restore.current = undefined;
      select(undefined);
    }
    viewer.current = id;
  }, []);
  const { state, run } = usePostingDetail(jobId, { verifySession });
  useEffect(() => {
    const remember = (event: FocusEvent) => {
      if (event.target !== window) {
        // 로딩 중 다른 요소로 이동했다면 이후 초점이 body로 돌아와도 복원하지 않는다.
        if (state.status === "loading") restore.current = undefined;
        return;
      }
      if (state.status !== "complete") return;
      const active = document.activeElement;
      restore.current =
        active instanceof HTMLButtonElement && choices.current?.contains(active)
          ? state.items.find((row) => String(row.seq) === active.dataset.seq)
          : undefined;
    };
    const accountChanged = () => {
      restore.current = undefined;
      select(undefined);
    };
    window.addEventListener("focus", remember, true);
    window.addEventListener("career:account", accountChanged);
    return () => {
      window.removeEventListener("focus", remember, true);
      window.removeEventListener("career:account", accountChanged);
    };
  }, [state]);
  useLayoutEffect(() => {
    if (state.status === "loading") return;
    const previous = restore.current;
    restore.current = undefined;
    if (
      !previous ||
      state.status !== "complete" ||
      document.activeElement !== document.body
    )
      return;
    const same = state.items.find(
      (row) =>
        row.seq === previous.seq &&
        row.focus === previous.focus &&
        row.criterion === previous.criterion,
    );
    if (same)
      choices.current
        ?.querySelector<HTMLButtonElement>(`[data-seq="${same.seq}"]`)
        ?.focus();
  }, [state]);
  if (state.status === "loading")
    return (
      <div className="member-evidence">
        <LoadingSpinner inline />
      </div>
    );
  if (state.status !== "complete")
    return (
      <div className="member-evidence evidence-message">
        <p role={state.status === "error" ? "alert" : "status"}>
          {state.message}
        </p>
        {state.status === "no_analysis" && (
          <Link href="/analysis">분석 화면으로</Link>
        )}
        {state.status === "error" && state.httpStatus === 401 && (
          <Link href={signInUrl(detailEvidenceHref(jobId))}>로그인하기</Link>
        )}
        {(state.status === "unavailable" ||
          state.status === "changed" ||
          (state.status === "error" &&
            state.httpStatus !== 401 &&
            state.httpStatus !== 403)) && (
          <button type="button" onClick={() => run("read")}>
            다시 확인
          </button>
        )}
      </div>
    );
  return (
    <PostingDetailEvidenceResult
      items={state.items}
      selected={selected}
      onSelect={select}
      choicesRef={choices}
    />
  );
}

export function PostingDetailEvidenceResult({
  items,
  selected,
  onSelect,
  choicesRef,
}: {
  items: ScoredItem[];
  selected?: number;
  onSelect: (seq: number) => void;
  choicesRef?: Ref<HTMLDivElement>;
}) {
  const item = items.find((i) => i.seq === selected) ?? items[0];
  return (
    <div className="member-evidence posting-evidence">
      <div className="evidence-columns">
        <div
          ref={choicesRef}
          className="evidence-metrics posting-requirements"
          role="group"
          aria-label="세부 역량 선택"
        >
          {items.map((row) => (
            <button
              type="button"
              key={row.seq}
              data-seq={row.seq}
              aria-pressed={row.seq === item.seq}
              aria-controls="detail-criterion"
              onClick={() => onSelect(row.seq)}
            >
              <strong>{row.focus}</strong>
              <span className="evidence-measure">
                {formatPostingLvLabel(postingLv(row.score))}
              </span>
            </button>
          ))}
        </div>
        <ItemDetail item={item} />
      </div>
    </div>
  );
}
