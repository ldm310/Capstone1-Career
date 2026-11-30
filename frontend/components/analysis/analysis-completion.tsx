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
      className="analysis-flow analysis-complete"
      aria-labelledby="analysis-complete-title"
    >
      <h2 id="analysis-complete-title" ref={headingRef} tabIndex={-1}>
        분석 완료
      </h2>
      <p className="analysis-complete-count">자료 {count}개 분석 완료</p>
      <div className="analysis-complete-results">{children}</div>
      <Link className="analysis-primary" href="/jobs">
        채용공고에서 더 자세한 내 역량 확인하기
      </Link>
      {onAdd ? (
        <button className="analysis-text-button" onClick={onAdd}>
          자료 더 추가하기
        </button>
      ) : (
        <Link className="analysis-text-button" href="/analysis">
          자료 더 추가하기
        </Link>
      )}
    </section>
  );
}
