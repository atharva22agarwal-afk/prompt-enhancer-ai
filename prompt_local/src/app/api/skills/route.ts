import { NextResponse } from "next/server";
import { proxyUpstream } from "@/lib/enhancerProxy";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const ALLOWED_PARAMS = new Set(["q", "reload"]);

export async function GET(req: Request): Promise<Response> {
  const url = new URL(req.url);
  for (const key of url.searchParams.keys()) {
    if (!ALLOWED_PARAMS.has(key)) {
      return NextResponse.json({ error: `Unexpected query parameter: ${key}` }, { status: 400 });
    }
  }

  const params = new URLSearchParams();
  const q = url.searchParams.get("q");
  if (q !== null) {
    if (q.length > 128) {
      return NextResponse.json({ error: "q must be at most 128 characters" }, { status: 400 });
    }
    params.set("q", q);
  }

  const reload = url.searchParams.get("reload");
  if (reload !== null) {
    if (reload !== "true" && reload !== "false") {
      return NextResponse.json({ error: "reload must be true or false" }, { status: 400 });
    }
    params.set("reload", reload);
  }

  const suffix = params.toString() ? `?${params.toString()}` : "";
  return proxyUpstream(`/api/skills${suffix}`, req, "GET");
}
