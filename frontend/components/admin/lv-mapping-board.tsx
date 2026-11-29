"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { ListPagination } from "@/components/shared/list-pagination";
import {
  lineSourceLabels,
  lineStatusLabels,
  mappingSummaryLines,
} from "@/lib/lv-stat/mapping-view";
import type {
  LvLineListStatus,
  LvMappingLines,
  LvMappingReport,
} from "@/types/lv-stat";

// 관리자 LV 공고 줄 매핑 화면(/admin?tab=lv-mapping): 점검 숫자(GET /api/lv-stat/mapping)와 관리자 줄 목록
// (GET /api/lv-stat/mapping/lines). 줄 글은 API가 그때 백엔드에서 읽어 준 것을 보이기만 한다.

// 답에 오류 글이 없을 때(끊김·JSON 아님) 보이는 글. 그 API의 500 글과 같다.
const reportLost = "매핑 점검 숫자를 불러오지 못했어요.";
const linesLost = "매핑 줄 목록을 불러오지 못했어요.";
// 쪽마다 줄 수(줄 목록 API와 같다)
const pageSize = 20;

// GET 한 번의 본문. 200이 아니면 API 글(error)로, 글이 없거나 끊기거나 JSON이 아니면 fallback으로 던진다.
async function getJson(
  url: string,
  signal: AbortSignal,
  fallback: string,
): Promise<unknown> {
  let response: Response;
  let body: unknown;
  try {
    response = await fetch(url, { signal, cache: "no-store" });
    body = await response.json();
  } catch (error) {
    if (signal.aborted) throw error;
    throw new Error(fallback);
  }
  if (response.ok) return body;
  const message =
    typeof body === "object" &&
    body !== null &&
    "error" in body &&
    typeof body.error === "string"
      ? body.error
      : "";
  throw new Error(message || fallback);
}

export function LvMappingBoard() {
  // undefined: 읽는 중, null: 작업자가 아직 숫자를 쓰지 않음
  const [report, setReport] = useState<LvMappingReport | null>();
  const [reportError, setReportError] = useState("");
  const [reportRetry, setReportRetry] = useState(0);
  const [status, setStatus] = useState<LvLineListStatus>("excluded_none");
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<Pick<LvMappingLines, "total" | "items">>({
    total: 0,
    items: [],
  });
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      setReport(undefined);
      setReportError("");
      try {
        const next = (await getJson(
          "/api/lv-stat/mapping",
          controller.signal,
          reportLost,
        )) as { report: LvMappingReport | null };
        if (!controller.signal.aborted) setReport(next.report);
      } catch (error) {
        if (!controller.signal.aborted)
          setReportError(error instanceof Error ? error.message : reportLost);
      }
    })();
    return () => controller.abort();
  }, [reportRetry]);
  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      setBusy(true);
      setError("");
      try {
        const next = (await getJson(
          `/api/lv-stat/mapping/lines?status=${status}&offset=${offset}`,
          controller.signal,
          linesLost,
        )) as LvMappingLines;
        if (controller.signal.aborted) return;
        // 줄이 줄어 이 쪽이 마지막 쪽 뒤면 마지막 쪽을 읽는다.
        const last = Math.max(
          0,
          (Math.ceil(next.total / pageSize) - 1) * pageSize,
        );
        if (offset > last) {
          setOffset(last);
          return;
        }
        setData(next);
      } catch (error) {
        if (!controller.signal.aborted)
          setError(error instanceof Error ? error.message : linesLost);
      } finally {
        if (!controller.signal.aborted) setBusy(false);
      }
    })();
    return () => controller.abort();
  }, [status, offset, retry]);
  return (
    <section className="extraction-review" aria-label="LV 공고 줄 매핑">
      <h2>LV 공고 줄 매핑</h2>
      {reportError ? (
        <div role="alert">
          <p>{reportError}</p>
          <button onClick={() => setReportRetry((v) => v + 1)}>
            다시 시도
          </button>
        </div>
      ) : report === undefined ? (
        <p role="status">불러오는 중…</p>
      ) : report === null ? (
        <p className="review-policy">아직 매핑 점검 숫자가 없어요.</p>
      ) : (
        <div className="review-policy">
          {mappingSummaryLines(report).map((line, index) => (
            <p key={index}>{line}</p>
          ))}
        </div>
      )}
      <div className="publication-tabs" role="group" aria-label="줄 상태">
        {(Object.keys(lineStatusLabels) as LvLineListStatus[]).map((key) => (
          <button
            key={key}
            aria-pressed={key === status}
            onClick={() => {
              setStatus(key);
              setOffset(0);
            }}
          >
            {lineStatusLabels[key]}
          </button>
        ))}
      </div>
      {error ? (
        <div role="alert">
          <p>{error}</p>
          <button onClick={() => setRetry((v) => v + 1)}>다시 시도</button>
        </div>
      ) : (
        <>
          <div className="closed-postings-list" aria-busy={busy}>
            {!busy &&
              data.items.map((item) => (
                <article key={item.lineKey} className="career-panel">
                  <div>
                    <h3>{item.text ?? "줄 글을 불러오지 못했어요."}</h3>
                    <p>{`${lineSourceLabels[item.source]} · 공고 ${item.postingCount}개`}</p>
                  </div>
                  <div>
                    {item.postings.map((posting) => (
                      <p key={posting.jobId}>
                        <Link
                          href={posting.href}
                          target="_blank"
                          rel="noopener noreferrer"
                        >
                          공고 {posting.jobId.replace(/^be:/, "")}
                        </Link>
                      </p>
                    ))}
                  </div>
                </article>
              ))}
            {!busy && !data.total && <p>해당하는 줄이 없어요.</p>}
            {busy && <p role="status">불러오는 중…</p>}
          </div>
          <ListPagination
            total={data.total}
            offset={offset}
            pageSize={pageSize}
            loading={busy}
            label="LV 공고 줄 페이지"
            onChange={setOffset}
          />
        </>
      )}
    </section>
  );
}
