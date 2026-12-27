"use client";

import { useState, useRef, useCallback, useEffect } from "react";
import type { Posture, SurgeryResponse, HistoryItem, SkillInfo } from "../types/enhancer";

const MAX_PROMPT_LENGTH = 4000;
const MAX_SELECTED_SKILLS = 3;
const FETCH_TIMEOUT_MS = 45000;
const SKILLS_TIMEOUT_MS = 10000;
const STORAGE_KEY = "prompt_enhancer_history";
const ENHANCE_ENDPOINT = "/api/enhance";
const SKILLS_ENDPOINT = "/api/skills";
const STREAM_ERROR_SUFFIX = "\n\n[[ENHANCER_STREAM_ERROR]]";

function isHistoryItem(value: unknown): value is HistoryItem {
  if (typeof value !== "object" || value === null) return false;
  const item = value as Partial<HistoryItem>;
  return (
    typeof item.id === "string" &&
    typeof item.timestamp === "number" &&
    typeof item.prompt === "string" &&
    typeof item.enhanced === "string" &&
    (item.posture === "architect" || item.posture === "razor" || item.posture === "maverick") &&
    typeof item.provider === "string"
  );
}

async function readErrorDetail(res: Response): Promise<string> {
  const data = (await res.json().catch(() => null)) as { detail?: unknown; error?: string } | null;
  const detail = data?.detail;
  if (Array.isArray(detail)) {
    return detail
      .map((entry) => {
        if (entry && typeof entry === "object" && "msg" in entry) {
          return String((entry as { msg: unknown }).msg);
        }
        return String(entry);
      })
      .join("; ");
  }
  if (typeof detail === "string" && detail) return detail;
  return data?.error ?? `Request failed (${res.status})`;
}

const FALLBACK_SKILLS: SkillInfo[] = [
  { id: "plan", command: "/plan", name: "Plan", description: "Create a step-by-step architectural and execution plan before coding." },
  { id: "multiagent", command: "/multiagent", name: "Multi-Agent", description: "Delegate and coordinate parallel specialized agents." },
  { id: "teamwork", command: "/teamwork", name: "Teamwork", description: "Orchestrate a team of autonomous agents on a large project." },
  { id: "boost", command: "/boost", name: "Boost", description: "Deep thinking, strategic planning, and rigorous verification." },
  { id: "grill-me", command: "/grill-me", name: "Grill Me", description: "Interactive interview to resolve ambiguous design decisions." },
  { id: "goal", command: "/goal", name: "Goal Mode", description: "Extra-thorough autonomous execution until the goal is achieved." },
  { id: "browser", command: "/browser", name: "Browser", description: "Inspect, click, test, or verify live web pages and web apps in a real browser." },
  { id: "schedule", command: "/schedule", name: "Schedule", description: "Set up a recurring cron automation or one-time background timer." },
  { id: "learn", command: "/learn", name: "Learn", description: "Persist a discovered setup, fix, or workflow preference as a reusable project rule or skill." },
];

export interface UsePromptEnhancerReturn {
  prompt: string;
  setPrompt: (value: string) => void;
  submittedPrompt: string;
  enhanced: string;
  posture: Posture;
  setPosture: (posture: Posture) => void;
  provider: string;
  degraded: boolean;
  loading: boolean;
  error: string;
  copied: boolean;
  surgeryData: SurgeryResponse | null;
  history: HistoryItem[];
  showHistory: boolean;
  availableSkills: SkillInfo[];
  selectedSkills: string[];
  toggleHistory: () => void;
  toggleSkill: (command: string) => void;
  clearSelectedSkills: () => void;
  handleEnhance: (overridePrompt?: string, overridePosture?: Posture) => Promise<void>;
  handleCopy: () => Promise<void>;
  handleAddChip: (snippet: string) => void;
  selectHistoryItem: (item: HistoryItem) => void;
  clearHistory: () => void;
  cancelEnhance: () => void;
  skillsError: string;
}

