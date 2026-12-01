import type { PublicJob } from "@/types/public-job";
import type { LvCategoryCode } from "@/types/lv-stat";

type EvidenceSource = {
  kind: "GitHub" | "PDF";
  project: string;
  document: string;
};

export type DemoLvEvidence = EvidenceSource & {
  location: string;
  criterion: string;
  observation: string;
  points: number;
  maxPoints: number;
};

export type DemoPostingAxis = {
  label: string;
  requirement: string;
  evidence: DemoLvEvidence[];
};

export type DemoPostingBenchmark = {
  kind: "successful" | "competitors";
  count: number;
  overviewLevels: Readonly<Record<LvCategoryCode, number>>;
  levels: Readonly<Partial<Record<string, number>>>;
};

export function demoAxisLevel(axis: DemoPostingAxis) {
  const total = axis.evidence.reduce((sum, item) => sum + item.points, 0);
  return Math.round(total * 10) / 10;
}

export const demoOverviewLevels: Readonly<Record<LvCategoryCode, number>> = {
  L: 3.4,
  B: 4.2,
  D: 3.8,
  E: 2.1,
  O: 3.1,
  F: 2.6,
  A: 1.8,
};

export function demoPostingScore(axes: readonly DemoPostingAxis[]) {
  const total = axes.reduce((sum, axis) => sum + demoAxisLevel(axis), 0);
  const max = axes.length * 5;
  const score = Math.round((total / max) * 100);
  return { total, max, score };
}

const serviceRepo: EvidenceSource = {
  kind: "GitHub",
  project: "예약 서비스 API",
  document: "portfolio/reservation-api",
};
const servicePdf: EvidenceSource = {
  kind: "PDF",
  project: "예약 서비스 API",
  document: "이력서.pdf",
};
const settlementRepo: EvidenceSource = {
  kind: "GitHub",
  project: "가맹점 정산 자동화",
  document: "portfolio/settlement-worker",
};
const settlementPdf: EvidenceSource = {
  kind: "PDF",
  project: "가맹점 정산 자동화",
  document: "프로젝트 포트폴리오.pdf",
};

function evidence(
  source: EvidenceSource,
  location: string,
  criterion: string,
  observation: string,
  points: number,
  maxPoints: number,
): DemoLvEvidence {
  return { ...source, location, criterion, observation, points, maxPoints };
}

function example(
  job: Pick<PublicJob, "id" | "title" | "company">,
  work: string[],
  axes: DemoPostingAxis[],
  benchmarks: DemoPostingBenchmark[],
) {
  const posting: PublicJob = {
    ...job,
    category: "backend",
    location: "서울",
    employment: "정규직",
    workplace: null,
    postedAt: null,
    experience: ["any"],
    url: "",
    dummy: true,
    posting: [
      { title: "주요 업무", items: work },
      { title: "자격요건", items: axes.map((axis) => axis.requirement) },
    ],
  };
  return { job: posting, axes, benchmarks };
}

