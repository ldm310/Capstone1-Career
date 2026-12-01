BEGIN;

CREATE TABLE IF NOT EXISTS public.career_job_application (
  namespace TEXT NOT NULL,
  subject_id TEXT NOT NULL,
  job_id TEXT NOT NULL,
  title TEXT NOT NULL,
  company TEXT NOT NULL,
  closes_at TIMESTAMPTZ,
  applied_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  is_accepted BOOLEAN,
  PRIMARY KEY (namespace, subject_id, job_id),
  FOREIGN KEY (namespace, subject_id)
    REFERENCES public.career_account (namespace, subject_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS career_job_application_applied_idx
  ON public.career_job_application (namespace, subject_id, applied_at DESC);

COMMENT ON TABLE public.career_job_application IS
  '회원별 공고 지원 기록. 공고가 마감되어도 저장 당시 제목과 회사명으로 지원 이력을 보존한다.';
COMMENT ON COLUMN public.career_job_application.is_accepted IS
  '합격 여부: NULL은 미정, TRUE는 합격, FALSE는 불합격.';

COMMIT;
