import type { ReactNode, Ref } from "react";
import Link from "next/link";

export function AnalysisCompletion({
  count,
  children,
  headingRef,
  onAdd,
}: {
  count: number;
  children: ReactNode;
  headingRef?: Ref<HTMLHeadingElement>;
  onAdd?: () => void;
}) {
  return (
    <section
      className="analysis-complete"
      aria-labelledby="analysis-complete-title"
    >
      <header className="analysis-complete-header">
        <h2 id="analysis-complete-title" ref={headingRef} tabIndex={-1}>
          분석 결과
        </h2>
        <p className="analysis-complete-count">분석 자료 {count}개</p>
      </header>
      <div className="analysis-complete-results">{children}</div>
      <footer className="analysis-complete-actions">
        <Link className="analysis-primary" href="/jobs">
          채용공고에서 더 자세한 내 역량 확인하기
        </Link>
        {onAdd ? (
          <button
            type="button"
            className="analysis-text-button"
            onClick={onAdd}
          >
            자료 더 추가하기
          </button>
        ) : (
          <Link className="analysis-text-button" href="/analysis">
            자료 더 추가하기
          </Link>
        )}
      </footer>
    </section>
  );
}
