"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  expectedMemberHeader,
  checkedMemberHeader,
  memberChangedMessage,
} from "@/lib/lv-member-condition";
import { usePathname, useSearchParams } from "next/navigation";
import {
  usePostingDetail,
  type DetailAdmissionMode,
} from "@/lib/posting-detail-client";
import { evidenceJobId } from "@/lib/lv-evidence-navigation";
import { signInUrl } from "@/lib/login-destination";
import { currentFindings } from "@/lib/workspace-selectors";
import {
  visibleSkillCategories as skillCategories,
  hasVisibleSkillCategory,
} from "@/lib/skill-categories";
import {
  connectJobEvidence,
  formatPostingLv,
  postingLv,
  type PostingKeyword,
  type PersonalKeyword,
} from "@/lib/job-evidence";
import type { Workspace } from "@/types/workspace";
import type { SkillReview } from "@/types/growth";
import type { DisplayPostingRow, PublicPostingLevels } from "@/types/lv-public";
import type { LvCategoryCode } from "@/types/lv-stat";
import type { PostingLevels } from "@/types/posting-level";
import type { PostingFocus, PublicJob } from "@/types/public-job";
import { SavedLevelRadar } from "./saved-level-radar";
import { RadarAxisHighlight, RadarPoint } from "./radar-point";
import { LoadingSpinner } from "@/components/shared/loading-spinner";
import { PostingCompetencies, postingHighlight } from "./posting-competencies";

// RDS는 행을 주고, 현재 LV_STAT은 공개 축을 함께 준다. 축이 없는 이전 답의 라벨은 비교선 판정에만 쓴다.
type DisplayLevels = Pick<PostingLevels, "source" | "sources" | "labels"> & {
  levels: DisplayPostingRow[];
} & Partial<
  Pick<PublicPostingLevels, "axes" | "reference" | "acceptedReference" | "mapping">
>;

interface Result {
  jobId: string;
  viewer: "visitor" | "member";
  keywords: PostingKeyword[];
  exampleKeywords?: boolean;
  memberId?: string;
  sourceCount: number;
  hasDocumentAnalysis?: boolean;
  rows: PersonalKeyword[];
  error?: string;
  keywordError?: string;
  saved?: DisplayLevels;
  levelError?: string;
  focus?: PostingFocus[];
  focusError?: boolean;
}

function validFocus(items: unknown): items is PostingFocus[] {
  return (
    Array.isArray(items) &&
    items.length <= 3 &&
    items.every(
      (item) =>
        item &&
        Number.isInteger(item.seq) &&
        item.seq >= 1 &&
        item.seq <= 3 &&
        typeof item.focus === "string" &&
        item.focus.trim() &&
        typeof item.criterion === "string" &&
        item.criterion.trim() &&
        [item.reason, item.companyQuote, item.postingQuote].every(
          (text) => text == null || typeof text === "string",
        ),
    ) &&
    new Set(items.map((item) => item.seq)).size === items.length
  );
}

