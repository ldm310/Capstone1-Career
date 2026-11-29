"use client";

import { useEffect, useId, useMemo, useRef, useState } from "react";
import {
  explainReviewReason,
  type ReviewExplanation,
} from "@/lib/extraction-review-explanation";
import { safeSourceUrl } from "@/lib/review-source-preview";
import type {
  ExtractionReviewDetail,
  ReviewItem,
} from "@/types/extraction-review";
import { ReviewReason } from "./review-reason";
import "./review-evidence.css";

export async function fetchReviewDetail(
  id: string,
  signal: AbortSignal,
): Promise<ExtractionReviewDetail> {
  const response = await fetch(
    `/api/admin/extraction-reviews/${encodeURIComponent(id)}`,
    { signal, cache: "no-store" },
  );
  const data = await response.json();
  if (!response.ok)
    throw new Error(data.error || "비교 자료를 불러오지 못했습니다.");
  if (data?.review?.id !== id || data?.extraction?.id !== id) {
    throw new Error(
      "요청한 추출 실행 번호와 응답이 다릅니다. 다시 불러와 주세요.",
    );
  }
  return data;
}

// Only use literal text within a visible text node. Boundaries, images and
// content whose visibility depends on author CSS need a manual comparison.
function inspectCurrentSource(html: string | null) {
  const fragments: string[] = [];
  const result = { fragments, hasText: false, hasImage: false };
  if (!html || typeof DOMParser === "undefined") return result;
  const source = new DOMParser().parseFromString(html, "text/html");
  const hasStyleSheet = source.querySelector(
    'style, link[rel~="stylesheet" i]',
  );
  source.body
    .querySelectorAll(
      "script, style, template, noscript, iframe, [hidden], [aria-hidden=true i]",
    )
    .forEach((node) => node.remove());
  result.hasText = !!source.body.textContent?.trim();
  result.hasImage = Array.from(source.body.querySelectorAll("img[src]")).some(
    (image) => safeSourceUrl(image.getAttribute("src") || ""),
  );
  if (hasStyleSheet) return result;
  const walker = source.createTreeWalker(source.body, NodeFilter.SHOW_TEXT);
  const textContainers =
    "html body main section article header footer aside nav h1 h2 h3 h4 h5 h6 p div span ol ul li dl dt dd table caption thead tbody tfoot tr th td a em strong b i u s small sub sup blockquote pre code figure figcaption"
      .split(" ")
      .join(",");
  const uncertain = `:not(${textContainers}), [hidden], [style], [inert], [aria-hidden=true i]`;
  while (walker.nextNode()) {
    const node = walker.currentNode;
    if (node.parentElement?.closest(uncertain)) continue;
    const literal = node.textContent ?? "";
    const visible = node.parentElement?.closest("pre")
      ? literal
      : literal.replace(/[\t\n\f\r ]+/g, " ");
    if (visible.trim()) fragments.push(visible);
  }
  return result;
}

function ReviewEvidence({
  detail,
  target,
  onCompare,
  busy,
}: {
  detail: ExtractionReviewDetail;
  target?: ReviewExplanation["target"];
  onCompare?: () => void;
  busy?: boolean;
}) {
  const { extraction, posting } = detail;
  const source = useMemo(
    () => inspectCurrentSource(posting.bodyHtml),
    [posting.bodyHtml],
  );
  const legacy = target?.job === "IT";
  const units = target
    ? extraction.units.filter(
        (unit) =>
          unit.name === target.name &&
          unit.isIt &&
          (legacy || unit.job === target.job),
      )
    : extraction.units;
  return (
    <section className="review-evidence" aria-label="저장된 추출 근거">
      <strong>이 실행에 저장된 직무</strong>
      <p>
        당시 검사에서 의심한 원문의 정확한 위치와 직무 분류 후보는 기록되지
        않았습니다.
      </p>
      {!extraction.isCurrent && (
        <p>
          이 결과는 이전 실행입니다. 현재 본문은 추출 뒤 달라졌을 수 있습니다.
        </p>
      )}
      {!source.hasText && (
        <p>
          {source.hasImage ||
          posting.images.some((image) => safeSourceUrl(image.url))
            ? "현재 공고에는 이미지만 저장되어 있어 글자를 직접 대조해야 합니다."
            : "대조할 본문 글자나 표시 가능한 이미지가 없습니다."}
        </p>
      )}
      {legacy && (
        <p>
          구판 IT 경고에는 세부 분류가 기록되지 않아 이름이 일치하는 IT 직무를
          표시합니다.
        </p>
      )}
      {target && units.length > 1 && (
        <p>
          이름과 검사 대상이 일치하는 직무가 {units.length}개입니다. 어느
          직무에서 경고가 발생했는지 구분할 기록이 없습니다.
        </p>
      )}
      {units.length === 0 && (
        <p>
          {target
            ? "이 이름과 검사 대상에 일치하는 저장 직무를 찾을 수 없습니다."
            : "이 실행에 저장된 직무가 없습니다."}
        </p>
      )}
      {units.map((unit) => {
        const match = unit.items.find(
          (item) =>
            extraction.isCurrent &&
            item.quote?.trim() &&
            source.fragments.some((part) => part.includes(item.quote)),
        );
        return (
          <div className="review-evidence-unit" key={unit.id}>
            <strong>{unit.name || "직무 이름 기록 없음"}</strong>
            <dl className="review-reason-facts">
              <div>
                <dt>저장 분류</dt>
                <dd>{unit.job || "분류 기록 없음"}</dd>
              </div>
              <div>
                <dt>경력</dt>
                <dd>
                  {[unit.career, unit.years].filter(Boolean).join(" · ") ||
                    "기록 없음"}
                </dd>
              </div>
            </dl>
            {match ? (
              <figure>
                <figcaption>
                  현재 원문에서 확인한 문구 · {match.category}
                </figcaption>
                <blockquote>{match.quote}</blockquote>
                <p>추출 문구 · {match.text}</p>
              </figure>
            ) : (
              unit.items.length > 0 && (
                <div>
                  <p>추출 문구 · {unit.items[0].text}</p>
                  <p>현재 본문에서 일치하는 인용을 확인할 수 없습니다.</p>
                </div>
              )
            )}
          </div>
        );
      })}
      <p>
        본문·이미지는 현재 저장본입니다. 추출 당시의 원문은 보관되지 않아, 현재
        공고의 모집부문·항목과 대조해야 합니다.
      </p>
      {onCompare ? (
        <button
          type="button"
          className="review-evidence-link"
          onClick={onCompare}
          disabled={busy}
        >
          전체 원문·이미지 비교
        </button>
      ) : (
        <a className="review-evidence-link" href="#review-source-comparison">
          전체 원문·이미지 비교
        </a>
      )}
    </section>
  );
}

