import { explainReviewReason } from "@/lib/extraction-review-explanation";

export function ReviewReason({ reason }: { reason: unknown }) {
  const explanation = explainReviewReason(reason);
  return (
    <div className="review-reason-explanation">
      <strong>{explanation.title}</strong>
      <dl className="review-reason-facts">
        {explanation.facts.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      <p>{explanation.check}</p>
      {explanation.facts[0][0] !== "저장된 검토 사유" && (
        <details>
          <summary>저장된 검토 사유</summary>
          <p>{explanation.original}</p>
        </details>
      )}
    </div>
  );
}