function EvidenceRadar({
  rows,
  highlighted,
}: {
  rows: PersonalKeyword[];
  highlighted: LvCategoryCode;
}) {
  const hasLevels = rows.some(
    (row) => hasVisibleSkillCategory(row.categoryCodes) && row.assessed,
  );
  const axes = skillCategories.flatMap((category) => {
    const items = rows.filter((row) =>
      row.categoryCodes.includes(category.code),
    );
    if (!items.length) return [];
    const scored = items.filter((row) => row.myLevel !== null);
    const linked = items.filter((row) => row.evidence.length).length;
    return [
      {
        ...category,
        total: items.length,
        linked,
        value: hasLevels
          ? scored.length
            ? Math.round(
                scored.reduce((sum, row) => sum + row.myLevel!, 0) /
                  scored.length,
              )
            : null
          : Math.round((linked / items.length) * 100),
      },
    ];
  });
  const primary = axes.find(({ code }) => code === highlighted) ?? axes[0];
  if (!primary) return <SavedLevelRadar levels={[]} />;
  const point = (index: number, value: number) => {
    const angle = (index / axes.length) * 2 * Math.PI - Math.PI / 2;
    return {
      x: 230 + Math.cos(angle) * value,
      y: 175 + Math.sin(angle) * value,
    };
  };
  const polygon = (values: (number | null)[]) =>
    values
      .map((value, index) => {
        const p = point(index, (value ?? 0) * 1.02);
        return `${p.x},${p.y}`;
      })
      .join(" ");
  const label = hasLevels
    ? "평가 완료 키워드의 카테고리별 LV 평균, 0–5"
    : "공고 요건 중 내 자료의 근거 후보가 연결된 비율";
  const displayValue = (value: number | null) =>
    value === null
      ? "평가 자료 없음"
      : hasLevels
        ? `LV ${formatPostingLv(postingLv(value))}`
        : `${value}%`;
  return (
    <section
      className="personal-radar-card"
      aria-labelledby="personal-radar-title"
    >
      <header>
        <h4 id="personal-radar-title">
          {hasLevels ? "공고별 내 역량" : "공고별 근거 연결 현황"}
        </h4>
        <p>{label}</p>
      </header>
      {axes.length >= 3 ? (
        <svg
          viewBox="0 0 460 350"
          role="group"
          aria-label={`${label}. ${axes.map((axis) => `${axis.name}: ${displayValue(axis.value)}${hasLevels ? "" : `, 후보 ${axis.linked}/${axis.total}개`}`).join(". ")}`}
        >
          <title>{label}</title>
          {[20, 40, 60, 80, 100].map((tick) => (
            <polygon
              key={tick}
              points={polygon(axes.map(() => tick))}
              fill="none"
              stroke="#dce6ee"
            />
          ))}
          {axes.map((axis, index) => {
            const edge = point(index, 102),
              text = point(index, 137);
            return (
              <g
                key={axis.code}
                data-analysis-axis={axis.code}
                data-highlighted={axis.code === primary.code || undefined}
              >
                <line
                  x1="230"
                  y1="175"
                  x2={edge.x}
                  y2={edge.y}
                  stroke="#e6edf2"
                />
                {axis.code === primary.code && (
                  <RadarAxisHighlight x={edge.x} y={edge.y} />
                )}
                <text
                  x={text.x}
                  y={text.y}
                  textAnchor={
                    Math.abs(text.x - 230) < 8
                      ? "middle"
                      : text.x > 230
                        ? "start"
                        : "end"
                  }
                  fontSize="11"
                  fill={axis.code === primary.code ? "#165774" : "#4a6072"}
                  fontWeight={axis.code === primary.code ? 750 : undefined}
                >
                  {axis.label.map((line, i) => (
                    <tspan key={line} x={text.x} dy={i ? 14 : 0}>
                      {line.replaceAll("·", ", ")}
                    </tspan>
                  ))}
                </text>
              </g>
            );
          })}
          {hasLevels ? (
            <polyline
              data-analysis-result=""
              points={axes
                .flatMap((axis, index) => {
                  if (axis.value === null) return [];
                  const p = point(index, axis.value * 1.02);
                  return [`${p.x},${p.y}`];
                })
                .join(" ")}
              fill="none"
              stroke="#315e7e"
              strokeWidth="2"
            />
          ) : (
            <polygon
              data-analysis-result=""
              points={polygon(axes.map((axis) => axis.value))}
              fill="#315e7e"
              fillOpacity=".15"
              stroke="#315e7e"
              strokeWidth="2"
            />
          )}
          {axes.map((axis, index) => {
            if (axis.value === null) return null;
            const p = point(index, axis.value * 1.02);
            return (
              <RadarPoint
                key={axis.code}
                x={p.x}
                y={p.y}
                color="#315e7e"
                category={axis.name.replaceAll("·", ", ")}
                series={hasLevels ? "내" : "근거 후보 연결률"}
                unit={hasLevels ? "LV" : "%"}
                score={hasLevels ? postingLv(axis.value) : axis.value}
                viewWidth={460}
                kind="mine"
              />
            );
          })}
        </svg>
      ) : (
        <p className="personal-comparison-note">
          {axes
            .map(({ name, value }) => `${name} ${displayValue(value)}`)
            .join(", ")}
        </p>
      )}
      <div className="posting-competency-highlight">
        <i aria-hidden="true" /> 공고 핵심 축 <strong>{primary.name}</strong>
      </div>
      <ul className="personal-comparison-notes">
        {hasLevels ? (
          <li>평가가 완료된 역량 문장, 키워드만 평균에 포함합니다.</li>
        ) : (
          <>
            <li>근거 후보 연결률은 LV, 합격 점수가 아닙니다.</li>
            <li>연결된 내용은 항목별로 확인할 수 있습니다.</li>
          </>
        )}
        <li>공고에 해당 요건이 없는 카테고리는 평가하지 않습니다.</li>
      </ul>
    </section>
  );
}

