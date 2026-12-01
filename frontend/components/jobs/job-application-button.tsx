"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { signInUrl } from "@/lib/login-destination";

export function JobApplicationButton({
  jobId,
  closed,
}: {
  jobId: string;
  closed: boolean;
}) {
  const router = useRouter();
  const [checking, setChecking] = useState(!closed);
  const [applied, setApplied] = useState(false);
  const [closedOnServer, setClosedOnServer] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const isClosed = closed || closedOnServer;

  useEffect(() => {
    if (isClosed) return;
    const controller = new AbortController();
    fetch(`/api/job-applications?jobId=${encodeURIComponent(jobId)}`, {
      signal: controller.signal,
    })
      .then(async (response) => {
        if (response.ok) {
          const data = await response.json();
          if (!controller.signal.aborted) setApplied(data.applied === true);
        }
      })
      .catch(() => undefined)
      .finally(() => {
        if (!controller.signal.aborted) setChecking(false);
      });
    return () => controller.abort();
  }, [isClosed, jobId]);

  async function apply() {
    if (isClosed || checking || applied || saving) return;
    setSaving(true);
    setError("");
    try {
      const response = await fetch("/api/job-applications", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ jobId }),
      });
      if (response.status === 401) {
        router.push(
          signInUrl(window.location.pathname + window.location.search),
        );
        return;
      }
      const data = await response.json();
      if (data.closed === true) setClosedOnServer(true);
      else if (response.ok && data.applied === true) setApplied(true);
      else setError(data.error || "지원 기록을 저장하지 못했어요.");
    } catch {
      setError("지원 기록을 저장하지 못했어요. 다시 시도해 주세요.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <button
        type="button"
        className="job-application-button"
        disabled={isClosed || checking || saving || applied}
        onClick={() => void apply()}
      >
        {isClosed
          ? "마감"
          : applied
            ? "지원 완료"
            : saving
              ? "저장 중"
              : "지원하기"}
      </button>
      {error && (
        <p className="job-application-error" role="alert">
          {error}
        </p>
      )}
    </>
  );
}