export function ReviewReasons({
  item,
  detail,
  onCompare,
  busy,
}: {
  item: ReviewItem;
  detail?: ExtractionReviewDetail;
  onCompare?: () => void;
  busy: boolean;
}) {
  const panelId = useId();
  const [open, setOpen] = useState<number | null>(null);
  const [cached, setCached] = useState<ExtractionReviewDetail | null>(null);
  const [error, setError] = useState("");
  const pending = useRef<AbortController | null>(null);
  useEffect(() => () => pending.current?.abort(), []);

  const result = detail ?? cached;
  async function loadEvidence() {
    if (result || pending.current) return;
    const controller = new AbortController();
    pending.current = controller;
    setError("");
    try {
      const data = await fetchReviewDetail(item.id, controller.signal);
      if (!controller.signal.aborted) setCached(data);
    } catch (e) {
      if (!controller.signal.aborted)
        setError(e instanceof Error ? e.message : "근거 조회 오류");
    } finally {
      if (pending.current === controller) pending.current = null;
    }
  }
  function toggle(index: number) {
    if (open === index) {
      pending.current?.abort();
      pending.current = null;
      setOpen(null);
    } else {
      setOpen(index);
      void loadEvidence();
    }
  }
  return (
    <>
      <ul className="review-reasons">
        {(item.reviewReasons?.length
          ? item.reviewReasons
          : ["검토 사유 기록 없음"]
        ).map((reason, i) => (
          <li key={i}>
            <ReviewReason reason={reason} />
            <button
              type="button"
              className="review-evidence-toggle"
              aria-expanded={open === i}
              aria-controls={open === i ? panelId : undefined}
              onClick={() => toggle(i)}
            >
              {open === i ? "근거 닫기" : "근거와 추출 결과 확인"}
            </button>
            {open === i && (
              <div id={panelId}>
                {result ? (
                  <ReviewEvidence
                    detail={result}
                    target={explainReviewReason(reason).target}
                    onCompare={onCompare}
                    busy={busy}
                  />
                ) : error ? (
                  <div role="alert">
                    <p>{error}</p>
                    <button
                      type="button"
                      className="review-evidence-link"
                      onClick={() => void loadEvidence()}
                    >
                      근거 다시 불러오기
                    </button>
                  </div>
                ) : (
                  <p role="status">근거를 불러오는 중…</p>
                )}
              </div>
            )}
          </li>
        ))}
      </ul>
      <dl className="review-decision-guide" aria-label="판정 안내">
        <div>
          <dt>정상 등록</dt>
          <dd>원문과 추출 내용이 맞으면 현재 결과를 정상으로 기록합니다.</dd>
        </div>
        <div>
          <dt>재추출 피드백</dt>
          <dd>
            빠지거나 잘못된 직무·문구를 적어 다음 수집에서 재추출하도록
            요청합니다.
          </dd>
        </div>
        <div>
          <dt>넘기기</dt>
          <dd>이 공고를 진행 목록과 변경·마감 확인 대상에서 제외합니다.</dd>
        </div>
      </dl>
    </>
  );
}
