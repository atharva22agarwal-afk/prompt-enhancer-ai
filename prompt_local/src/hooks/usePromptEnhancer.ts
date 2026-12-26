"use client";

import { useState, useRef, useCallback, useEffect } from "react";
import type { Posture, SurgeryResponse, HistoryItem, SkillInfo } from "../types/enhancer";

const MAX_PROMPT_LENGTH = 4000;
const FETCH_TIMEOUT_MS = 45000;
const STORAGE_KEY = "prompt_enhancer_history";
const ENHANCE_ENDPOINT = "/api/enhance";
const SKILLS_ENDPOINT = "/api/skills";
const STREAM_ERROR_SUFFIX = "\n\n[[ENHANCER_STREAM_ERROR]]";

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
  handleCopy: () => void;
  handleAddChip: (snippet: string) => void;
  selectHistoryItem: (item: HistoryItem) => void;
}

export function usePromptEnhancer(): UsePromptEnhancerReturn {
  const [prompt, setPrompt] = useState<string>("");
  const [enhanced, setEnhanced] = useState<string>("");
  const [posture, setPosture] = useState<Posture>("architect");
  const [provider, setProvider] = useState<string>("");
  const [degraded, setDegraded] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string>("");
  const [copied, setCopied] = useState<boolean>(false);
  const [surgeryData, setSurgeryData] = useState<SurgeryResponse | null>(null);
  const [history, setHistory] = useState<HistoryItem[]>(() => {
    if (typeof window === "undefined") return [];
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      return saved ? (JSON.parse(saved) as HistoryItem[]) : [];
    } catch {
      return [];
    }
  });
  const [showHistory, setShowHistory] = useState<boolean>(false);
  const [availableSkills, setAvailableSkills] = useState<SkillInfo[]>(FALLBACK_SKILLS);
  const [selectedSkills, setSelectedSkills] = useState<string[]>([]);

  const abortRef = useRef<AbortController | null>(null);
  const copyTimeoutRef = useRef<NodeJS.Timeout | null>(null);

  useEffect((): (() => void) => {
    void (async (): Promise<void> => {
      try {
        const res = await fetch(SKILLS_ENDPOINT);
        if (res.ok) {
          const data = (await res.json()) as { skills?: SkillInfo[] };
          if (Array.isArray(data.skills) && data.skills.length > 0) {
            setAvailableSkills(data.skills);
          }
        }
      } catch {}
    })();

    return (): void => {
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
        } catch {}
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

      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      const timeout = setTimeout((): void => controller.abort(), FETCH_TIMEOUT_MS);

      setLoading(true);
      setError("");
      setEnhanced("");
      setSurgeryData(null);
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
          const errData = (await res.json().catch((): null => null)) as { detail?: string; error?: string } | null;
          throw new Error(errData?.detail ?? errData?.error ?? `Request failed (${res.status})`);
        }

        const contentType = res.headers.get("content-type") ?? "";
        if (contentType.includes("text/plain")) {
          const prov = res.headers.get("x-provider") ?? "unknown";
          setProvider(prov);
          setDegraded(res.headers.get("x-degraded") === "true");
          if (!res.body) throw new Error("Streaming response has no body");
          const reader = res.body.getReader();
          const decoder = new TextDecoder();
          let accum = "";
          let interrupted = false;
          while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            accum += decoder.decode(value, { stream: true });
            if (accum.includes(STREAM_ERROR_SUFFIX)) {
              interrupted = true;
              accum = accum.split(STREAM_ERROR_SUFFIX)[0];
              break;
            }
            setEnhanced(accum);
          }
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
          const out = data.enhanced_prompt || data.result;
          setEnhanced(out);
          setSurgeryData(data);
          setProvider(data.provider || "unknown");
          setDegraded(data.degraded ?? false);
          saveToHistory(textToEnhance, out, activePosture, data.provider, data);
        }
      } catch (err: unknown) {
        if (err instanceof DOMException && err.name === "AbortError") {
          setError("Enhancement timed out — AI upstream is busy.");
        } else {
          setError(err instanceof Error ? err.message : String(err));
        }
      } finally {
        clearTimeout(timeout);
        setLoading(false);
      }
    },
    [prompt, posture, selectedSkills, saveToHistory]
  );

  const toggleSkill = useCallback((command: string): void => {
    setSelectedSkills((prev: string[]): string[] =>
      prev.includes(command) ? prev.filter((c: string): boolean => c !== command) : [...prev, command]
    );
  }, []);

  const clearSelectedSkills = useCallback((): void => {
    setSelectedSkills([]);
  }, []);

  const handleCopy = useCallback((): void => {
    if (!enhanced) return;
    void navigator.clipboard.writeText(enhanced);
    setCopied(true);
    if (copyTimeoutRef.current) clearTimeout(copyTimeoutRef.current);
    copyTimeoutRef.current = setTimeout((): void => setCopied(false), 2000);
  }, [enhanced]);

  const handleAddChip = useCallback(
    (snippet: string): void => {
      const updated = prompt.trim() ? `${prompt.trim()}\n\n[Constraint: ${snippet}]` : snippet;
      setPrompt(updated);
      void handleEnhance(updated);
    },
    [prompt, handleEnhance]
  );

  const selectHistoryItem = useCallback((item: HistoryItem): void => {
    setPrompt(item.prompt);
    setEnhanced(item.enhanced);
    setPosture(item.posture);
    setProvider(item.provider);
    if (item.surgeryData) setSurgeryData(item.surgeryData);
    setShowHistory(false);
  }, []);

  const toggleHistory = useCallback((): void => {
    setShowHistory((prev: boolean): boolean => !prev);
  }, []);

  return {
    prompt,
    setPrompt,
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
  };
}
