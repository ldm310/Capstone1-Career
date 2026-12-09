import { reviewRoute } from "@/lib/server/lv-review";

export const runtime = "nodejs";

export const GET = (request: Request) => reviewRoute("decisions", request);

export const POST = (request: Request) => reviewRoute("submit", request);
