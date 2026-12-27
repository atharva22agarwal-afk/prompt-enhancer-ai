import { proxyUpstream } from "@/lib/enhancerProxy";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function POST(req: Request): Promise<Response> {
  return proxyUpstream("/api/enhance", req, "POST");
}
