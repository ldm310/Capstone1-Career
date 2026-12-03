import { defineConfig } from "@playwright/test";

// Server-side contracts use local HTTP stubs and an isolated local PostgreSQL DB.
export default defineConfig({
  testDir: "./tests",
  testMatch: [
    "backend-jobs.spec.ts",
    "backend-api-contract.spec.ts",
    "hiring-cohort.spec.ts",
    "extraction-review-storage.spec.ts",
    "extraction-review-explanation.spec.ts",
    "job-catalog-storage.spec.ts",
    "posting-metadata.spec.ts",
    "lv-stat-contract.spec.ts",
    "analysis-progress-model.spec.ts",
    "lv-evidence-contract.spec.ts",
    "lv-posting-evidence-contract.spec.ts",
    "posting-detail-contract.spec.ts",
    "posting-detail-worker-contract.spec.ts",
    "lv-evidence-integration.spec.ts",
    "lv-posting-evidence-integration.spec.ts",
    "lv-stat-lines-contract.spec.ts",
    "lv-review-contract.spec.ts",
    "lv-review-integration.spec.ts",
  ],
  workers: 1,
  reporter: "list",
  outputDir: "work/api-contract-results",
});
