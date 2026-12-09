import { mkdtemp, rm, writeFile } from "node:fs/promises";
import { createRequire, registerHooks } from "node:module";
import { tmpdir } from "node:os";
import path from "node:path";

// 계약 시험 파일(lv-stat-contract.spec.ts·lv-stat-lines-contract.spec.ts)이 같이 쓰는 도우미다.
// 이 파일 이름은 어느 Playwright 설정의 testMatch에도 맞지 않아 시험 파일로 읽히지 않는다.

// lib/server 모듈은 `import "server-only"`로 시작한다. Next 서버 빌드는 이것을 빈 모듈로 바꾸는데
// (next/dist/build/create-compiler-aliases.js), 이 시험은 Next 밖(Node)에서 돌아 같은 빈 모듈로 잇는다.
// 시험 파일 맨 위에서 부르고, 돌려준 함수(되돌리기)를 그 파일의 test.afterAll에 넘긴다.
// 정적 import는 이 함수를 부르기 전에 읽히므로 그런 모듈은 시험 안에서 동적 import로 읽는다.
export function registerServerOnlyHook(): () => void {
  const serverOnly = registerHooks({
    resolve: (specifier, context, nextResolve) =>
      nextResolve(
        specifier === "server-only"
          ? "next/dist/compiled/server-only/empty"
          : specifier,
        context,
      ),
  });
  return () => serverOnly.deregister();
}

// Playwright transforms dynamic imports into CommonJS loaded by Node's ESM
// translator. Its nested require() calls bypass the alias and test stub hooks.
// Use the regular CommonJS loader after the fixtures have installed the hooks.
const requireContract = createRequire(path.resolve("package.json"));

type ContractModules = {
  "@/app/api/jobs/keywords/route": typeof import("@/app/api/jobs/keywords/route");
  "@/app/api/jobs/my-levels/route": typeof import("@/app/api/jobs/my-levels/route");
  "@/app/api/lv-stat/analysis/route": typeof import("@/app/api/lv-stat/analysis/route");
  "@/app/api/lv-stat/evidence/route": typeof import("@/app/api/lv-stat/evidence/route");
  "@/app/api/lv-stat/mapping/lines/route": typeof import("@/app/api/lv-stat/mapping/lines/route");
  "@/app/api/lv-stat/mapping/route": typeof import("@/app/api/lv-stat/mapping/route");
  "@/app/api/lv-stat/posting-evidence/route": typeof import("@/app/api/lv-stat/posting-evidence/route");
  "@/lib/lv-stat/lines": typeof import("@/lib/lv-stat/lines");
  "@/lib/lv-stat/mapping-view": typeof import("@/lib/lv-stat/mapping-view");
  "@/lib/server/demo-account": typeof import("@/lib/server/demo-account");
  "@/lib/server/job-keywords": typeof import("@/lib/server/job-keywords");
  "@/lib/server/lv-competitors": typeof import("@/lib/server/lv-competitors");
  "@/lib/server/posting-detail-input": typeof import("@/lib/server/posting-detail-input");
  "@/lib/server/lv-evidence": typeof import("@/lib/server/lv-evidence");
  "@/lib/server/lv-lines": typeof import("@/lib/server/lv-lines");
  "@/lib/server/lv-mapping": typeof import("@/lib/server/lv-mapping");
  "@/lib/server/lv-posting-evidence": typeof import("@/lib/server/lv-posting-evidence");
  "@/lib/server/lv-stat": typeof import("@/lib/server/lv-stat");
  "@/lib/server/notices": typeof import("@/lib/server/notices");
  "@/lib/server/profile-levels": typeof import("@/lib/server/profile-levels");
  "@/lib/server/store": typeof import("@/lib/server/store");
};

export function loadContractModule<Key extends keyof ContractModules>(
  specifier: Key,
): ContractModules[Key] {
  return requireContract(specifier);
}

export function loadContractRoute(
  file: string,
): Record<string, (request: Request) => Promise<Response>> {
  return requireContract(file);
}

// 서버 기록(console.error)을 모은다. 실패 경로 시험의 출력이 깨끗하고, 기록에 남는 것을 시험할 수 있다.
export function captureErrors() {
  const original = console.error;
  const calls: unknown[][] = [];
  console.error = (...args: unknown[]) => {
    calls.push(args);
  };
  return {
    calls,
    restore: () => {
      console.error = original;
    },
  };
}

