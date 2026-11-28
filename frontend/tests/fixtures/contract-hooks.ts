import { registerHooks } from "node:module";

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
