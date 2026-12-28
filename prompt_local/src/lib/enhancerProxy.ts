import { NextResponse } from "next/server";
import { allowed } from "@/lib/ratelimit";

const UPSTREAM_TIMEOUT_MS = 40_000;
const MAX_BODY_BYTES = 64 * 1024;
const TRUSTED_PROXY = process.env.ENHANCER_TRUSTED_PROXY === "1";
const ALLOWED_ORIGINS = new Set([
  "http://localhost:3005",
  "http://127.0.0.1:3005",
  "http://[::1]:3005",
]);

const SAFE_HEADERS = ["x-provider", "x-degraded", "x-posture", "x-request-id"] as const;

export function isLocalHost(host: string | null): boolean {
  if (!host) return false;
  let name = host.trim().toLowerCase();

  if (name.startsWith("[")) {
    const end = name.indexOf("]");
    if (end === -1) return false;
    name = name.slice(1, end);
  } else {
    const colon = name.lastIndexOf(":");
    if (colon !== -1) name = name.slice(0, colon);
  }

  if (name === "testserver") return process.env.NODE_ENV === "test";
  return name === "localhost" || name === "127.0.0.1" || name === "::1";
}

function resolveBaseUrl(): URL | null {
  const raw = (process.env.ENHANCER_API_BASE_URL ?? "http://127.0.0.1:8000").replace(/\/+$/, "");
  try {
    const url = new URL(raw);
    if (url.protocol !== "http:" && url.protocol !== "https:") return null;
    if (!isLocalHost(url.hostname)) {
      if (process.env.NODE_ENV === "production" && process.env.ENHANCER_ALLOW_REMOTE_UPSTREAM !== "1") {
        return null;
      }
    }
    return url;
  } catch {
    return null;
  }
}

function copyUpstreamHeaders(upstream: Response): Headers {
  const headers = new Headers();
  headers.set("content-type", upstream.headers.get("content-type") ?? "application/json");
  headers.set("cache-control", "no-store");
  for (const name of SAFE_HEADERS) {
    const value = upstream.headers.get(name);
    if (value) headers.set(name, value);
  }
  return headers;
}

function jsonError(message: string, status: number, extra?: HeadersInit): NextResponse {
  return NextResponse.json({ error: message }, { status, headers: extra });
}

class RequestBodyError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "RequestBodyError";
  }
}

export async function readBoundedBody(req: Request, limit: number): Promise<string> {
  const rawLength = req.headers.get("content-length");
  if (rawLength !== null) {
    const trimmed = rawLength.trim();
    if (!/^\d+$/.test(trimmed)) {
      throw new RequestBodyError("Invalid Content-Length header.", 400);
    }
    if (Number(trimmed) > limit) {
      throw new RequestBodyError("Request body too large", 413);
    }
  }

  if (!req.body) return "";

  const reader = req.body.getReader();
  const chunks: Uint8Array[] = [];
  let total = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      total += value.byteLength;
      if (total > limit) {
        try {
          await reader.cancel();
        } catch {
          // Ignore cancellation failures; the 413 is the important part.
        }
        throw new RequestBodyError("Request body too large", 413);
      }
      chunks.push(value);
    }
  } finally {
    reader.releaseLock();
  }

  const merged = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    merged.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return new TextDecoder("utf-8").decode(merged);
}

export async function proxyUpstream(
  path: string,
  req: Request,
  method: "GET" | "POST",
): Promise<Response> {
  if (!isLocalHost(req.headers.get("host"))) {
    return jsonError("Forbidden", 403);
  }

  const client = TRUSTED_PROXY
    ? req.headers.get("x-forwarded-for")?.split(",")[0]?.trim() || "local"
    : "local";
  if (!allowed(client)) {
    return jsonError("Too many requests", 429, { "retry-after": "60" });
  }

  let body: string | undefined;
  if (method === "POST") {
    const contentType = req.headers.get("content-type") ?? "";
    if (!contentType.toLowerCase().startsWith("application/json")) {
      return jsonError("Content-Type must be application/json", 415);
    }

    const origin = req.headers.get("origin");
    if (origin && !ALLOWED_ORIGINS.has(origin)) {
      return jsonError("Forbidden", 403);
    }
    const fetchSite = req.headers.get("sec-fetch-site");
    if (fetchSite && fetchSite !== "same-origin") {
      return jsonError("Forbidden", 403);
    }

    try {
          body = await readBoundedBody(req, MAX_BODY_BYTES);
        } catch (error) {
          if (error instanceof RequestBodyError) {
            return jsonError(error.message, error.status);
          }
          throw error;
        }
  }

  const base = resolveBaseUrl();
  if (!base) {
    return jsonError("Engine base URL is invalid or not allowed", 502);
  }

  const headers: Record<string, string> = {
    "content-type": req.headers.get("content-type") ?? "application/json",
  };
  const origin = req.headers.get("origin");
  if (origin) headers.origin = origin;
  const token = process.env.ENHANCER_API_TOKEN ?? "";
  if (token) headers.authorization = `Bearer ${token}`;

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), UPSTREAM_TIMEOUT_MS);

  try {
    const upstream = await fetch(`${base.toString().replace(/\/$/, "")}${path}`, {
      method,
      headers,
      body,
      signal: AbortSignal.any([req.signal, controller.signal]),
      cache: "no-store",
    });

    return new Response(upstream.body, {
      status: upstream.status,
      headers: copyUpstreamHeaders(upstream),
    });
  } catch (error) {
    if (controller.signal.aborted) {
      return jsonError("Upstream timed out", 504);
    }
    console.error("[enhancer-bff] upstream unavailable:", error);
    return jsonError("Engine unavailable", 502);
  } finally {
    clearTimeout(timer);
  }
}
