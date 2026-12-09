"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Check, CircleAlert, LoaderCircle, X } from "lucide-react";
import { signInUrl } from "@/lib/login-destination";
import {
  GithubLvAnalysis,
  GithubLvRemoveControl,
  GithubLvResult,
  useGithubLvAnalysis,
} from "./github-lv-analysis";
import { GithubAnalysisProgress } from "./github-analysis-progress";
import { MemberEvidence } from "./member-evidence";

type Source = {
  id: string;
  file: File;
  state: "ready" | "running" | "done" | "failed";
  error?: string;
};

export function AnalysisFlow({
  preferSavedResult = false,
  savedPdfCount = 0,
}: {
  preferSavedResult?: boolean;
  savedPdfCount?: number;
}) {
  const view = useSearchParams().get("view");
  const github = useGithubLvAnalysis();
  const [access, setAccess] = useState<"checking" | "member" | "visitor">(
    "checking",
  );
  useEffect(() => {
    let active = true;
    fetch("/api/account", { cache: "no-store" })
      .then(async (response) => {
        const account = await response.json();
        if (active)
          setAccess(
            response.ok && account.user && account.guest === false
              ? "member"
              : "visitor",
          );
      })
      .catch(() => {
        if (active) setAccess("visitor");
      });
    return () => {
      active = false;
    };
  }, []);
  const [sources, setSources] = useState<Source[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const done = sources.filter((source) => source.state === "done").length;
  const completedPdfs = done || savedPdfCount;
  const checkingSavedAnalysis =
    preferSavedResult &&
    view !== "progress" &&
    (access === "checking" || (access === "member" && github.checking));
  const progressView =
    view === "progress" ||
    checkingSavedAnalysis ||
    (preferSavedResult &&
      access === "member" &&
      sources.length === 0 &&
      (github.busy ||
        github.result !== null ||
        github.failedJob !== null ||
        savedPdfCount > 0));

  useEffect(() => {
    if (progressView && !checkingSavedAnalysis) heading.current?.focus();
  }, [progressView, checkingSavedAnalysis]);

  function openView(nextView: "progress" | null) {
    // Keep selected File objects and the GitHub polling state across the view change.
    const destination = new URL(window.location.href);
    if (destination.searchParams.get("view") === nextView) return;
    if (nextView) destination.searchParams.set("view", nextView);
    else destination.searchParams.delete("view");
    window.history.pushState(null, "", destination);
  }

  function addFiles(files: FileList | null) {
    if (!files) return;
    const added: Source[] = [];
    const errors: string[] = [];
    for (const file of Array.from(files)) {
      if (
        !/\.pdf$/i.test(file.name) ||
        (file.type &&
          !["application/pdf", "application/octet-stream"].includes(file.type))
      ) {
        errors.push(`${file.name}: PDF 파일만 추가할 수 있어요.`);
      } else if (file.size === 0 || file.size > 10_000_000) {
        errors.push(
          `${file.name}: 비어 있지 않은 10MB 이하 파일을 선택해 주세요.`,
        );
      } else if (
        [...sources, ...added].some(
          (source) =>
            source.file.name === file.name &&
            source.file.size === file.size &&
            source.file.lastModified === file.lastModified,
        )
      ) {
        errors.push(`${file.name}: 이미 추가한 파일이에요.`);
      } else {
        added.push({
          id: crypto.randomUUID(),
          file,
          state: "ready",
        });
      }
    }
    setSources((items) => [...items, ...added]);
    setError(errors.join(" "));
  }

  async function registerPdfs() {
    if (lock.current || !sources.length || access !== "member") return;
    lock.current = true;
    setBusy(true);
    setError("");
    let succeeded = sources.filter((source) => source.state === "done").length;
    try {
      const accountResponse = await fetch("/api/account", {
        cache: "no-store",
      });
      const account = await accountResponse.json();
      if (!accountResponse.ok || !account.user || account.guest !== false) {
        setAccess("visitor");
        throw new Error("로그인 후 PDF를 등록해 주세요.");
      }
      const session = await fetch("/api/career");
      if (!session.ok)
        throw new Error("분석 공간을 열지 못했어요. 다시 시도해 주세요.");
      for (const source of sources.filter((item) => item.state !== "done")) {
        setSources((items) =>
          items.map((item) =>
            item.id === source.id
              ? { ...item, state: "running", error: undefined }
              : item,
          ),
        );
        try {
          const body = new FormData();
          body.set("file", source.file);
          body.set("source", "cv");
          const response = await fetch("/api/documents", {
            method: "POST",
            body,
          });
          const data = await response.json();
          if (!response.ok || !data.workspace)
            throw new Error(data.error || "PDF를 등록하지 못했어요.");
          succeeded++;
          setSources((items) =>
            items.map((item) =>
              item.id === source.id ? { ...item, state: "done" } : item,
            ),
          );
        } catch (failure) {
          setSources((items) =>
            items.map((item) =>
              item.id === source.id
                ? {
                    ...item,
                    state: "failed",
                    error:
                      failure instanceof Error
                        ? failure.message
                        : "다시 시도해 주세요.",
                  }
                : item,
            ),
          );
        }
      }
      if (succeeded < sources.length)
        setError("일부 PDF를 처리하지 못했어요. 파일별 오류를 확인해 주세요.");
    } catch (failure) {
      setError(
        failure instanceof Error ? failure.message : "연결을 확인해 주세요.",
      );
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }

  if (progressView) {
    const member = access === "member";
    const pdfComplete = completedPdfs > 0 && done === sources.length;
    const working =
      checkingSavedAnalysis ||
      access === "checking" ||
      (member &&
        (busy || github.busy || (github.checking && sources.length === 0)));
    const showGithubSteps = working && member && github.busy;
    const githubResult = !working && member ? github.result : null;
    const pdfFailed = sources.filter((source) => source.state === "failed");
    const githubFailure = member ? github.failedJob : null;
    const githubError = member ? github.runProblem : "";
    const canRetryPdf = member && Boolean(error) && done < sources.length;
    const reported = member && (github.result !== null || pdfComplete);
    const showLogin =
      access === "visitor" ||
      (member && !sources.length && github.signedIn === false);
    const failed =
      !working && !showLogin && Boolean(error || githubFailure || githubError);
    let title = "분석할 자료를 선택해 주세요";
    if (checkingSavedAnalysis) title = "분석 상태 확인 중";
    else if (working) title = "분석 진행 중";
    else if (showLogin) title = "분석 결과를 보려면 로그인해 주세요";
    else if (failed) {
      if (githubFailure && error) title = "분석 실패";
      else if (githubFailure) title = "GitHub 분석 실패";
      else if (error) title = "PDF 분석 실패";
      else title = "분석 상태를 확인할 수 없어요";
    } else if (reported) title = "분석 결과";

    return (
      <section
        className={`analysis-flow analysis-run-view${working ? " is-running" : failed ? " is-failed" : ""}${showGithubSteps ? " has-github-steps" : ""}${githubResult ? " has-evidence" : ""}`}
        aria-labelledby="analysis-run-title"
      >
        <header className="analysis-run-heading">
          {working && !showGithubSteps && (
            <span className="analysis-run-indicator" aria-hidden="true">
              <LoaderCircle className="analysis-spinner" size={44} />
            </span>
          )}
          {failed && (
            <span className="analysis-run-indicator" aria-hidden="true">
              <CircleAlert size={40} />
            </span>
          )}
          <h2
            id="analysis-run-title"
            ref={heading}
            tabIndex={-1}
            className={showGithubSteps ? "sr-only" : undefined}
          >
            {title}
          </h2>
        </header>
        {showGithubSteps && (
          <GithubAnalysisProgress input={github.progressInput} />
        )}
        {working && (!showGithubSteps || busy || done > 0) && (
          <div role="status" className="analysis-run-status">
            {access === "checking" && <p>로그인 상태 확인 중</p>}
            {!showGithubSteps && member && github.result && (
              <p>
                <strong>GitHub</strong>
                <span>분석 완료</span>
              </p>
            )}
            {(busy || done > 0) && (
              <p>
                <strong>PDF</strong>
                <span>
                  {sources.length}개 중 {done}개 처리 완료
                </span>
              </p>
            )}
            {member &&
              !checkingSavedAnalysis &&
              !github.busy &&
              !github.result &&
              !busy &&
              done === 0 && <p>분석 상태 확인 중</p>}
          </div>
        )}
        {!failed && error && (
          <p className="analysis-error" role="alert">
            {error}
          </p>
        )}
        {!failed && (githubError || githubFailure?.error) && (
          <p className="analysis-error" role="alert">
            {githubError || githubFailure?.error}
          </p>
        )}
        {failed && (
          <div className="analysis-run-failure" role="alert">
            <h3>실패 사유</h3>
            {githubFailure && (
              <p>{githubFailure.error || "GitHub 분석을 완료하지 못했어요."}</p>
            )}
            {githubError && githubError !== githubFailure?.error && (
              <p>{githubError}</p>
            )}
            {error && <p>{error}</p>}
            {pdfFailed.length > 0 && (
              <ul className="analysis-run-errors">
                {pdfFailed.map((source) => (
                  <li key={source.id}>
                    <strong>{source.file.name}</strong>
                    <span>{source.error}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
        {!working && member && (
          <>
            {githubResult && (
              <>
                <GithubLvResult
                  profile={githubResult}
                  previous={github.previousResult}
                  showLinks={false}
                />
                <MemberEvidence key={githubResult.jobId} embedded />
              </>
            )}
            {completedPdfs > 0 && (
              <div className="analysis-run-pdf">
                <h3>{pdfComplete ? "PDF 분석 완료" : "처리된 PDF"}</h3>
                <p>이력서 {completedPdfs}개를 처리했어요.</p>
              </div>
            )}
          </>
        )}
        {!working && (
          <div className="analysis-run-actions">
            {reported && !failed && !showLogin ? (
              <Link className="analysis-primary analysis-home-link" href="/">
                홈 화면 가기
              </Link>
            ) : preferSavedResult ? (
              <Link
                className="analysis-primary analysis-home-link"
                href="/analysis"
              >
                자료 입력으로
              </Link>
            ) : (
              <button
                type="button"
                className="analysis-primary analysis-home-link"
                onClick={() => openView(null)}
              >
                자료 입력으로
              </button>
            )}
            {failed && githubFailure && (
              <button
                type="button"
                className="analysis-primary"
                disabled={github.removing}
                onClick={() =>
                  void github.send(`https://github.com/${githubFailure.login}`)
                }
              >
                GitHub 다시 분석
              </button>
            )}
            {failed && canRetryPdf && (
              <button
                type="button"
                className="analysis-primary"
                onClick={() => void registerPdfs()}
              >
                실패한 PDF 다시 분석
              </button>
            )}
            {(reported || (member && done > 0)) && (
              <Link className="analysis-primary" href="/jobs">
                채용 공고 바로가기
              </Link>
            )}
            {showLogin && (
              <Link
                className="analysis-primary"
                href={signInUrl("/analysis?view=progress")}
              >
                로그인
              </Link>
            )}
          </div>
        )}
        {!working && member && (
          <GithubLvRemoveControl
            analysis={github}
            onRemoved={() => {
              if (!sources.length && !savedPdfCount) openView(null);
            }}
          />
        )}
      </section>
    );
  }

  return (
    <div className="analysis-flow">
      <GithubLvAnalysis analysis={github} />
      <section aria-labelledby="pdf-registration-title" aria-busy={busy}>
        <h2 id="pdf-registration-title">PDF 이력서 등록</h2>
        <aside
          className="analysis-template"
          aria-labelledby="resume-template-title"
        >
          <div>
            <h3 id="resume-template-title">Career 이력서 양식</h3>
            <p>Word 양식에 작성한 뒤 PDF로 저장해 업로드하세요.</p>
            <div className="analysis-template-links">
              <a href="/downloads/career-resume-template.docx" download>
                Career 이력서 양식 다운로드, Word
              </a>
              <a href="/downloads/career-resume-template.pdf" download>
                PDF 양식 받기
              </a>
            </div>
            <small>양식은 로그인 없이도 받을 수 있어요.</small>
          </div>
        </aside>
        {access === "checking" && (
          <p role="status" className="analysis-login-note">
            로그인 상태를 확인하고 있어요.
          </p>
        )}
        {access === "visitor" && (
          <aside className="analysis-login-note">
            <h3>회원 전용 분석</h3>
            <p>
              채용 공고는 로그인 없이 볼 수 있어요. 내 자료를 분석하려면
              로그인해 주세요.
            </p>
            <Link href="/sign-in">로그인, 회원가입</Link>
          </aside>
        )}
        <fieldset
          className="analysis-inputs"
          disabled={busy || access !== "member"}
        >
          <legend className="sr-only">PDF 이력서 선택</legend>
          <div className="analysis-source-block">
            <label className="analysis-file-picker">
              <input
                type="file"
                accept=".pdf,application/pdf"
                multiple
                aria-label="PDF 이력서 추가"
                onChange={(event) => {
                  addFiles(event.target.files);
                  event.target.value = "";
                }}
              />
              <strong>PDF 파일 추가</strong>
              <span>여러 파일 선택 가능, 파일당 10MB 이하</span>
            </label>
          </div>
        </fieldset>
        <div className="analysis-selected-heading">
          <h3>
            추가한 PDF <span>{sources.length}</span>
          </h3>
        </div>
        {sources.length ? (
          <ul className="analysis-source-list">
            {sources.map((source) => (
              <li key={source.id}>
                <span className="analysis-source-kind">PDF</span>
                <div>
                  <strong>{source.file.name}</strong>
                  <small>
                    {source.state === "done"
                      ? "등록 완료"
                      : source.state === "running"
                        ? "등록 중…"
                        : source.error ||
                          `${(source.file.size / 1_000_000).toFixed(1)}MB`}
                  </small>
                </div>
                {source.state === "done" ? (
                  <Check size={18} aria-label="완료" />
                ) : source.state === "running" ? (
                  <LoaderCircle
                    className="analysis-spinner"
                    size={18}
                    aria-label="처리 중"
                  />
                ) : (
                  <button
                    disabled={busy}
                    aria-label={`${source.file.name} 제거`}
                    onClick={() =>
                      setSources((items) =>
                        items.filter((item) => item.id !== source.id),
                      )
                    }
                  >
                    <X size={18} />
                  </button>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <p className="analysis-empty">선택한 PDF가 없습니다.</p>
        )}
        {error && (
          <p className="analysis-error" role="alert">
            {error}
          </p>
        )}
      </section>
      <button
        type="button"
        className="analysis-primary analysis-start"
        aria-describedby="analysis-source-note"
        disabled={
          (!sources.length && !github.registered && !github.failedJob) ||
          github.removing ||
          access !== "member"
        }
        onClick={() => {
          openView("progress");
          if (done < sources.length) void registerPdfs();
          else setError("");
        }}
      >
        {!sources.length && github.failedJob ? "실패 내용 보기" : "분석 시작"}
      </button>
      <p className="analysis-bottom-note" id="analysis-source-note">
        GitHub와 PDF 중 하나만 있어도 분석할 수 있어요.
      </p>
    </div>
  );
}