// store.ts db()가 globalThis에 둔 SQLite 연결(careerDb)을 닫고 지운다. 다음 db()는 그때의 CAREER_DATA_DIR에 새로 연다.
// 시험 파일의 beforeEach(CAREER_DATA_DIR 값을 바꾸기 전)와 afterEach에서 부르면 시험마다 빈 SQLite다.
export function closeDb() {
  const shared = globalThis as unknown as { careerDb?: { close(): void } };
  shared.careerDb?.close();
  delete shared.careerDb;
}

export type FakeAccount = { id: string; email: string; name: string };

// route 하나가 읽는 store(@/lib/server/store의 user·isGuest)를 시험용으로 바꾼다. notices를 켜면 notices
// (@/lib/server/notices의 memberRole)도 바꾼다. store.ts의 user·isGuest는 Next 요청 안에서만 쿠키를 읽고 memberRole은
// RDS를 읽기 때문이다. 그 route 파일(가져오는 모듈의 주소가 route로 끝남)이 가져올 때만 바꾸고, 다른 모듈은 진짜를 읽는다.
// 로그인 사용자·손님 id·관리자 id(admins)는 시험이 정하고, route가 부른 함수와 인자는 calls에 차례대로 쌓인다.
// describe 몸에서 만들고, beforeAll에서 install을 부른 뒤 route를 동적 import하고, beforeEach에서 reset,
// afterAll에서 teardown을 부른다.
export function fakeRouteSession(
  route: string,
  { notices = false, bodyHelpers = false } = {},
) {
  // 시험용 모듈이 읽는 globalThis 칸. route마다 다르다.
  const slot = `lvStatRouteSession:${route}`;
  const session = {
    user: null as FakeAccount | null,
    guest: undefined as string | undefined,
    // memberRole이 ADMIN으로 답할 회원 id
    admins: [] as string[],
    roleError: undefined as Error | undefined,
    calls: [] as unknown[][],
  };
  const as = (user: FakeAccount | null, guest?: string) => {
    session.user = user;
    session.guest = guest;
  };
  let dir: string | undefined;
  let hook: ReturnType<typeof registerHooks> | undefined;
  const head = [
    "// 시험용 모듈: 시험이 globalThis 칸에 둔 값으로 답하고, 부른 함수와 인자를 calls에 남긴다.",
    `const t = () => globalThis[${JSON.stringify(slot)}];`,
  ];
  return {
    session,
    calls: session.calls,
    as,
    member: (id: string) =>
      as({ id, email: `${id}@example.invalid`, name: "합성 회원" }),
    guest: (id: string) =>
      as({ id, email: `${id}@example.invalid`, name: "손님" }, id),
    async install() {
      dir = await mkdtemp(path.join(tmpdir(), "lv-stat-route-session-"));
      const fakes = new Map<string, string>();
      const store = path.join(dir, "store.cjs");
      await writeFile(
        store,
        [
          ...head,
          ...(bodyHelpers
            ? [
                `const real = require(${JSON.stringify(path.resolve("lib/server/store.ts"))});`,
                "exports.originCheck = real.originCheck; exports.jsonBody = real.jsonBody;",
              ]
            : []),
          "exports.user = async () => { t().calls.push(['user']); return t().user; };",
          "exports.isGuest = (id) => { t().calls.push(['isGuest', id]); return t().guest === id; };",
        ].join("\n"),
      );
      fakes.set("@/lib/server/store", store);
      if (notices) {
        const file = path.join(dir, "notices.cjs");
        await writeFile(
          file,
          [
            ...head,
            "exports.memberRole = async (id) => { t().calls.push(['memberRole', id]); if (t().roleError) throw t().roleError; return t().admins.includes(id) ? 'ADMIN' : 'MEMBER'; };",
          ].join("\n"),
        );
        fakes.set("@/lib/server/notices", file);
      }
      (globalThis as Record<string, unknown>)[slot] = session;
      hook = registerHooks({
        resolve: (specifier, context, nextResolve) =>
          nextResolve(
            (context.parentURL?.endsWith(route) && fakes.get(specifier)) ||
              specifier,
            context,
          ),
      });
    },
    // 시험마다: 로그인 없음, 손님·관리자 없음, 부름 기록 비움(calls는 같은 배열)
    reset() {
      as(null);
      session.admins = [];
      session.roleError = undefined;
      session.calls.length = 0;
    },
    async teardown() {
      hook?.deregister();
      delete (globalThis as Record<string, unknown>)[slot];
      if (dir) await rm(dir, { recursive: true, force: true });
    },
  };
}

// route 답을 상태·Cache-Control·본문(JSON)으로 편다.
export async function answer(response: Response) {
  return {
    status: response.status,
    cacheControl: response.headers.get("cache-control"),
    body: await response.json(),
  };
}
