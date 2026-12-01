import { visibleSkillCategories } from "@/lib/skill-categories";
import type { LvEvidenceItem, LvMemberEvidence } from "@/types/lv-evidence";
import type { LvCategoryCode } from "@/types/lv-stat";
import type { AnalysisRun } from "@/types/workspace";

type ReportFinding = {
  project: string;
  document: string;
  location: string;
  method: string;
  result: string;
  kind: "GitHub" | "PDF";
};

export type DemoReportItem = LvEvidenceItem & { findings?: ReportFinding[] };
export const demoBasicLevels: Record<LvCategoryCode, number> = {
  L: 3.4,
  B: 4.2,
  D: 3.8,
  E: 2.1,
  O: 3.1,
  F: 2.6,
  A: 1.8,
};

const demoAnalyzedAt = "2026-12-01T01:00:00Z";
const reservationRepository = "portfolio/reservation-api";

export const demoProjectRuns: AnalysisRun[] = [
  {
    id: "example-reservation",
    title: reservationRepository,
    at: demoAnalyzedAt,
    simulated: true,
    projects: [
      {
        title: reservationRepository,
        description:
          "소규모 매장의 온라인 예약을 관리하는 웹 서비스. 매장 운영자는 예약 가능 시간대를 설정하고 고객은 빈 시간을 조회해 예약하거나 취소할 수 있어요.",
        role: "백엔드 API 개발과 통합 테스트",
        tasks: [
          "예약 가능 시간 조회와 예약 생성·취소 API 구현",
          "동일 요청이 재전송되면 기존 예약을 반환해 중복 생성을 방지",
          "일반 회원의 관리자 전용 경로 접근이 차단되는지 통합 테스트",
        ],
        source: "github",
        findingIds: ["demo-reservations", "demo-roles"],
      },
    ],
    findings: [
      {
        id: "demo-reservations",
        skill: "REST API 설계",
        type: "implementation",
        title: "src/api/reservations.ts",
        quote:
          "매장 ID와 예약 시간을 검증하고, 같은 요청 키로 다시 접수되면 새 예약을 만들지 않고 기존 예약 ID를 반환해요.",
        url: "",
        detectedAt: demoAnalyzedAt,
        assessment: {
          reason:
            "필수 입력 검증과 네트워크 재시도에 대비한 중복 생성 방지 로직을 확인했어요.",
          points: 2.7,
          maxPoints: 3,
        },
      },
      {
        id: "demo-roles",
        skill: "인증과 접근 권한",
        type: "implementation",
        title: "tests/auth/roles.test.ts",
        quote:
          "일반 회원의 관리자 경로 접근이 403으로 차단되는지 테스트했어요.",
        url: "",
        detectedAt: demoAnalyzedAt,
        assessment: {
          reason: "권한별 실패 응답을 테스트로 검증한 점을 반영했어요.",
          points: 1.4,
          maxPoints: 2,
        },
      },
    ],
  },
  {
    id: "example-classifier",
    title: "프로젝트 포트폴리오.pdf",
    at: demoAnalyzedAt,
    simulated: true,
    projects: [
      {
        title: "예약 문의 분류 실습",
        description: "예약 변경과 취소 문의를 분류하는 모델을 검증한 프로젝트",
        role: "분류 모델 검증과 오분류 분석",
        source: "pdf",
        findingIds: ["demo-classification"],
      },
    ],
    findings: [
      {
        id: "demo-classification",
        skill: "AI 기능 적용",
        type: "career",
        title: "프로젝트 포트폴리오.pdf",
        sourcePage: 4,
        quote: "문의 유형별 예측 결과를 비교하고 오분류 사례를 기록했어요.",
        url: "",
        detectedAt: demoAnalyzedAt,
        assessment: {
          reason:
            "예측 결과를 비교했지만 개선 후 재검증 내용이 없어 1.8점을 반영했어요.",
          points: 1.8,
          maxPoints: 3,
        },
      },
    ],
  },
];

function git(
  location: string,
  method: string,
  result: string,
  repository = reservationRepository,
): ReportFinding {
  return {
    kind: "GitHub",
    project: repository,
    document: repository,
    location,
    method,
    result,
  };
}

function metric(
  id: string,
  label: string,
  value: number,
  unit: string,
  explanation: string,
  findings: ReportFinding[],
): DemoReportItem {
  return {
    id,
    label,
    value,
    unit,
    level: null,
    included: true,
    explanation,
    sources: [],
    sourceNote: "",
    details: [],
    findings,
  };
}

