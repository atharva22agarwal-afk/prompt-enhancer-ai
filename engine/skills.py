import json
import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
import numpy as np
from pydantic import BaseModel, Field

logger = logging.getLogger("enhancer.skills")

EXCLUDED_SKILL_DIRS: Set[str] = {"disabled_skills", "swarm_monitor", "swarm_pane"}
STOPWORDS: Set[str] = {
    "the", "and", "for", "with", "that", "this", "from", "into", "your",
    "you", "are", "use", "when", "not", "only", "can", "will", "have",
}
DEFAULT_EMBED_MODEL = os.environ.get("FASTEMBED_MODEL", "BAAI/bge-small-en-v1.5")
SEMANTIC_MIN_SCORE = 0.42
RRF_K = 60
MAX_SKILL_FILE_BYTES = 64 * 1024

_EMBED_MODEL_CACHE: Optional[Any] = None
_EMBED_MODEL_LOCK = threading.Lock()
_EMBED_RETRY_AT = 0.0


def _get_embedding_model() -> Optional[Any]:
    """Lazily loads and caches the local FastEmbed ONNX model once per process."""
    global _EMBED_MODEL_CACHE, _EMBED_RETRY_AT
    if os.environ.get("FASTEMBED_DISABLED", "").lower() in ("1", "true", "yes"):
        return None
    with _EMBED_MODEL_LOCK:
        if _EMBED_MODEL_CACHE is not None:
            return _EMBED_MODEL_CACHE
        if time.monotonic() < _EMBED_RETRY_AT:
            return None
        try:
            from fastembed import TextEmbedding

            _EMBED_MODEL_CACHE = TextEmbedding(model_name=DEFAULT_EMBED_MODEL)
            logger.info(f"Loaded FastEmbed model: {DEFAULT_EMBED_MODEL}")
            return _EMBED_MODEL_CACHE
        except Exception as exc:
            _EMBED_RETRY_AT = time.monotonic() + 60
            logger.warning(f"FastEmbed unavailable ({exc}); falling back to BM25-only retrieval.")
            return None


def _tokenize(text: str) -> List[str]:
    """Extracts normalized alphanumeric tokens (>=2 chars) excluding stopwords."""
    raw = re.findall(r"[a-z0-9]{2,}", text.lower())
    return [tok for tok in raw if tok not in STOPWORDS]


class SkillInfo(BaseModel):
    """Represents a discoverable skill or slash command."""

    id: str = Field(description="Unique identifier slug")
    command: str = Field(description="Slash command or skill tag, e.g. /plan or /multiagent")
    name: str = Field(description="Human-readable skill name")
    description: str = Field(description="Concise summary of when to apply this skill")
    keywords: List[str] = Field(default_factory=list, description="Trigger keywords for relevance matching")
    source: str = Field(default="gemini", description="Origin: custom, user, builtin, or plugin")

def _mentions_skill(prompt_lower: str, skill: SkillInfo) -> bool:
    """Match skill IDs/commands on word boundaries, not substrings."""
    for value in (skill.id.lower(), skill.command.lower().lstrip("/")):
        if re.search(rf"(?<![a-z0-9_-]){re.escape(value)}(?![a-z0-9_-])", prompt_lower):
            return True
    return False




def _sanitize_skill_text(value: str, limit: int) -> str:
    """Removes control characters and neutralizes XML-like brackets before prompt use."""
    cleaned = re.sub(r"[\x00-\x1f\x7f]", " ", value or "")
    cleaned = cleaned.replace("<", "‹").replace(">", "›")
    return " ".join(cleaned.split())[:limit]


def _parse_skill_markdown(skill_file: Path, source: str) -> Optional[SkillInfo]:
    """Extracts SkillInfo from a SKILL.md file's YAML frontmatter or first heading."""
    try:
        resolved = skill_file.resolve(strict=True)
        if resolved.is_symlink() or resolved.stat().st_size > MAX_SKILL_FILE_BYTES:
            return None
        content = resolved.read_text(encoding="utf-8", errors="ignore")
    except OSError as exc:
        logger.debug(f"Could not read skill file {skill_file}: {exc}")
        return None

    folder_id = resolved.parent.name
    if folder_id in EXCLUDED_SKILL_DIRS:
        return None

    name = folder_id.replace("-", " ").replace("_", " ").title()
    description = ""

    frontmatter_match = re.match(r"^---\s*\n(.*?)\n---", content, re.DOTALL)
    if frontmatter_match:
        fm_text = frontmatter_match.group(1)
        name_match = re.search(r"^name:\s*(.+)$", fm_text, re.MULTILINE)
        desc_match = re.search(r"^description:\s*(.+)$", fm_text, re.MULTILINE)
        if name_match:
            raw_name = name_match.group(1).strip().strip("\"'")
            if raw_name:
                name = raw_name
        if desc_match:
            description = desc_match.group(1).strip().strip("\"'")

    if not description:
        body = re.sub(r"^---\s*\n.*?\n---\s*", "", content, count=1, flags=re.DOTALL)
        for line in body.splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                description = stripped[:400]
                break

    if not description:
        description = f"Apply {name} skill guidelines."

    slug = re.sub(r"[^a-z0-9_-]+", "-", folder_id.lower()).strip("-") or "skill"
    safe_name = _sanitize_skill_text(name, 120)
    safe_description = _sanitize_skill_text(description, 500)

    return SkillInfo(
        id=slug,
        command=f"/{slug}",
        name=safe_name,
        description=safe_description,
        keywords=list(dict.fromkeys(_tokenize(f"{slug} {safe_name} {safe_description}")[:24])),
        source=source,
    )