export function usePromptEnhancer(): UsePromptEnhancerReturn {
  const [prompt, setPrompt] = useState<string>("");
  const [submittedPrompt, setSubmittedPrompt] = useState<string>("");
  const [enhanced, setEnhanced] = useState<string>("");
  const [posture, setPosture] = useState<Posture>("architect");
  const [provider, setProvider] = useState<string>("");
  const [degraded, setDegraded] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string>("");
  const [copied, setCopied] = useState<boolean>(false);
  const [surgeryData, setSurgeryData] = useState<SurgeryResponse | null>(null);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [showHistory, setShowHistory] = useState<boolean>(false);
  const [availableSkills, setAvailableSkills] = useState<SkillInfo[]>(FALLBACK_SKILLS);
  const [selectedSkills, setSelectedSkills] = useState<string[]>([]);
  const [skillsError, setSkillsError] = useState<string>("");

  const abortRef = useRef<AbortController | null>(null);
  const skillsAbortRef = useRef<AbortController | null>(null);
  const timedOutRef = useRef<boolean>(false);
  const copyTimeoutRef = useRef<NodeJS.Timeout | null>(null);

  useEffect((): (() => void) => {
    let cancelled = false;
    const loadHistory = (): void => {
      if (cancelled) return;
      try {
        const saved = localStorage.getItem(STORAGE_KEY);
        if (saved) {
          const parsed = JSON.parse(saved) as unknown;
          if (Array.isArray(parsed)) {
            setHistory(parsed.filter(isHistoryItem).slice(0, 10));
          }
        }
      } catch {
        setHistory([]);
      }
    };
    const timer = window.setTimeout(loadHistory, 0);
    return (): void => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, []);

  useEffect((): (() => void) => {
    const controller = new AbortController();
    skillsAbortRef.current = controller;
    const timeout = setTimeout((): void => controller.abort(), SKILLS_TIMEOUT_MS);

    void (async (): Promise<void> => {
      try {
        const res = await fetch(SKILLS_ENDPOINT, { signal: controller.signal });
        if (!res.ok) throw new Error(`Skills request failed (${res.status})`);
        const data = (await res.json()) as { skills?: SkillInfo[] };
        if (Array.isArray(data.skills) && data.skills.length > 0) {
          setAvailableSkills(data.skills);
          setSkillsError("");
        } else {
          setSkillsError("No skills were returned by the engine.");
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return;
        setSkillsError(err instanceof Error ? err.message : "Could not load skills.");
      }
    })();

    return (): void => {
      clearTimeout(timeout);
      controller.abort();
      if (skillsAbortRef.current === controller) skillsAbortRef.current = null;
      if (copyTimeoutRef.current) clearTimeout(copyTimeoutRef.current);
      abortRef.current?.abort();
    };
  }, []);

  const saveToHistory = useCallback(
    (orig: string, enh: string, pos: Posture, prov: string, surg?: SurgeryResponse): void => {
      setHistory((prev: HistoryItem[]): HistoryItem[] => {
        const item: HistoryItem = {
          id: Date.now().toString(),
          timestamp: Date.now(),
          prompt: orig,
          enhanced: enh,
          posture: pos,
          provider: prov,
          surgeryData: surg,
        };
        const updated = [item, ...prev.slice(0, 9)];
        try {
          localStorage.setItem(STORAGE_KEY, JSON.stringify(updated));
        } catch {
          setError("History storage is full; this result won't be saved.");
        }
        return updated;
      });
    },
    []
  );

  const handleEnhance = useCallback(
    async (overridePrompt?: string, overridePosture?: Posture): Promise<void> => {
      const textToEnhance = (overridePrompt ?? prompt).trim();
      const activePosture = overridePosture ?? posture;
      if (!textToEnhance) {
        setError("Please enter a prompt to enhance.");
        return;
      }
      if (textToEnhance.length > MAX_PROMPT_LENGTH) {
        setError(`Prompt exceeds ${MAX_PROMPT_LENGTH} characters.`);
        return;
      }
      setSubmittedPrompt(textToEnhance);

      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      timedOutRef.current = false;
      const timeout = setTimeout((): void => {
        timedOutRef.current = true;
        controller.abort();
      }, FETCH_TIMEOUT_MS);

      setLoading(true);
      setError("");
      setEnhanced("");
      setSurgeryData(null);
      setDegraded(false);
      setCopied(false);

      try {
        const res = await fetch(ENHANCE_ENDPOINT, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            prompt: textToEnhance,
            posture: activePosture,
            mode: "surgery",
            selected_skills: selectedSkills,
          }),
          signal: controller.signal,
        });

        if (!res.ok) {
          throw new Error(await readErrorDetail(res));
        }

        const contentType = res.headers.get("content-type") ?? "";
        if (contentType.includes("text/plain")) {
          if (!res.body) throw new Error("Streaming response has no body");
          const prov = res.headers.get("x-provider") ?? "unknown";
          setProvider(prov);
          setDegraded(res.headers.get("x-degraded") === "true");
          const reader = res.body.getReader();
          const decoder = new TextDecoder();
          let accum = "";
          let interrupted = false;
          try {
            while (true) {
              if (abortRef.current !== controller) {
                await reader.cancel();
                break;
              }
              const { done, value } = await reader.read();
              if (done) break;
              accum += decoder.decode(value, { stream: true });
              if (accum.includes(STREAM_ERROR_SUFFIX)) {
                interrupted = true;
                accum = accum.split(STREAM_ERROR_SUFFIX)[0];
                break;
              }
              if (abortRef.current === controller) setEnhanced(accum);
            }
          } finally {
            try {
              await reader.cancel();
            } catch {
              // The stream already finished or was cancelled.
            }
            accum += decoder.decode();
          }

          if (abortRef.current !== controller) return;
          if (interrupted) {
            setError("Enhancement was interrupted by the model provider.");
            setEnhanced(accum.trim());
            return;
          }
          const finalText = accum.trim();
          setEnhanced(finalText);
          if (finalText) saveToHistory(textToEnhance, finalText, activePosture, prov);
        } else {
          const data = (await res.json()) as SurgeryResponse;
          if (abortRef.current !== controller) return;
          const out = data.enhanced_prompt || data.result;
          setEnhanced(out);
          setSurgeryData(data);
          setProvider(data.provider || "unknown");
          setDegraded(data.degraded ?? false);
          saveToHistory(textToEnhance, out, activePosture, data.provider, data);
        }
      } catch (err: unknown) {
        if (abortRef.current !== controller) return;
        if (timedOutRef.current) {
          setError("Enhancement timed out — AI upstream is busy.");
        } else if (err instanceof DOMException && err.name === "AbortError") {
          setError("Enhancement canceled.");
        } else {
          setError(err instanceof Error ? err.message : String(err));
        }
      } finally {
        clearTimeout(timeout);
        if (abortRef.current === controller) {
          setLoading(false);
        }
      }
    },
    [prompt, posture, selectedSkills, saveToHistory]
  );

  const cancelEnhance = useCallback((): void => {
    abortRef.current?.abort();
    abortRef.current = null;
    setLoading(false);
    setError("Enhancement canceled.");
  }, []);

  const toggleSkill = useCallback((command: string): void => {
    setSelectedSkills((prev: string[]): string[] => {
      if (prev.includes(command)) return prev.filter((c: string): boolean => c !== command);
      if (prev.length >= MAX_SELECTED_SKILLS) return prev;
      return [...prev, command];
    });
  }, []);

  const clearSelectedSkills = useCallback((): void => {
    setSelectedSkills([]);
  }, []);

  const handleCopy = useCallback(async (): Promise<void> => {
    if (!enhanced) return;
    try {
      if (!navigator.clipboard?.writeText) throw new Error("Clipboard is not available.");
      await navigator.clipboard.writeText(enhanced);
      setCopied(true);
      if (copyTimeoutRef.current) clearTimeout(copyTimeoutRef.current);
      copyTimeoutRef.current = setTimeout((): void => setCopied(false), 2000);
    } catch {
      setError("Copy failed. Select the text and copy it manually.");
    }
  }, [enhanced]);

  const handleAddChip = useCallback(
    (snippet: string): void => {
      const updated = prompt.trim() ? `${prompt.trim()}\n\n[Constraint: ${snippet}]` : snippet;
      if (updated.length > MAX_PROMPT_LENGTH) {
        setError(`Prompt exceeds ${MAX_PROMPT_LENGTH} characters.`);
        return;
      }
      setPrompt(updated);
      void handleEnhance(updated);
    },
    [prompt, handleEnhance]
  );

  const selectHistoryItem = useCallback((item: HistoryItem): void => {
    abortRef.current?.abort();
    abortRef.current = null;
    setLoading(false);
    setPrompt(item.prompt);
    setSubmittedPrompt(item.prompt);
    setEnhanced(item.enhanced);
    setPosture(item.posture);
    setProvider(item.provider);
    setDegraded(Boolean(item.surgeryData?.degraded));
    setSurgeryData(item.surgeryData ?? null);
    setError("");
    setCopied(false);
    setShowHistory(false);
  }, []);

  const clearHistory = useCallback((): void => {
    setHistory([]);
    try {
      localStorage.removeItem(STORAGE_KEY);
    } catch {
      // Storage can be unavailable; the in-memory history is still cleared.
    }
  }, []);

  const toggleHistory = useCallback((): void => {
    setShowHistory((prev: boolean): boolean => !prev);
  }, []);

  return {
    prompt,
    setPrompt,
    submittedPrompt,
    enhanced,
    posture,
    setPosture,
    provider,
    degraded,
    loading,
    error,
    copied,
    surgeryData,
    history,
    showHistory,
    availableSkills,
    selectedSkills,
    toggleHistory,
    toggleSkill,
    clearSelectedSkills,
    handleEnhance,
    handleCopy,
    handleAddChip,
    selectHistoryItem,
    clearHistory,
    cancelEnhance,
    skillsError,
  };
}