const items: Record<LvCategoryCode, DemoReportItem[]> = {
  L: [
    metric(
      "typing",
      "자료형과 오류 처리",
      3.4,
      "점",
      "자료형 정의와 검증 결과를 함께 확인했습니다.",
      [
        git(
          "src/domain/reservation.ts",
          "예약 상태 타입과 변환 함수 확인",
          "대기·확정·취소 상태를 타입으로 제한하고 잘못된 상태 전이를 차단했습니다.",
        ),
        git(
          "tests/domain/reservation.test.ts",
          "상태 전이 테스트 확인",
          "이미 취소된 예약을 다시 확정할 때 오류를 반환하는 사례를 검증했습니다.",
        ),
      ],
    ),
  ],
  B: [
    metric(
      "api",
      "API 설계와 검증",
      4.5,
      "점",
      "API 구현 2.7점과 실패 경로 검증 1.8점을 합산해 4.5점으로 반영했습니다.",
      [
        git(
          "src/api/reservations.ts",
          "예약 API의 입력 검증과 오류 응답 확인",
          "예약 생성 요청의 매장 ID와 예약 시간을 검증하고, 동일한 요청 키로 다시 접수되면 기존 예약 ID를 반환하도록 구현했습니다.",
        ),
        git(
          "tests/api/reservations.test.ts",
          "정상·실패 응답을 검증하는 통합 테스트 확인",
          "정상 예약, 필수 값 누락, 동일 요청 재전송의 응답을 각각 검증했습니다.",
        ),
        git(
          "src/routes/payments.ts",
          "결제 API의 오류 형식과 재요청 처리 확인",
          "승인 실패의 원인별 상태 코드를 구분하고 이미 처리한 요청에서 중복 결제를 방지했습니다.",
          "portfolio/payment-gateway",
        ),
        git(
          "tests/integration/shipments.test.ts",
          "배송 상태 변경 API의 실패 시나리오 확인",
          "없는 주문에 배송 상태를 등록하거나 완료 상태를 되돌리는 요청을 테스트했습니다.",
          "portfolio/shipment-tracker",
        ),
      ],
    ),
    metric(
      "auth",
      "인증과 접근 권한",
      3.9,
      "점",
      "역할 검사 구현 2.5점과 권한 차단 테스트 1.4점을 합산해 3.9점으로 반영했습니다.",
      [
        git(
          "src/auth/roles.ts",
          "라우트에 연결된 역할 검사 미들웨어 확인",
          "관리자와 일반 회원이 접근할 수 있는 경로를 분리했습니다.",
        ),
        git(
          "tests/auth/roles.test.ts",
          "권한별 요청 결과 테스트 확인",
          "일반 회원이 관리자 경로에 접근하면 403 응답을 받는지 검증했습니다.",
        ),
      ],
    ),
  ],
  D: [
    metric(
      "db",
      "트랜잭션과 데이터 무결성",
      3.8,
      "점",
      "스키마 제약과 중복 예약 차단 동작을 확인했습니다.",
      [
        git(
          "db/migrations/003-reservation.sql",
          "예약 슬롯의 고유 제약 확인",
          "같은 슬롯을 중복 등록하지 못하도록 데이터베이스에 고유 제약을 적용했습니다.",
        ),
        git(
          "tests/db/reservations.test.ts",
          "동시 예약 통합 테스트 확인",
          "같은 슬롯에 동시에 요청했을 때 한 건만 저장되는지 검증했습니다.",
        ),
      ],
    ),
  ],
  E: [
    metric(
      "batch",
      "배치 처리",
      2.1,
      "점",
      "데이터 집계 흐름과 재실행 처리를 확인했습니다.",
      [
        git(
          "pipelines/daily-bookings.py",
          "일별 집계 작업의 입력과 적재 방식 확인",
          "예약 데이터를 날짜별로 집계하고 동일 날짜를 재실행하면 기존 집계를 갱신하도록 구현했습니다.",
        ),
      ],
    ),
  ],
  O: [
    metric(
      "deploy",
      "자동 배포",
      3.1,
      "점",
      "워크플로의 배포 조건과 컨테이너 검증 단계를 확인했습니다.",
      [
        git(
          ".github/workflows/deploy.yml",
          "테스트·이미지 빌드·배포 순서 확인",
          "테스트를 통과한 커밋만 빌드하고 배포 후 상태 응답을 확인하도록 구성했습니다.",
        ),
      ],
    ),
  ],
  F: [
    metric(
      "ui",
      "화면과 API 연동",
      2.6,
      "점",
      "사용자 입력부터 응답까지의 화면 상태를 확인했습니다.",
      [
        git(
          "web/components/reservation-form.tsx",
          "폼 제출과 API 실패 처리 확인",
          "예약 요청 중에는 버튼을 잠그고 오류 응답을 받으면 재시도 안내를 표시했습니다.",
        ),
      ],
    ),
  ],
  A: [
    metric(
      "ai",
      "AI 기능 적용",
      1.8,
      "점",
      "프로젝트 문서에 기록된 입력·출력과 검증 과정을 확인했습니다.",
      [
        {
          kind: "PDF",
          project: "예약 문의 분류 실습",
          document: "프로젝트 포트폴리오.pdf",
          location: "4쪽",
          method: "분류 입력과 결과 비교표 확인",
          result:
            "예약 변경과 취소 문의를 분류한 뒤 오분류 사례를 따로 기록했습니다.",
        },
      ],
    ),
  ],
};

export const demoMemberEvidence: LvMemberEvidence = {
  analyzedAt: demoAnalyzedAt,
  repositoriesAnalyzed: 20,
  categories: visibleSkillCategories.map(({ code, name }) => {
    const key = code as LvCategoryCode;
    return {
      code: key,
      name,
      lv: demoBasicLevels[key],
      status: "available",
      summary:
        key === "B"
          ? "API 설계와 검증 4.5점, 인증과 접근 권한 3.9점의 평균입니다."
          : "선택한 측정 항목의 점수를 LV에 반영했습니다.",
      items: items[key],
    };
  }),
};