// Hand-authored examples of posting-level classification. Each axis has a
// requirement in that posting. The LV values are fictional preview values.
export const postingRadarExamples = [
  example(
    {
      id: "radar-demo-service",
      title: "서비스 백엔드 개발자",
      company: "모아클라우드",
    },
    [
      "고객용 API와 계정 서비스를 개발합니다.",
      "트래픽이 많은 기능의 응답 속도와 가용성을 개선합니다.",
    ],
    [
      {
        label: "API 설계",
        requirement: "REST API 설계 및 외부 서비스 연동 경험",
        evidence: [
          evidence(
            serviceRepo,
            "src/api/orders.ts",
            "API 구현",
            "주문 생성·조회와 외부 결제 연동 엔드포인트 구현",
            2.7,
            3,
          ),
          evidence(
            servicePdf,
            "1쪽",
            "연동 검증",
            "결제 타임아웃과 중복 요청을 포함한 통합 테스트 기록",
            1.8,
            2,
          ),
        ],
      },
      {
        label: "인증·권한",
        requirement: "계정 인증과 역할별 접근 권한 구현 경험",
        evidence: [
          evidence(
            serviceRepo,
            "src/auth/roles.ts",
            "권한 설계",
            "관리자와 일반 회원의 접근 범위를 미들웨어에서 분리",
            2.4,
            3,
          ),
          evidence(
            serviceRepo,
            "tests/auth/roles.test.ts",
            "예외 검증",
            "권한 없는 요청이 403을 받는 경로 검증",
            1.1,
            2,
          ),
        ],
      },
      {
        label: "캐시 최적화",
        requirement: "Redis 캐시를 활용한 응답 속도 개선 경험",
        evidence: [
          evidence(
            serviceRepo,
            "src/cache/availability.ts",
            "캐시 적용",
            "예약 가능 시간 조회에 Redis 캐시와 만료 시간 적용",
            2.5,
            3,
          ),
          evidence(
            servicePdf,
            "2쪽",
            "성능 비교",
            "캐시 적용 전후의 조회 응답 시간 비교표",
            1.5,
            2,
          ),
        ],
      },
      {
        label: "트래픽 처리",
        requirement: "요청이 몰리는 구간의 부하를 분산한 경험",
        evidence: [
          evidence(
            serviceRepo,
            "src/queue/reservations.ts",
            "부하 분산",
            "예약 요청을 대기열에 넣고 작업자 수를 제한",
            2.1,
            3,
          ),
          evidence(
            servicePdf,
            "3쪽",
            "부하 검증",
            "동시 요청 테스트에서 대기 시간과 실패 요청을 측정",
            1.4,
            2,
          ),
        ],
      },
      {
        label: "장애 대응",
        requirement: "서비스 장애 원인 분석 및 복구 경험",
        evidence: [
          evidence(
            serviceRepo,
            "docs/runbooks/payment-timeout.md",
            "복구 절차",
            "결제 실패 원인을 로그로 확인하고 재처리하는 절차 작성",
            1.9,
            3,
          ),
          evidence(
            servicePdf,
            "3쪽",
            "복구 확인",
            "실패한 결제 요청을 재시도한 실습 결과 기록",
            1.1,
            2,
          ),
        ],
      },
    ],
    [
      {
        kind: "successful",
        count: 5,
        overviewLevels: {
          L: 3.9,
          B: 4.3,
          D: 3.6,
          E: 2.4,
          O: 3.7,
          F: 2.5,
          A: 2.1,
        },
        levels: {
          "API 설계": 4.2,
          "인증·권한": 4,
          "캐시 최적화": 3.8,
          "트래픽 처리": 4.1,
          "장애 대응": 3.7,
        },
      },
      {
        kind: "competitors",
        count: 16,
        overviewLevels: {
          L: 3.1,
          B: 3.7,
          D: 3.3,
          E: 2.2,
          O: 3.2,
          F: 2.3,
          A: 1.6,
        },
        levels: {
          "API 설계": 3.7,
          "인증·권한": 3.5,
          "캐시 최적화": 3.2,
          "트래픽 처리": 3.3,
          "장애 대응": 3.1,
        },
      },
    ],
  ),
  example(
    {
      id: "radar-demo-settlement",
      title: "정산 백엔드 개발자",
      company: "페이브릿지",
    },
    [
      "가맹점 거래를 집계하고 일별 정산을 처리합니다.",
      "정산 결과를 회계 시스템과 대조하고 차이를 조정합니다.",
    ],
    [
      {
        label: "정산 배치",
        requirement: "정산 배치의 재처리와 중복 방지 경험",
        evidence: [
          evidence(
            settlementRepo,
            "src/jobs/daily-settlement.ts",
            "배치 구현",
            "실패 구간부터 재처리하고 중복 정산을 막는 키 적용",
            2.5,
            3,
          ),
          evidence(
            settlementPdf,
            "1쪽",
            "재실행 검증",
            "작업 중단 후 다시 시작했을 때 정산액이 일치하는 사례",
            1.2,
            2,
          ),
        ],
      },
      {
        label: "회계 시스템 연동",
        requirement: "외부 회계 시스템과 거래 내역을 연동한 경험",
        evidence: [
          evidence(
            settlementRepo,
            "src/integrations/accounting.ts",
            "회계 연동",
            "정산 결과를 회계 전표 형식으로 변환해 전송",
            1.9,
            3,
          ),
          evidence(
            settlementRepo,
            "tests/accounting.test.ts",
            "연동 검증",
            "필수 항목이 누락된 전표의 전송 차단 확인",
            0.9,
            2,
          ),
        ],
      },
      {
        label: "거래 무결성",
        requirement: "동시 거래에서 데이터 정합성을 유지한 경험",
        evidence: [
          evidence(
            settlementRepo,
            "src/ledger/transactions.ts",
            "정합성 보장",
            "잔액과 거래 기록을 동일 트랜잭션에서 갱신",
            2.8,
            3,
          ),
          evidence(
            settlementRepo,
            "tests/ledger/concurrency.test.ts",
            "동시성 검증",
            "같은 거래가 동시에 처리돼도 중복 기록이 생기지 않는지 검증",
            1.5,
            2,
          ),
        ],
      },
      {
        label: "대사·검증",
        requirement: "거래 원장과 정산 결과의 차이를 검증한 경험",
        evidence: [
          evidence(
            settlementRepo,
            "src/reports/reconciliation.ts",
            "대사 구현",
            "원장과 정산액의 차이를 거래 단위로 추출",
            2.1,
            3,
          ),
          evidence(
            settlementPdf,
            "2쪽",
            "차이 원인 확인",
            "수수료와 취소 거래로 생기는 차이의 분류 예시",
            1.1,
            2,
          ),
        ],
      },
    ],
    [
      {
        kind: "competitors",
        count: 12,
        overviewLevels: {
          L: 3.2,
          B: 3.6,
          D: 4.1,
          E: 3.2,
          O: 2.8,
          F: 2.0,
          A: 1.6,
        },
        levels: {
          "정산 배치": 3.4,
          "회계 시스템 연동": 3.3,
          "거래 무결성": 3.9,
          "대사·검증": 3.6,
        },
      },
    ],
  ),
];

export const postingRadarDemoPath = "/jobs?demo=radar";

export function isPostingRadarDemo(mode: string | null) {
  return process.env.NODE_ENV === "development" && mode === "radar";
}

export function postingRadarDemoHref(
  id: string,
  view: "posting" | "stats" = "posting",
) {
  return `${postingRadarDemoPath}&job=${encodeURIComponent(id)}&view=${view}`;
}