def _load_custom_skills(config_path: Path) -> List[SkillInfo]:
    """Loads user-configurable skills from skills.json."""
    if not config_path.exists():
        return []
    try:
        raw = json.loads(config_path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            return []
        return [SkillInfo(**item) for item in raw if isinstance(item, dict)]
    except Exception as exc:
        logger.warning(f"Failed to load custom skills from {config_path}: {exc}")
        return []


def _discover_gemini_skills(gemini_root: Path) -> List[SkillInfo]:
    """Discovers installed skills from ~/.gemini directories."""
    if not gemini_root.exists():
        return []

    discovered: List[SkillInfo] = []
    search_roots = [
        (gemini_root / "skills", "user"),
        (gemini_root / "antigravity" / "builtin" / "skills", "builtin"),
    ]

    plugins_dir = gemini_root / "config" / "plugins"
    if plugins_dir.exists():
        for plugin_dir in plugins_dir.iterdir():
            if plugin_dir.is_dir():
                skills_subdir = plugin_dir / "skills"
                if skills_subdir.exists():
                    search_roots.append((skills_subdir, f"plugin:{plugin_dir.name}"))

    for root_dir, source in search_roots:
        if not root_dir.exists():
            continue
        root_resolved = root_dir.resolve(strict=True)
        for skill_md in root_dir.rglob("SKILL.md"):
            if any(part in EXCLUDED_SKILL_DIRS for part in skill_md.parts):
                continue
            if skill_md.is_symlink():
                continue
            try:
                resolved = skill_md.resolve(strict=True)
                if root_resolved not in resolved.parents and resolved != root_resolved:
                    continue
                if resolved.stat().st_size > MAX_SKILL_FILE_BYTES:
                    continue
            except OSError:
                continue
            info = _parse_skill_markdown(resolved, source=source)
            if info:
                discovered.append(info)

    return discovered


class SkillRegistry:
    """In-memory hybrid skill registry (BM25 + FastEmbed RRF) merging skills.json and ~/.gemini."""

    def __init__(
        self,
        config_path: Optional[Path] = None,
        gemini_root: Optional[Path] = None,
        enable_semantic: bool = True,
    ) -> None:
        self.config_path = config_path or Path(__file__).resolve().parent.parent / "skills.json"
        self.gemini_root = gemini_root or Path(os.environ.get("GEMINI_HOME", Path.home() / ".gemini"))
        self.enable_semantic = enable_semantic
        self._lock = threading.RLock()
        self._skills: Tuple[SkillInfo, ...] = ()
        self._skill_texts: Tuple[str, ...] = ()
        self._skill_tokens: Tuple[frozenset[str], ...] = ()
        self._bm25: Optional[Any] = None
        self._skill_embeddings: Optional[np.ndarray] = None
        self.reload()

    def reload(self) -> List[SkillInfo]:
        """Reload skills and atomically replace the immutable search snapshot."""
        with self._lock:
            merged: Dict[str, SkillInfo] = {}

            for skill in _discover_gemini_skills(self.gemini_root):
                merged[skill.command.lower()] = skill

            # Custom skills.json overrides discovered skills with the same command
            for skill in _load_custom_skills(self.config_path):
                merged[skill.command.lower()] = skill

            skills = tuple(merged.values())
            texts = tuple(
                f"{s.command} {s.name}: {s.description} {' '.join(s.keywords)}"
                for s in skills
            )
            tokenized_corpus = [_tokenize(text) for text in texts]
            tokens = tuple(frozenset(tokens) for tokens in tokenized_corpus)

            bm25 = None
            if tokenized_corpus:
                try:
                    from rank_bm25 import BM25Okapi

                    bm25 = BM25Okapi(tokenized_corpus)
                except Exception as exc:
                    logger.warning(f"BM25 initialization failed ({exc}); using token overlap fallback.")

            self._skills = skills
            self._skill_texts = texts
            self._skill_tokens = tokens
            self._bm25 = bm25
            self._skill_embeddings = None

            logger.info(f"Loaded {len(skills)} skills into SkillRegistry.")
            return list(skills)

    def _ensure_embeddings(self) -> Optional[np.ndarray]:
        """Lazily embeds skill descriptions using FastEmbed ONNX model."""
        with self._lock:
            if not self.enable_semantic or not self._skills:
                return None
            if self._skill_embeddings is not None:
                return self._skill_embeddings

            model = _get_embedding_model()
            if model is None:
                return None

            try:
                vectors = np.asarray(list(model.embed(self._skill_texts)), dtype=np.float32)
                norms = np.linalg.norm(vectors, axis=1, keepdims=True)
                norms[norms == 0] = 1.0
                self._skill_embeddings = vectors / norms
                return self._skill_embeddings
            except Exception as exc:
                logger.warning(f"Failed to embed skill corpus: {exc}")
                return None

    def list_skills(self, query: str = "") -> List[SkillInfo]:
        """Returns all skills, optionally filtered by a search query."""
        skills = self._skills
        if not query.strip():
            return list(skills)
        q = query.strip().lower()
        return [
            s for s in skills
            if q in s.command.lower() or q in s.name.lower() or q in s.description.lower()
        ]

    def valid_commands(self) -> Set[str]:
        """Returns the canonical set of valid slash commands (lowercase)."""
        skills = self._skills
        return {s.command.lower() for s in skills}

    def resolve_selected_commands(
        self,
        selected_commands: Optional[List[str]],
    ) -> List[str]:
        """Filters user-selected skills to known commands/IDs and canonicalizes them."""
        valid = {s.command.lower() for s in self._skills} | {s.id.lower() for s in self._skills}
        resolved: List[str] = []
        for raw in selected_commands or []:
            value = (raw or "").strip()
            if not value or value.lower() not in valid:
                continue
            command = value if value.startswith("/") else f"/{value}"
            if command.lower() not in {c.lower() for c in resolved}:
                resolved.append(command)
        return resolved

    def _snapshot(self):
        with self._lock:
            return self._skills, self._skill_tokens, self._bm25

    def _hybrid_rank(
        self,
        prompt: str,
        explicit_set: Set[str],
    ) -> List[Tuple[float, Set[str], SkillInfo]]:
        """Ranks skills via BM25 + FastEmbed Reciprocal Rank Fusion (RRF)."""
        skills, tokens, bm25 = self._snapshot()
        if not skills:
            return []

        prompt_lower = prompt.lower()
        query_tokens = _tokenize(prompt_lower)
        query_token_set = set(query_tokens)

        # 1. BM25 lexical scores + exact token-overlap floor (handles tiny corpora where BM25 IDF == 0)
        overlap_counts = np.array(
            [float(len(query_token_set & st)) for st in tokens],
            dtype=np.float64,
        )
        if bm25 is not None and query_tokens:
            raw_bm25 = np.maximum(0.0, np.asarray(bm25.get_scores(query_tokens), dtype=np.float64))
            bm25_scores = raw_bm25 + (overlap_counts * 0.25)
        else:
            bm25_scores = overlap_counts

        # Boost exact command/id mentions in the prompt
        for idx, skill in enumerate(skills):
            if _mentions_skill(prompt_lower, skill):
                bm25_scores[idx] += 5.0

        bm25_ranked = [
            idx for idx in np.argsort(-bm25_scores)
            if bm25_scores[idx] > 0.0
        ]
        bm25_rank_map = {idx: rank for rank, idx in enumerate(bm25_ranked, start=1)}

        # 2. FastEmbed semantic cosine similarity scores
        sem_rank_map: Dict[int, int] = {}
        sem_scores: Optional[np.ndarray] = None
        skill_matrix = self._ensure_embeddings()
        if skill_matrix is not None:
            model = _get_embedding_model()
            if model is not None:
                try:
                    q_vec = np.asarray(next(model.embed([prompt])), dtype=np.float32)
                    q_norm = np.linalg.norm(q_vec)
                    if q_norm > 0:
                        q_vec = q_vec / q_norm
                    sem_scores = skill_matrix @ q_vec
                    sem_ranked = [
                        idx for idx in np.argsort(-sem_scores)
                        if float(sem_scores[idx]) >= SEMANTIC_MIN_SCORE
                    ]
                    sem_rank_map = {idx: rank for rank, idx in enumerate(sem_ranked, start=1)}
                except Exception as exc:
                    logger.warning(f"FastEmbed query embedding failed: {exc}")

        # 3. Reciprocal Rank Fusion (RRF)
        results: List[Tuple[float, Set[str], SkillInfo]] = []
        for idx, skill in enumerate(skills):
            if skill.command.lower() in explicit_set or skill.id.lower() in explicit_set:
                continue

            b_rank = bm25_rank_map.get(idx)
            s_rank = sem_rank_map.get(idx)
            if b_rank is None and s_rank is None:
                continue

            rrf = 0.0
            if b_rank is not None:
                rrf += 1.0 / (RRF_K + b_rank)
            if s_rank is not None:
                rrf += 1.0 / (RRF_K + s_rank)
            if skill.source == "custom" and (b_rank is not None or s_rank is not None):
                rrf += 0.004  # Gentle tie-breaker for curated core commands

            matched_tokens = query_token_set & tokens[idx]
            results.append((rrf, matched_tokens, skill))

        results.sort(key=lambda item: item[0], reverse=True)
        return results

    def select_relevant(
        self,
        prompt: str,
        selected_commands: Optional[List[str]] = None,
        max_skills: int = 12,
    ) -> List[SkillInfo]:
        """Selects explicitly requested skills plus top hybrid-ranked skills."""
        skills = self._skills
        explicit_set = {c.strip().lower() for c in (selected_commands or []) if c.strip()}
        explicit_skills = [
            s for s in skills
            if s.command.lower() in explicit_set or s.id.lower() in explicit_set
        ]

        ranked = self._hybrid_rank(prompt, explicit_set)
        remaining_slots = max(0, max_skills - len(explicit_skills))
        return explicit_skills + [s for _, _, s in ranked[:remaining_slots]]

    def auto_match_skills(
        self,
        prompt: str,
        selected_commands: Optional[List[str]] = None,
        max_auto: int = 3,
    ) -> List[SkillInfo]:
        """Returns selected skills plus up to max_auto non-redundant hybrid matches only when required."""
        skills = self._skills
        tokens = self._skill_tokens
        prompt_lower = prompt.lower()
        query_token_set = set(_tokenize(prompt_lower))
        explicit_set = {c.strip().lower() for c in (selected_commands or []) if c.strip()}

        explicit_skills: List[SkillInfo] = []
        covered_tokens: Set[str] = set()
        for idx, skill in enumerate(skills):
            if skill.command.lower() in explicit_set or skill.id.lower() in explicit_set:
                explicit_skills.append(skill)
                covered_tokens.update(query_token_set & tokens[idx])

        ranked = self._hybrid_rank(prompt, explicit_set)
        if not ranked:
            return explicit_skills

        auto_chosen: List[SkillInfo] = []
        top_score = ranked[0][0]

        for rrf_score, matched_tokens, skill in ranked:
            if len(auto_chosen) >= max_auto:
                break
            is_explicit_mention = _mentions_skill(prompt_lower, skill)
            # Require either strong BM25+Semantic agreement or explicit/dense match
            strong_match = rrf_score >= (1.0 / (RRF_K + 10)) or len(matched_tokens) >= 2 or is_explicit_mention
            if not strong_match:
                continue

            novel_tokens = matched_tokens - covered_tokens
            if not auto_chosen and not explicit_skills:
                auto_chosen.append(skill)
                covered_tokens.update(matched_tokens)
            elif is_explicit_mention or len(novel_tokens) >= 2 or (rrf_score >= top_score * 0.85 and len(novel_tokens) >= 1):
                auto_chosen.append(skill)
                covered_tokens.update(matched_tokens)

        return explicit_skills + auto_chosen

    def build_prompt_context(
        self,
        prompt: str,
        selected_commands: Optional[List[str]] = None,
        max_skills: int = 12,
    ) -> str:
        """Builds a compact system prompt section describing relevant skills."""
        requested = self.resolve_selected_commands(selected_commands)
        candidates = self.select_relevant(prompt, selected_commands=requested, max_skills=max_skills)
        if not candidates and not requested:
            return ""

        lines = [
            "## Available Skills & Slash Commands (Use 0, 1, or Multiple ONLY When Required)",
            "You know the user's installed skills and slash commands. Apply strict selectivity:",
            "- **0 skills**: If the request is simple, factual, or self-contained, do NOT add any slash command.",
            "- **1 skill**: If one skill cleanly covers the task, place that single bare slash command on the first line (e.g. `/plan`).",
            "- **Multiple skills (2–3 max)**: ONLY when the task genuinely spans multiple distinct workflows (for example: planning + parallel agents `/plan /multiagent`, or UI design + live browser verification `/frontend-design /browser`). Place them space-separated on the very first line, NEVER wrapped in parentheses, and NEVER stack redundant/synonymous skills for the same capability.",
        ]
        if requested:
            joined = " ".join(requested)
            lines.append(f"MANDATORY USER-SELECTED SKILLS (must appear at the very start without parentheses): {joined}")

        for skill in candidates:
            lines.append(f"- `{skill.command}` ({skill.name}): {skill.description}")

        return "\n".join(lines)


skill_registry = SkillRegistry()
