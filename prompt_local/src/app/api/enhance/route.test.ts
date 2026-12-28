import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { POST } from "./route";
import { readBoundedBody } from "@/lib/enhancerProxy";
import { GET as skillsGET } from "../skills/route";

const upstream = vi.fn();

describe("BFF /api/enhance proxy", () => {
  beforeEach(() => {
    upstream.mockReset();
    vi.stubGlobal("fetch", upstream);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("rejects non-localhost hosts without calling upstream", async () => {
    const req = new Request("http://localhost:3005/api/enhance", {
      method: "POST",
      headers: { host: "evil.example", "content-type": "application/json" },
      body: JSON.stringify({ prompt: "test" }),
    });

    const res = await POST(req);
    expect(res.status).toBe(403);
    expect(upstream).not.toHaveBeenCalled();
  });

  it("proxies JSON to the Python engine and copies provider headers", async () => {
    upstream.mockResolvedValue(
      new Response(JSON.stringify({ result: "enhanced", provider: "ollama" }), {
        status: 200,
        headers: { "content-type": "application/json", "x-provider": "ollama" },
      }),
    );

    const req = new Request("http://localhost:3005/api/enhance", {
      method: "POST",
      headers: { host: "localhost:3005", "content-type": "application/json" },
      body: JSON.stringify({ prompt: "hello", posture: "architect" }),
    });

    const res = await POST(req);
    expect(res.status).toBe(200);
    expect(res.headers.get("x-provider")).toBe("ollama");
    await expect(res.json()).resolves.toMatchObject({ result: "enhanced", provider: "ollama" });

    expect(upstream).toHaveBeenCalledTimes(1);
    const [url, init] = upstream.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("http://127.0.0.1:8000/api/enhance");
    expect(init.method).toBe("POST");
    expect(init.body).toBe(JSON.stringify({ prompt: "hello", posture: "architect" }));
  });

  it("passes upstream 413 responses through unchanged", async () => {
    upstream.mockResolvedValue(
      new Response(JSON.stringify({ detail: "Prompt too long (4001/4000 characters)" }), {
        status: 413,
        headers: { "content-type": "application/json" },
      }),
    );

    const req = new Request("http://localhost:3005/api/enhance", {
      method: "POST",
      headers: { host: "localhost:3005", "content-type": "application/json" },
      body: JSON.stringify({ prompt: "a".repeat(4001) }),
    });

    const res = await POST(req);
    expect(res.status).toBe(413);
    await expect(res.json()).resolves.toMatchObject({ detail: expect.stringContaining("Prompt too long") });
  });

  it("returns 502 when the engine is unreachable", async () => {
    upstream.mockRejectedValue(new Error("ECONNREFUSED"));

    const req = new Request("http://localhost:3005/api/enhance", {
      method: "POST",
      headers: { host: "localhost:3005", "content-type": "application/json" },
      body: JSON.stringify({ prompt: "hello" }),
    });

    const res = await POST(req);
    expect(res.status).toBe(502);
    await expect(res.json()).resolves.toMatchObject({ error: "Engine unavailable" });
  });

  it("passes streaming bodies and provider headers through", async () => {
    upstream.mockResolvedValue(
      new Response("streamed chunk", {
        status: 200,
        headers: { "content-type": "text/plain; charset=utf-8", "x-provider": "ollama" },
      }),
    );

    const req = new Request("http://localhost:3005/api/enhance", {
      method: "POST",
      headers: { host: "localhost:3005", "content-type": "application/json" },
      body: JSON.stringify({ prompt: "hello", stream: true }),
    });

    const res = await POST(req);
    expect(res.status).toBe(200);
    expect(res.headers.get("content-type")).toContain("text/plain");
    expect(res.headers.get("x-provider")).toBe("ollama");
    await expect(res.text()).resolves.toBe("streamed chunk");
  });
});

describe("BFF /api/skills proxy", () => {
  beforeEach(() => {
    upstream.mockReset();
    vi.stubGlobal("fetch", upstream);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("forwards the query string and upstream JSON", async () => {
    upstream.mockResolvedValue(
      new Response(JSON.stringify({ skills: [], total: 0 }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );

    const req = new Request("http://localhost:3005/api/skills?q=plan", {
      method: "GET",
      headers: { host: "localhost:3005" },
    });

    const res = await skillsGET(req);
    expect(res.status).toBe(200);
    await expect(res.json()).resolves.toMatchObject({ total: 0 });

    const [url] = upstream.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("http://127.0.0.1:8000/api/skills?q=plan");
  });

  it("rejects unexpected /api/skills query parameters", async () => {
    const req = new Request("http://localhost:3005/api/skills?debug=1", {
      method: "GET",
      headers: { host: "localhost:3005" },
    });

    const res = await skillsGET(req);
    expect(res.status).toBe(400);
    expect(upstream).not.toHaveBeenCalled();
  });

  it("rejects an over-long /api/skills q parameter", async () => {
    const req = new Request(`http://localhost:3005/api/skills?q=${"a".repeat(129)}`, {
      method: "GET",
      headers: { host: "localhost:3005" },
    });

    const res = await skillsGET(req);
    expect(res.status).toBe(400);
    expect(upstream).not.toHaveBeenCalled();
  });
});

describe("BFF POST security headers", () => {
  beforeEach(() => {
    upstream.mockReset();
    vi.stubGlobal("fetch", upstream);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("rejects non-JSON content types with 415", async () => {
    const req = new Request("http://localhost:3005/api/enhance", {
      method: "POST",
      headers: { host: "localhost:3005", "content-type": "text/plain" },
      body: "hello",
    });

    const res = await POST(req);
    expect(res.status).toBe(415);
    expect(upstream).not.toHaveBeenCalled();
  });

  it("rejects oversized bodies with 413 before upstream", async () => {
    const req = new Request("http://localhost:3005/api/enhance", {
      method: "POST",
      headers: { host: "localhost:3005", "content-type": "application/json" },
      body: JSON.stringify({ prompt: "a".repeat(65 * 1024) }),
    });

    const res = await POST(req);
    expect(res.status).toBe(413);
    expect(upstream).not.toHaveBeenCalled();
  });

  it("rejects disallowed origins with 403", async () => {
    const req = new Request("http://localhost:3005/api/enhance", {
      method: "POST",
      headers: {
        host: "localhost:3005",
        "content-type": "application/json",
        origin: "https://evil.example",
      },
      body: JSON.stringify({ prompt: "hello" }),
    });

    const res = await POST(req);
    expect(res.status).toBe(403);
    expect(upstream).not.toHaveBeenCalled();
  });

  it("forwards allowed origins and accepts bracketed IPv6 hosts", async () => {
    upstream.mockResolvedValue(
      new Response(JSON.stringify({ result: "ok" }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );

    const req = new Request("http://localhost:3005/api/enhance", {
      method: "POST",
      headers: {
        host: "[::1]:3005",
        "content-type": "application/json",
        origin: "http://localhost:3005",
      },
      body: JSON.stringify({ prompt: "hello" }),
    });

    const res = await POST(req);
    expect(res.status).toBe(200);
    const [, init] = upstream.mock.calls[0] as [string, RequestInit];
    expect((init.headers as Record<string, string>).origin).toBe("http://localhost:3005");
  });
});

describe("BFF proxy security and upstream failures", () => {
  beforeEach(() => {
    upstream.mockReset();
    vi.stubGlobal("fetch", upstream);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    delete process.env.ENHANCER_API_TOKEN;
    delete process.env.ENHANCER_API_BASE_URL;
  });

  it("forwards ENHANCER_API_TOKEN to the upstream engine", async () => {
    process.env.ENHANCER_API_TOKEN = "test-token";
    upstream.mockResolvedValue(
      new Response(JSON.stringify({ result: "ok", provider: "ollama" }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );
    const req = new Request("http://localhost:3005/api/enhance", {
      method: "POST",
      headers: { host: "localhost:3005", "content-type": "application/json" },
      body: JSON.stringify({ prompt: "hello" }),
    });

    const res = await POST(req);
    expect(res.status).toBe(200);

    const [, init] = upstream.mock.calls[0] as [string, RequestInit];
    const headers = new Headers(init.headers as HeadersInit);
    expect(headers.get("authorization")).toBe("Bearer test-token");
  });

  it("rejects a cross-site Sec-Fetch-Site header", async () => {
    const req = new Request("http://localhost:3005/api/enhance", {
      method: "POST",
      headers: {
        host: "localhost:3005",
        "content-type": "application/json",
        "sec-fetch-site": "cross-site",
      },
      body: JSON.stringify({ prompt: "hello" }),
    });

    const res = await POST(req);
    expect(res.status).toBe(403);
    expect(upstream).not.toHaveBeenCalled();
  });

  it("returns 504 when the upstream exceeds its timeout", async () => {
    vi.useFakeTimers();
    try {
      upstream.mockImplementation(
        (_url: RequestInfo | URL, init?: RequestInit) =>
          new Promise<Response>((_resolve, reject) => {
            init?.signal?.addEventListener("abort", () => {
              const error = new Error("aborted");
              error.name = "AbortError";
              reject(error);
            });
          }),
      );
      const req = new Request("http://localhost:3005/api/enhance", {
        method: "POST",
        headers: { host: "localhost:3005", "content-type": "application/json" },
        body: JSON.stringify({ prompt: "hello" }),
      });
      const pending = POST(req);
      await vi.advanceTimersByTimeAsync(40_000);
      await Promise.resolve();
      await expect(pending).resolves.toMatchObject({ status: 504 });
    } finally {
      vi.useRealTimers();
    }
  });

  it("rejects an invalid ENHANCER_API_BASE_URL", async () => {
    process.env.ENHANCER_API_BASE_URL = "ftp://127.0.0.1:8000";
    const req = new Request("http://localhost:3005/api/enhance", {
      method: "POST",
      headers: { host: "localhost:3005", "content-type": "application/json" },
      body: JSON.stringify({ prompt: "hello" }),
    });

    const res = await POST(req);
    expect(res.status).toBe(502);
    expect(upstream).not.toHaveBeenCalled();
  });
});

describe("BFF bounded request body", () => {
  it("rejects an invalid Content-Length with 400", async () => {
    const req = {
      headers: new Headers({ "content-length": "abc" }),
      body: null,
    } as unknown as Request;

    await expect(readBoundedBody(req, 1024)).rejects.toMatchObject({ status: 400 });
  });

  it("rejects a Content-Length above the limit with 413", async () => {
    const req = {
      headers: new Headers({ "content-length": String(2048) }),
      body: null,
    } as unknown as Request;

    await expect(readBoundedBody(req, 1024)).rejects.toMatchObject({ status: 413 });
  });

  it("caps a chunked body while reading it", async () => {
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(new Uint8Array(2048));
        controller.close();
      },
    });
    const req = {
      headers: new Headers(),
      body: stream,
    } as unknown as Request;

    await expect(readBoundedBody(req, 1024)).rejects.toMatchObject({ status: 413 });
  });
});