// 공고 줄 색인에 없는 공고(약속 C5 mapping의 not_mapped_yet): 행·축이 없다.
const notMappedYet = "이 공고의 요건 줄은 아직 매핑 전이에요.";

export function PersonalJobComparison({ job }: { job: PublicJob }) {
  const jobId = job.id;
  const pathname = usePathname(),
    params = useSearchParams();
  const loginUrl = signInUrl(
    pathname + (params.size ? "?" + params.toString() : ""),
  );
  const [result, setResult] = useState<Result | null>(null);
  const [attempt, setAttempt] = useState<{ mode: DetailAdmissionMode }>({
    mode: "first",
  });
  const [focusReadyFor, setFocusReadyFor] = useState<{
    jobId: string;
    attempt: typeof attempt;
  }>();
  const refreshComparison = useCallback(
    (mode: DetailAdmissionMode = "first") => {
      setResult(null);
      setAttempt({ mode });
    },
    [],
  );
  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => {
      controller.abort();
      refreshComparison(attempt.mode === "read-only" ? "read-only" : "first");
    };
    window.addEventListener("career:account", refresh);
    window.addEventListener("focus", refresh);
    const read = async (url: string, headers?: HeadersInit) => {
      const response = await fetch(url, {
        signal: controller.signal,
        headers,
        cache: "no-store",
      });
      return { response, data: await response.json() };
    };
    (async () => {
      const focusRequest = jobId.startsWith("be:")
        ? read(`/api/jobs/focus?jobId=${encodeURIComponent(jobId)}`).then(
            ({ response, data }) => {
              const items = response.ok ? data?.items : undefined;
              if (!validFocus(items)) return undefined;
              if (items.length && !controller.signal.aborted)
                setFocusReadyFor({ jobId, attempt });
              return items;
            },
          )
        : null;
      const [keywordResult, accountResult, focusResult] =
        await Promise.allSettled([
          read(`/api/jobs/keywords?jobId=${encodeURIComponent(jobId)}`),
          read("/api/account"),
          focusRequest,
        ]);
      if (controller.signal.aborted) return;
      const keywordData =
        keywordResult.status === "fulfilled" ? keywordResult.value : null;
      const account =
        accountResult.status === "fulfilled" ? accountResult.value : null;
      const keywords =
        keywordData?.response.ok && Array.isArray(keywordData.data.keywords)
          ? (keywordData.data.keywords as PostingKeyword[])
          : [];
      const criteria =
        focusResult.status === "fulfilled"
          ? (focusResult.value ?? undefined)
          : undefined;
      const current: Result = {
        jobId,
        viewer: "visitor",
        keywords,
        exampleKeywords: keywordData?.data.source === "EXAMPLE",
        rows: [],
        sourceCount: 0,
        focus: criteria,
        focusError: jobId.startsWith("be:") && !criteria,
        keywordError: !keywordData?.response.ok
          ? "공고의 역량 키워드를 불러오지 못했습니다."
          : undefined,
      };
      if (!account?.response.ok) {
        setResult({ ...current, error: "로그인 상태를 확인하지 못했습니다." });
        return;
      }
      if (!account.data.user || account.data.guest !== false) {
        setResult(current);
        return;
      }
      current.viewer = "member";
      if (!account.data.demo) current.memberId = account.data.user.id;
      // 회원이면 늘 공고별 LV를 묻는다. 분류 버전은 공고 문장 답에 있을 때만 붙인다(저장된 LV(RDS) 길에서만 쓴다).
      const version = keywordData?.data.version;
      try {
        const expectedMember = jobId.startsWith("be:")
          ? current.memberId
          : undefined;
        const saved = await read(
          `/api/jobs/my-levels?jobId=${encodeURIComponent(jobId)}${version ? `&version=${encodeURIComponent(version)}` : ""}`,
          expectedMember
            ? { [expectedMemberHeader]: encodeURIComponent(expectedMember) }
            : undefined,
        );
        if (controller.signal.aborted) return;
        if (expectedMember && [401, 403, 412].includes(saved.response.status)) {
          if (attempt.mode !== "read-only") {
            refreshComparison("read-only");
            return;
          }
          current.levelError = memberChangedMessage;
        } else if (
          expectedMember &&
          saved.response.ok &&
          saved.response.headers.get(checkedMemberHeader) !== "1"
        ) {
          current.levelError =
            "현재 회원의 LV를 확인하려면 페이지를 새로고침해 주세요.";
        } else if (saved.response.ok) {
          const data = saved.data as DisplayLevels;
          // 분석 결과(LV_STAT)는 우리 줄 기록으로 계산한 답이라 문장과 맞추지 않고 그대로 둔다. 점수를 낸 줄이 없어도
          // 분석한 회원이라 '미등록'이 아니라 빈 차트와 라벨을 본다. 저장된 LV(RDS)는 지금처럼 문장과 맞는 행만 둔다.
          if (data.source === "LV_STAT") {
            if (
              !Array.isArray(data.levels) ||
              !Array.isArray(data.sources) ||
              !data.sources.every(
                (source) => typeof source?.simulated === "boolean",
              )
            )
              throw new Error("Invalid LV sources");
            current.saved = data;
          } else {
            const matching = data.levels.filter((row) =>
              keywords.some(
                (keyword) =>
                  keyword.id === row.keywordId &&
                  keyword.text === row.text &&
                  [...keyword.categoryCodes].sort().join() ===
                    [...row.categoryCodes].sort().join(),
              ),
            );
            if (matching.length) current.saved = { ...data, levels: matching };
          }
        } else {
          // 분석 결과가 없어 RDS 조회로 넘어간 경우와 일시적인 조회 장애를 구분한다.
          const { status } = saved.response;
          const missingStore =
            status === 503 && saved.data?.error === "사용자 LV 저장소 미연결";
          if (!missingStore && !(status === 400 && !version))
            current.levelError = "저장된 LV를 불러오지 못했습니다.";
        }
      } catch {
        current.levelError = "저장된 LV를 불러오지 못했습니다.";
      }
      if (controller.signal.aborted) return;
      const [career, growth] = await Promise.allSettled([
        read("/api/career"),
        read("/api/growth"),
      ]);
      if (controller.signal.aborted) return;
      if (
        career.status !== "fulfilled" ||
        !career.value.response.ok ||
        !career.value.data.workspace
      ) {
        setResult({ ...current, error: "내 분석 자료를 불러오지 못했습니다." });
        return;
      }
      const workspace = career.value.data.workspace as Workspace;
      const reviews: SkillReview[] =
        growth.status === "fulfilled" && growth.value.response.ok
          ? (growth.value.data.growth?.reviews ?? [])
          : [];
      current.sourceCount =
        current.saved?.sources.length || workspace.runs.length;
      current.hasDocumentAnalysis = workspace.runs.some(
        (run) =>
          !run.simulated &&
          workspace.documents.some(
            ({ id }) => run.sourceId === "document:" + id,
          ),
      );
      current.rows = connectJobEvidence(
        keywords,
        currentFindings(workspace),
        reviews,
      );
      if (current.saved)
        current.rows = current.rows.map((row) => {
          const saved = current.saved!.levels.find(
            (level) => level.keywordId === row.id,
          );
          return saved ? { ...row, myLevel: saved.score, assessed: true } : row;
        });
      setResult(current);
    })().catch(() => {
      if (!controller.signal.aborted)
        setResult({
          jobId,
          viewer: "visitor",
          keywords: [],
          rows: [],
          sourceCount: 0,
          error: "역량 비교 정보를 불러오지 못했습니다.",
        });
    });
    return () => {
      controller.abort();
      window.removeEventListener("career:account", refresh);
      window.removeEventListener("focus", refresh);
    };
  }, [jobId, attempt, refreshComparison]);
  const current = result?.jobId === jobId ? result : null;
  const checkingDetail =
    focusReadyFor?.jobId === jobId && focusReadyFor.attempt === attempt;
  // 분석 결과로 계산한 답(LV_STAT)은 공고 문장과 관계없이 우리 줄 기록에서 나온다. 그래서 공고 문장 키워드를 읽지 못했거나
  // 분류된 문장이 없다는 줄은 보이지 않는다.
  const fromAnalysis = current?.saved?.source === "LV_STAT";
  const realPosting =
    !current?.exampleKeywords &&
    !job.dummy &&
    !params.has("demo") &&
    evidenceJobId(params.getAll("job")) === jobId;
  const hasRadarEvidence = Boolean(
    realPosting &&
    fromAnalysis &&
    current.saved?.sources.length &&
    current.saved.sources.every((source) => !source.simulated),
  );
  const needsCodeAnalysis =
    realPosting &&
    current?.memberId &&
    current.focus?.length &&
    current.hasDocumentAnalysis &&
    !fromAnalysis &&
    !current.levelError &&
    !current.saved?.sources.some((source) => source.simulated);
  const detailJobId =
    hasRadarEvidence && current?.memberId && current.focus?.length
      ? jobId
      : undefined;
  const detail = usePostingDetail(detailJobId, {
    criteria: current?.focus,
    memberId: current?.memberId,
    admissionMode: attempt.mode,
    refreshComparison,
  });
  const completed =
    detailJobId && detail.state.status === "complete"
      ? detail.state.items
      : undefined;
  const bars = (current?.focus ?? []).map(
    ({ seq, focus, criterion, reason, companyQuote, postingQuote }) => {
      const item = completed?.find((row) => row.seq === seq);
      return {
        seq,
        focus,
        criterion,
        reason,
        companyQuote,
        postingQuote,
        score: item?.score,
      };
    },
  );
  const highlighted = postingHighlight(job, current?.keywords ?? []);
  const requiredCategories = skillCategories
    .filter(({ code }) =>
      current?.keywords.some(({ categoryCodes }) =>
        categoryCodes.includes(code),
      ),
    )
    .map(({ code }) => code);
  const retry = () => refreshComparison("recheck");
  const detailReadError = current?.focusError
    ? "세부 역량을 불러오지 못했어요."
    : realPosting && current?.memberId && current.focus?.length
      ? current.levelError
      : undefined;
  const evaluationProgress =
    detailJobId &&
    !detailReadError &&
    (detail.state.status === "loading" ||
      detail.state.status === "queued" ||
      detail.state.status === "running")
      ? detail.state.message
      : undefined;
  return (
    <section
      id="job-personal-comparison"
      className="personal-job-comparison"
      aria-label="역량 분석"
    >
      {!current ? (
        checkingDetail ? (
          <PostingCompetencies
            radar={
              <div className="posting-competency-heading">
                <h3>공고별 LV 비교</h3>
              </div>
            }
            items={[]}
            evaluationProgress="평가 상태를 확인하고 있어요."
          />
        ) : (
          <LoadingSpinner inline />
        )
      ) : (
        <>
          <PostingCompetencies
            key={`${jobId}:${current.memberId ?? "visitor"}`}
            radarEvidenceJobId={hasRadarEvidence ? jobId : undefined}
            radar={
              current.saved ? (
                <SavedLevelRadar
                  levels={current.saved.levels}
                  labels={current.saved.axes ? undefined : current.saved.labels}
                  axes={current.saved.axes}
                  reference={current.saved.reference}
                  acceptedReference={current.saved.acceptedReference}
                  highlighted={highlighted}
                  hints={
                    current.saved.mapping?.status === "not_mapped_yet"
                      ? [notMappedYet]
                      : undefined
                  }
                />
              ) : current.sourceCount > 0 && current.rows.length > 0 ? (
                <EvidenceRadar rows={current.rows} highlighted={highlighted} />
              ) : (
                <SavedLevelRadar
                  levels={[]}
                  highlighted={highlighted}
                  pendingCategories={
                    requiredCategories.length
                      ? requiredCategories
                      : (job.skillCategories ?? [])
                  }
                />
              )
            }
            items={
              detailJobId && detail.state.status === "no_criteria" ? [] : bars
            }
            scoredItems={completed}
            evaluationProgress={evaluationProgress}
            evaluationStatus={
              detailReadError ? (
                <div className="posting-detail-status">
                  <p role="status">{detailReadError}</p>
                  <button type="button" onClick={retry}>
                    다시 확인
                  </button>
                </div>
              ) : needsCodeAnalysis ? (
                <p className="posting-detail-status" role="status">
                  세부 역량을 평가하려면 GitHub 코드 분석이 필요해요.
                </p>
              ) : detailJobId &&
                !evaluationProgress &&
                detail.state.status !== "complete" &&
                detail.state.status !== "no_criteria" ? (
                <div className="posting-detail-status">
                  <p role="status">{detail.state.message}</p>
                  {detail.state.retryable && (
                    <button type="button" onClick={() => detail.run("retry")}>
                      평가 다시 시도
                    </button>
                  )}
                  {detail.state.status === "absent" && (
                    <button type="button" onClick={() => detail.run("start")}>
                      평가 시작
                    </button>
                  )}
                  {(detail.state.status === "error" ||
                    detail.state.status === "changed" ||
                    detail.state.status === "unavailable") && (
                    <button type="button" onClick={retry}>
                      다시 확인
                    </button>
                  )}
                </div>
              ) : undefined
            }
          />
          {current.error ? (
            <div className="personal-comparison-message" role="alert">
              <p>{current.error}</p>
              <button onClick={retry}>다시 확인</button>
            </div>
          ) : current.viewer === "visitor" ? (
            <div className="personal-comparison-message">
              <h3>개인 역량 분석</h3>
              <p>
                로그인 후 GitHub, PDF 자료로 공고별 역량을 확인할 수 있습니다.
              </p>
              <Link href={loginUrl}>로그인, 회원가입</Link>
            </div>
          ) : !current.sourceCount && !current.levelError ? (
            <div className="personal-comparison-message">
              <h3>분석 자료 미등록</h3>
              <p>GitHub 링크 또는 PDF 이력서를 등록해 주세요.</p>
              <Link href="/analysis">자료 등록, 분석</Link>
            </div>
          ) : null}
          {current.keywordError && !fromAnalysis && (
            <p className="personal-comparison-note" role="status">
              {current.keywordError} <button onClick={retry}>다시 확인</button>
            </p>
          )}
          {current.levelError && detailReadError !== current.levelError && (
            <p className="personal-comparison-note" role="status">
              {current.levelError} <button onClick={retry}>다시 확인</button>
            </p>
          )}
          {!current.keywordError &&
            !fromAnalysis &&
            current.viewer === "member" &&
            current.sourceCount > 0 &&
            !current.keywords.length && (
              <p className="personal-comparison-note">
                이 공고의 분류된 역량 정보가 아직 없습니다.
              </p>
            )}
        </>
      )}
    </section>
  );
}
