import re
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

PostureType = Literal["architect", "razor", "maverick"]
EnhanceMode = Literal["fast", "surgery"]

SKILL_ID_RE = re.compile(r"^/?[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")
MAX_SELECTED_SKILLS = 3


class EnhanceRequest(BaseModel):
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=16000,
        description="The raw prompt to enhance",
    )
    posture: PostureType = Field(default="architect", description="Enhancement posture style")
    mode: EnhanceMode = Field(default="fast", description="fast for streaming/text or surgery for structured Pydantic analysis")
    stream: bool = Field(default=False, description="Whether to stream the output")
    selected_skills: List[str] = Field(
        default_factory=list,
        max_length=MAX_SELECTED_SKILLS,
        description="Explicitly selected skill slash commands to inject, e.g. ['/plan', '/multiagent']",
    )

    @field_validator("selected_skills")
    @classmethod
    def normalize_selected_skills(cls, values: List[str]) -> List[str]:
        """Deduplicate, normalize leading '/', and reject malformed skill IDs."""
        seen: set[str] = set()
        normalized: List[str] = []
        for raw in values:
            value = (raw or "").strip().lower()
            if not SKILL_ID_RE.match(value):
                raise ValueError(f"Invalid skill ID: {raw!r}")
            command = value if value.startswith("/") else f"/{value}"
            key = command.lower()
            if key not in seen:
                seen.add(key)
                normalized.append(command)
        return normalized


class DynamicChip(BaseModel):
    label: str = Field(description="Short, punchy 3-6 word constraint chip, e.g. '+ Target Node.js 22 LTS'")
    prompt_snippet: str = Field(description="Exact constraint text injected if clicked")


class IntentDiagnosis(BaseModel):
    domain: str = Field(description="Detected domain, e.g. Technical/Systems, Narrative, Business, Analytical")
    reasoning_demand: str = Field(description="Factual, Multi-step, Analytical, or Generative")
    clarity_score: float = Field(
        ge=0.0,
        le=1.0,
        description="0.0 to 1.0 assessment of original prompt completeness",
    )


class SurgeryResponse(BaseModel):
    result: str = Field(default="", description="The enhanced prompt text")
    enhanced_prompt: str = Field(description="The final, production-ready enhanced prompt text without chatter")
    clarifying_chips: List[DynamicChip] = Field(default_factory=list, description="Top 3 high-impact dynamic clarifying chips for this specific prompt")
    intent: IntentDiagnosis = Field(description="Diagnosis of user intent and domain")
    pruned_filler: List[str] = Field(default_factory=list, description="Specific filler words, conversational apologies, or fluff pruned")
    injected_clauses: List[str] = Field(default_factory=list, description="Specific technical constraints, roles, or structure added")
    rationale: str = Field(default="", description="1-2 sentence engineering justification of what was changed and why")
    applied_skills: List[str] = Field(default_factory=list, description="Skill slash commands injected or recommended for this prompt")
    provider: str = Field(default="gemini", description="AI provider that generated this response")
    degraded: bool = Field(default=False, description="True when a fallback or offline provider produced the response")
    posture: PostureType = Field(default="architect", description="Active posture used")
