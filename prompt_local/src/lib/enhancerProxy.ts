import { NextResponse } from "next/server";

const API_BASE = (process.env.ENHANCER_API_BASE_URL ?? "http://127.0.0.1:8000").replace(/\/+$/, "");
const API_TOKEN = process.env.ENHANCER_API_TOKEN ?? "";

export function isLocalHost(host: string | null): boolean {
  const name = (host ?? "").split(":")[0].toLowerCase();
  return name === "localhost" || name === "127.0.0.1" || name === "testserver";
}

function copyUpstreamHeaders(upstream: Response): Headers {
  const headers = new Headers();
  headers.set("content-type", upstream.headers.get("content-type") ?? "application/json");
  for (const name of ["x-provider", "x-degraded", "x-posture", "x-request-id"]) {
    const value = upstream.headers.get(name);
    if (value) headers.set(name, value);
  }
  return headers;
}

export async function proxyUpstream(
  path: string,
  req: Request,
  method: "GET" | "POST",
): Promise<Response> {
  if (!isLocalHost(req.headers.get("host"))) {
    return NextResponse.json({ error: "Forbidden" }, { status: 403 });
  }

  const headers: Record<string, string> = {
    "content-type": req.headers.get("content-type") ?? "application/json",
  };
  if (API_TOKEN) headers.authorization = `Bearer ${API_TOKEN}`;

  let upstream: Response;
  try {
    upstream = await fetch(`${API_BASE}${path}`, {
      method,
      headers,
      body: method === "POST" ? await req.text() : undefined,
      // @ts-expect-error -- undici supports duplex for streaming request bodies
      duplex: "half",
    });
  } catch (error) {
    console.error("[enhancer-bff] upstream unavailable:", error);
    return NextResponse.json({ error: "Engine unavailable" }, { status: 502 });
  }

  return new Response(upstream.body, {
    status: upstream.status,
    headers: copyUpstreamHeaders(upstream),
  });
}
