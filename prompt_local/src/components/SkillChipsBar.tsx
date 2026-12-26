"use client";

import React, { useState, useMemo } from "react";
import { Terminal, Search, X } from "lucide-react";
import type { SkillInfo } from "../types/enhancer";

interface SkillChipsBarProps {
  skills: SkillInfo[];
  selectedSkills: string[];
  onToggleSkill: (command: string) => void;
  onClearSkills: () => void;
}

const CORE_COMMANDS = new Set(["/plan", "/multiagent", "/teamwork", "/boost", "/grill-me", "/goal"]);

export function SkillChipsBar({
  skills,
  selectedSkills,
  onToggleSkill,
  onClearSkills,
}: SkillChipsBarProps): React.JSX.Element {
  const [searchOpen, setSearchOpen] = useState<boolean>(false);
  const [query, setQuery] = useState<string>("");

  const coreSkills = useMemo((): SkillInfo[] => {
    const core = skills.filter((s: SkillInfo): boolean => CORE_COMMANDS.has(s.command.toLowerCase()));
    return core.length > 0 ? core : skills.slice(0, 6);
  }, [skills]);

  const filteredSkills = useMemo((): SkillInfo[] => {
    const q = query.trim().toLowerCase();
    if (!q) return skills.slice(0, 24);
    return skills
      .filter(
        (s: SkillInfo): boolean =>
          s.command.toLowerCase().includes(q) ||
          s.name.toLowerCase().includes(q) ||
          s.description.toLowerCase().includes(q),
      )
      .slice(0, 24);
  }, [skills, query]);

  return (
    <div className="space-y-2 pt-1 border-t border-gray-100">
      <div className="flex items-center justify-between">
        <span className="text-[11px] font-semibold text-gray-500 uppercase tracking-wider flex items-center gap-1">
          <Terminal className="w-3 h-3" />
          Skills &amp; Slash Commands ({skills.length} loaded)
        </span>
        <div className="flex items-center gap-2">
          {selectedSkills.length > 0 && (
            <button
              type="button"
              onClick={onClearSkills}
              className="text-[10px] text-gray-500 hover:text-red-600 flex items-center gap-0.5 cursor-pointer"
            >
              <X className="w-3 h-3" />
              Clear ({selectedSkills.length})
            </button>
          )}
          <button
            type="button"
            onClick={(): void => setSearchOpen((prev: boolean): boolean => !prev)}
            className="text-[11px] text-blue-600 hover:text-blue-700 font-medium flex items-center gap-1 cursor-pointer"
          >
            <Search className="w-3 h-3" />
            {searchOpen ? "Hide All" : "Browse All"}
          </button>
        </div>
      </div>

      <div className="flex flex-wrap gap-1.5">
        {coreSkills.map((skill: SkillInfo): React.JSX.Element => {
          const active = selectedSkills.includes(skill.command);
          return (
            <button
              key={skill.command}
              type="button"
              title={skill.description}
              onClick={(): void => onToggleSkill(skill.command)}
              className={`text-xs px-2.5 py-1 rounded-lg border transition-colors cursor-pointer font-mono ${
                active
                  ? "bg-indigo-600 text-white border-indigo-600 shadow-xs"
                  : "bg-gray-50 hover:bg-indigo-50 hover:text-indigo-700 hover:border-indigo-200 border-gray-200 text-gray-700"
              }`}
            >
              {skill.command}
            </button>
          );
        })}
      </div>

      {searchOpen && (
        <div className="p-2.5 bg-gray-50 rounded-xl border border-gray-200 space-y-2">
          <input
            type="text"
            value={query}
            onChange={(e: React.ChangeEvent<HTMLInputElement>): void => setQuery(e.target.value)}
            placeholder="Search installed ~/.gemini skills..."
            className="w-full text-xs px-2.5 py-1.5 bg-white border border-gray-200 rounded-lg focus:outline-none focus:border-indigo-400"
          />
          <div className="max-h-40 overflow-y-auto flex flex-wrap gap-1.5">
            {filteredSkills.map((skill: SkillInfo): React.JSX.Element => {
              const active = selectedSkills.includes(skill.command);
              return (
                <button
                  key={skill.command}
                  type="button"
                  title={skill.description}
                  onClick={(): void => onToggleSkill(skill.command)}
                  className={`text-[11px] px-2 py-0.5 rounded-md border transition-colors cursor-pointer font-mono ${
                    active
                      ? "bg-indigo-600 text-white border-indigo-600"
                      : "bg-white hover:bg-indigo-50 text-gray-700 border-gray-200"
                  }`}
                >
                  {skill.command}
                </button>
              );
            })}
            {filteredSkills.length === 0 && (
              <span className="text-[11px] text-gray-400 py-1">No matching skills found.</span>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
