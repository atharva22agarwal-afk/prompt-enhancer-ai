// @vitest-environment jsdom
import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { usePromptEnhancer } from "./usePromptEnhancer";
import type { HistoryItem, SurgeryResponse } from "../types/enhancer";

const historyKey = "prompt_enhancer_history";

const json = (data: unknown, status = 200): Response =>
  new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json" },
  });

const skillList = { skills: [], total: 0 };

const historyItem: HistoryItem = {
  id: "1",
  timestamp: 1,
  prompt: "old prompt",
  enhanced: "old enhanced",
  posture: "architect",
  provider: "ollama",
};

const skillsFetch = (): Promise<Response> => Promise.resolve(json(skillList));

let fetchMock: ReturnType<typeof vi.fn>;

describe("usePromptEnhancer", () => {
  beforeEach(() => {
    localStorage.clear();
    fetchMock = vi.fn(skillsFetch);
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("loads persisted history after mount", async () => {
    localStorage.setItem(historyKey, JSON.stringify([historyItem]));
    const { result } = renderHook(() => usePromptEnhancer());

    await waitFor(() => expect(result.current.history).toEqual([historyItem]));
  });

  it("caps selected skills at three", async () => {
    const { result } = renderHook(() => usePromptEnhancer());
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());

    act(() => {
      result.current.toggleSkill("/plan");
      result.current.toggleSkill("/boost");
      result.current.toggleSkill("/goal");
      result.current.toggleSkill("/multiagent");
    });

    expect(result.current.selectedSkills).toEqual(["/plan", "/boost", "/goal"]);
  });

  it("clears history and storage", async () => {
    localStorage.setItem(historyKey, JSON.stringify([historyItem]));
    const { result } = renderHook(() => usePromptEnhancer());
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());

    act(() => {
      result.current.clearHistory();
    });

    expect(result.current.history).toEqual([]);
    expect(localStorage.getItem(historyKey)).toBeNull();
  });

  it("surfaces clipboard failures without showing Copied", async () => {
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: vi.fn().mockRejectedValue(new Error("denied")) },
    });
    const { result } = renderHook(() => usePromptEnhancer());
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    act(() => result.current.selectHistoryItem(historyItem));

    await act(async () => {
      await result.current.handleCopy();
    });

    expect(result.current.copied).toBe(false);
    expect(result.current.error).toContain("Copy failed");
  });

  it("normalizes a Pydantic 422 detail array", async () => {
    fetchMock.mockImplementation((url: RequestInfo | URL) => {
      if (String(url).includes("/api/skills")) return skillsFetch();
      return Promise.resolve(json({ detail: [{ msg: "prompt too long" }] }, 422));
    });
    const { result } = renderHook(() => usePromptEnhancer());

    await act(async () => {
      await result.current.handleEnhance("hello");
    });

    expect(result.current.error).toBe("prompt too long");
  });

  it("reports an interrupted stream with the partial output", async () => {
    const encoder = new TextEncoder();
    fetchMock.mockImplementation((url: RequestInfo | URL) => {
      if (String(url).includes("/api/skills")) return skillsFetch();
      const stream = new ReadableStream<Uint8Array>({
        start(controller) {
          controller.enqueue(encoder.encode("partial output"));
          controller.enqueue(encoder.encode("\n\n[[ENHANCER_STREAM_ERROR]]"));
          controller.close();
        },
      });
      return Promise.resolve(
        new Response(stream, {
          status: 200,
          headers: { "content-type": "text/plain; charset=utf-8", "x-provider": "ollama" },
        }),
      );
    });
    const { result } = renderHook(() => usePromptEnhancer());

    await act(async () => {
      await result.current.handleEnhance("hello");
    });

    expect(result.current.error).toContain("interrupted");
    expect(result.current.enhanced).toBe("partial output");
  });

  it("does not let an overlapping submit leak the first result", async () => {
    let enhanceCalls = 0;
    let rejectFirst: (error: Error) => void = () => undefined;
    const first = new Promise<Response>((_resolve, reject) => {
      rejectFirst = reject;
    });
    fetchMock.mockImplementation((url: RequestInfo | URL, init?: RequestInit) => {
      if (String(url).includes("/api/skills")) return skillsFetch();
      enhanceCalls += 1;
      if (enhanceCalls === 1) {
        init?.signal?.addEventListener("abort", () => {
          const error = new Error("aborted");
          error.name = "AbortError";
          rejectFirst(error);
        });
        return first;
      }
      return Promise.resolve(json({ result: "second enhanced", provider: "ollama" }));
    });

    const { result } = renderHook(() => usePromptEnhancer());

    act(() => {
      void result.current.handleEnhance("first");
    });
    act(() => {
      void result.current.handleEnhance("second");
    });

    await waitFor(() => expect(result.current.enhanced).toBe("second enhanced"));
    expect(result.current.loading).toBe(false);
    expect(result.current.error).toBe("");
  });

  it("returns surgery metadata and selected skills", async () => {
    const surgery = {
      enhanced_prompt: "enhanced",
      provider: "ollama",
      degraded: false,
      clarifying_chips: [],
      intent: { clarity_score: 0.8 },
    } as unknown as SurgeryResponse;
    fetchMock.mockImplementation((url: RequestInfo | URL) => {
      if (String(url).includes("/api/skills")) return skillsFetch();
      return Promise.resolve(json(surgery));
    });
    const { result } = renderHook(() => usePromptEnhancer());

    await act(async () => {
      await result.current.handleEnhance("hello");
    });

    expect(result.current.enhanced).toBe("enhanced");
    expect(result.current.surgeryData).toEqual(surgery);
  });
});
