import type { Page } from "@playwright/test";
import { compile } from "@tailwindcss/node";
import { Scanner } from "@tailwindcss/oxide";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import path from "node:path";

const requireHere = createRequire(path.resolve("package.json"));
const app = path.resolve("app");
const adminPage = path.join(app, "(features)/admin/page.tsx");
export type ExtractionHarness = { bundle: string; css: string };

// 실제 루트/기능 레이아웃의 스타일과 시험 화면에서 쓰는 Tailwind 유틸리티를 함께 적용한다.
async function layoutCss(sources: string[]) {
  const imports: string[] = [];
  for (const layout of ["layout.tsx", "(features)/layout.tsx"]) {
    const file = path.join(app, layout);
    const code = await readFile(file, "utf8");
    for (const [, specifier] of code.matchAll(
      /import\s+["']([^"']+\.css)["']/g,
    )) {
      const relative = path.relative(
        app,
        path.resolve(path.dirname(file), specifier),
      );
      imports.push(`@import "./${relative}";`);
    }
  }
  const compiler = await compile(imports.join("\n"), {
    base: app,
    onDependency() {},
  });
  const scanner = new Scanner({});
  const files = await Promise.all(
    sources.map(async (file) => ({
      content: await readFile(file, "utf8"),
      extension: "tsx",
    })),
  );
  return compiler.build(scanner.scanFiles(files));
}

type Boundary = (request: string, context: string) => string | undefined;

export function buildExtractionHarness() {
  return buildFeatureHarness(
    `
      import {createRoot} from "react-dom/client";
      import Admin from ${JSON.stringify(adminPage)};
      const searchParams = Promise.resolve(Object.fromEntries(new URLSearchParams(location.search)));
      Admin({searchParams}).then(tree => createRoot(document.getElementById("app")).render(tree));
    `,
    (request, context) => {
      if (
        context === path.dirname(adminPage) &&
        (request.startsWith("@/lib/server/") ||
          request === "next/navigation" ||
          (request.startsWith("@/components/") &&
            !request.endsWith("/extraction-review-board")))
      )
        return "window.adminBoundary";
    },
  );
}

export async function buildFeatureHarness(
  entrySource: string,
  boundary: Boundary,
  mode: "production" | "development" = "production",
): Promise<ExtractionHarness> {
  const work = await mkdtemp(path.join(tmpdir(), "extraction-review-"));
  try {
    const loader = path.join(work, "loader.cjs");
    await writeFile(
      loader,
      `
      const ts = require(${JSON.stringify(requireHere.resolve("typescript"))});
      module.exports = function(source) {
        if (this.resourcePath.endsWith(".css"))
          return 'const style = document.createElement("style"); style.textContent = ' +
            JSON.stringify(source) + '; document.head.append(style);';
        return ts.transpileModule(source, { compilerOptions: {
          jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022
        }}).outputText;
      };
    `,
    );
    const entry = path.join(work, "entry.js");
    await writeFile(entry, entrySource);
    const webpack = requireHere("next/dist/compiled/webpack/webpack").webpack;
    const sources = await new Promise<string[]>((resolve, reject) =>
      webpack(
        {
          mode,
          devtool: false,
          optimization: { minimize: false },
          entry,
          output: { path: work, filename: "bundle.js" },
          module: { rules: [{ test: /\.(tsx?|css)$/, use: loader }] },
          resolve: {
            alias: { "@": path.resolve(".") },
            extensions: [".tsx", ".ts", ".js", ".json"],
            modules: [path.resolve("node_modules")],
          },
          externals: [
            (
              { request, context }: { request: string; context: string },
              done: (err?: Error | null, result?: string) => void,
            ) => {
              done(null, boundary(request, context));
            },
          ],
        },
        (
          err: Error | null,
          stats: {
            hasErrors(): boolean;
            toString(): string;
            compilation: { fileDependencies: Iterable<string> };
          },
        ) => {
          if (err || stats.hasErrors())
            return reject(err ?? new Error(stats.toString()));
          resolve(
            [...stats.compilation.fileDependencies].filter((file) =>
              file.endsWith(".tsx"),
            ),
          );
        },
      ),
    );
    return {
      bundle: await readFile(path.join(work, "bundle.js"), "utf8"),
      css: await layoutCss(sources),
    };
  } finally {
    await rm(work, { recursive: true, force: true });
  }
}

export async function openExtractionPage(
  page: Page,
  harness: ExtractionHarness,
  tab = "home",
) {
  // 개별 시험에서 명시한 page.route만 실제 관리자 HTTP 경계를 대신한다.
  await page.context().route("**/*", (route) => route.abort());
  await page.route("**/admin?*", (route) =>
    route.fulfill({
      contentType: "text/html",
      body: `<!doctype html><html lang="ko"><head><meta charset="utf-8">
      <meta name="viewport" content="width=device-width, initial-scale=1">
      <link rel="stylesheet" href="/test-extraction.css">
      <style>@font-face{font-family:Pretendard;src:url('/test-extraction.woff2');font-weight:100 900}
      :root{--font-career-ui:Pretendard}</style></head>
      <body class="feature-site sky-home"><main class="feature-content home-width"><div class="feature-body" id="app"></div></main>
      <script>window.adminBoundary={user:async()=>({id:"test-admin",email:"admin@example.invalid"}),
      isGuest:()=>false,memberRole:async()=>"ADMIN",demoAccount:{email:"demo@example.invalid"},lvStatEnabled:()=>true}</script>
      <script src="/test-extraction.js"></script></body></html>`,
    }),
  );
  await page.route("**/test-extraction.css", (route) =>
    route.fulfill({ contentType: "text/css", body: harness.css }),
  );
  await page.route("**/test-extraction.woff2", (route) =>
    route.fulfill({
      path: path.join(app, "fonts/PretendardVariable.woff2"),
      contentType: "font/woff2",
    }),
  );
  await page.route("**/test-extraction.js", (route) =>
    route.fulfill({
      contentType: "application/javascript",
      body: harness.bundle,
    }),
  );
  await page.goto("/admin?tab=" + encodeURIComponent(tab));
}
