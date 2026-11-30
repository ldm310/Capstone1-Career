// frontend에서 node --test tests/lv-evidence-runtime.smoke.mjs (로컬 3000 포트).
import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import { once } from "node:events";
import { mkdtemp, rm } from "node:fs/promises";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import path from "node:path";
import { createInterface } from "node:readline";
import test from "node:test";
import { chromium, expect } from "@playwright/test";

const next = createRequire(import.meta.url).resolve("next/dist/bin/next");
const origin = "http://127.0.0.1:3000";
const evidence = "/comparison/evidence?job=be%3A73";

test("기능을 끄고 빌드한 회원 근거 페이지가 요청 시점의 설정을 따른다", async (t) => {
  const directory = await mkdtemp(path.join(tmpdir(), "lv-evidence-runtime-"));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const env = {
    PATH: process.env.PATH,
    NODE_ENV: "production",
    NEXT_TELEMETRY_DISABLED: "1",
    CAREER_LV_STAT: "off",
    CAREER_DATA_DIR: directory,
    CAREER_ACCOUNT_STORE: "sqlite",
    CAREER_PROFILE_DATABASE_URL: "",
    BACKEND_URL: "",
    LV_LLM_ENABLED: "off",
  };
  execFileSync(process.execPath, [next, "build", "--webpack"], {
    env,
    stdio: "inherit",
  });
  const browser = await chromium.launch();
  t.after(() => browser.close());

  for (const flag of ["on", "off"]) {
    await t.test("CAREER_LV_STAT=" + flag, async (runtime) => {
      const page = await browser.newPage();
      runtime.after(() => page.close());
      const server = spawn(
        process.execPath,
        [next, "start", "-H", "127.0.0.1", "-p", "3000"],
        {
          env: { ...env, CAREER_LV_STAT: flag },
          stdio: ["ignore", "pipe", "inherit"],
          timeout: 60000,
        },
      );
      const stopped = once(server, "exit");
      runtime.after(async () => {
        server.kill();
        await stopped;
      });
      let ready = false;
      for await (const line of createInterface({ input: server.stdout })) {
        if (line.includes("Ready in")) {
          ready = true;
          break;
        }
      }
      assert.ok(ready, "시험용 production 서버 기동 실패");
      const api = await page.request.get(origin + "/api/lv-stat/evidence");
      assert.equal(api.status(), flag === "on" ? 401 : 404);
      page.on("response", (r) => {
        if (r.url() === origin + evidence)
          runtime.diagnostic(`page=${r.status()} api=${api.status()}`);
      });
      await page.goto(origin + evidence);
      if (flag === "on") {
        const search = new URLSearchParams({ next: evidence });
        await expect(page).toHaveURL(origin + "/sign-in?" + search);
      } else {
        await expect(page).toHaveURL(origin + evidence);
        await expect(
          page.getByRole("heading", { name: "페이지가 없어요." }),
        ).toBeVisible();
      }
    });
  }
});
