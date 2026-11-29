import { reviewRoute } from "@/lib/server/lv-review";

export const runtime = "nodejs";

export const GET = (request: Request) => reviewRoute("variables", request);
