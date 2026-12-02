"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Check, LoaderCircle, X } from "lucide-react";
import { GithubLvAnalysis } from "./github-lv-analysis";

type Source = {
  id: string;
  file: File;
  state: "ready" | "running" | "done" | "failed";
  error?: string;
};

export function AnalysisFlow() {
  return (
    <div className="analysis-flow">
      <GithubLvAnalysis />
      <PdfRegistration />
    </div>
  );
}

function PdfRegistration() {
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
  const [complete, setComplete] = useState(false);
  const lock = useRef(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const done = sources.filter((source) => source.state === "done").length;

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
      if (succeeded === sources.length) {
        setComplete(true);
        requestAnimationFrame(() => heading.current?.focus());
      } else
        setError(
          "일부 PDF를 등록하지 못했어요. 오류를 확인하고 다시 시도해 주세요. 완료된 자료는 다시 보내지 않아요.",
        );
    } catch (failure) {
      setError(
        failure instanceof Error ? failure.message : "연결을 확인해 주세요.",
      );
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }

  if (complete) {
    return (
      <section className="analysis-complete">
        <h2 ref={heading} tabIndex={-1}>
          PDF 등록 완료
        </h2>
        <div className="analysis-complete-summary">
          <span>PDF {done}개를 등록했어요.</span>
        </div>
        <button
          type="button"
          className="analysis-text-button"
          onClick={() => {
            setComplete(false);
            setSources([]);
          }}
        >
          PDF 더 등록하기
        </button>
        <nav className="analysis-complete-actions" aria-label="등록 완료 메뉴">
          <Link className="analysis-primary analysis-home-link" href="/">
            홈
          </Link>
          <Link className="analysis-primary" href="/jobs">
            채용 공고 바로가기
          </Link>
        </nav>
      </section>
    );
  }

  return (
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
            채용 공고는 로그인 없이 볼 수 있어요. 내 자료를 분석하려면 로그인해
            주세요.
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
      <div className="analysis-progress" role="status">
        {busy && `${sources.length}개 중 ${done}개 등록 완료`}
      </div>
      <button
        className="analysis-primary"
        disabled={!sources.length || busy || access !== "member"}
        onClick={() => void registerPdfs()}
      >
        {busy ? (
          <>
            <LoaderCircle
              className="analysis-spinner"
              size={19}
              aria-hidden="true"
            />
            등록 중이에요
          </>
        ) : (
          <>
            {sources.some((source) => source.state === "failed")
              ? "실패한 PDF 다시 등록하기"
              : "PDF 등록하기"}
          </>
        )}
      </button>
    </section>
  );
}
