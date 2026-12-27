from pathlib import Path
from fastapi.testclient import TestClient

from engine.skills import SkillRegistry, SkillInfo, skill_registry
from engine.guardrails import validate_leading_skills, filter_stream
from engine.provider import build_system_prompt, adapter
from server import app


def test_skill_registry_loads_custom_and_gemini_skills(tmp_path: Path) -> None:
    """Verifies SkillRegistry merges custom skills.json and discovered SKILL.md files."""
    custom_json = tmp_path / "skills.json"
    custom_json.write_text(
        '[{"id": "plan", "command": "/plan", "name": "Plan", "description": "Plan first", "keywords": ["plan"]}]',
        encoding="utf-8",
    )

    gemini_root = tmp_path / ".gemini"
    skill_dir = gemini_root / "skills" / "my-helper"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: My Helper\ndescription: Helps with database migrations.\n---\nBody text.\n",
        encoding="utf-8",
    )

    registry = SkillRegistry(config_path=custom_json, gemini_root=gemini_root, enable_semantic=False)
    skills = registry.list_skills()
    commands = {s.command for s in skills}

    assert "/plan" in commands
    assert "/my-helper" in commands


def test_select_relevant_prioritizes_explicit_and_matching_skills(tmp_path: Path) -> None:
    """Verifies explicit selected_commands and keyword-matched skills are included."""
    custom_json = tmp_path / "skills.json"
    custom_json.write_text(
        '[{"id": "plan", "command": "/plan", "name": "Plan", "description": "Plan first", "keywords": ["architecture"]},'
        '{"id": "multiagent", "command": "/multiagent", "name": "Multi-Agent", "description": "Parallel agents", "keywords": ["parallel"]}]',
        encoding="utf-8",
    )
    registry = SkillRegistry(config_path=custom_json, gemini_root=tmp_path / ".gemini", enable_semantic=False)

    selected = registry.select_relevant("design a new architecture", selected_commands=["/multiagent"])
    commands = [s.command for s in selected]
    assert "/multiagent" in commands
    assert "/plan" in commands


def test_build_system_prompt_includes_skills_context() -> None:
    """Verifies build_system_prompt injects available and selected skills without parentheses."""
    sys_prompt = build_system_prompt("architect", prompt="create a plan for multiagent system", selected_skills=["/plan"])
    assert "Available Skills & Slash Commands" in sys_prompt
    assert "/plan" in sys_prompt
    assert "(/plan)" not in sys_prompt


def test_offline_fallback_honors_selected_skills() -> None:
    """Verifies deterministic fallback prepends bare slash commands without parentheses."""
    out = adapter._offline_fast_enhance("build a REST API", "architect", selected_skills=["/plan", "/multiagent"])
    assert out.startswith("/plan /multiagent")
    assert "(/plan)" not in out


def test_offline_fallback_auto_injects_matching_ui_skills() -> None:
    """Verifies deterministic fallback auto-injects relevant skills without parentheses."""
    out = adapter._offline_fast_enhance(
        "Review the responsive frontend web design, CSS grid layout, typography, and color theory",
        "architect",
    )
    assert out.startswith("/")
    assert "(/" not in out


def test_auto_match_multi_skill_only_when_required(tmp_path: Path) -> None:
    """Verifies 0 skills for simple prompts, 1 for single-domain, and multiple only for multi-domain."""
    custom_json = tmp_path / "skills.json"
    custom_json.write_text(
        '['
        '{"id": "plan", "command": "/plan", "name": "Plan", "description": "Plan architecture", "keywords": ["plan", "architecture", "roadmap", "design"]},'
        '{"id": "multiagent", "command": "/multiagent", "name": "Multi-Agent", "description": "Parallel agents", "keywords": ["parallel", "agents", "swarm", "delegate"]},'
        '{"id": "browser", "command": "/browser", "name": "Browser", "description": "Live browser UI testing", "keywords": ["browser", "playwright", "click", "localhost"]},'
        '{"id": "plan-dup", "command": "/plan-dup", "name": "Plan Dup", "description": "Redundant plan", "keywords": ["plan", "architecture", "roadmap", "design"]}'
        ']',
        encoding="utf-8",
    )
    registry = SkillRegistry(config_path=custom_json, gemini_root=tmp_path / ".gemini", enable_semantic=False)

    # 1. Simple prompt -> 0 skills
    simple = registry.auto_match_skills("what is the capital of france")
    assert simple == []

    # 2. Single-domain prompt -> 1 skill (redundant duplicate skipped)
    single = registry.auto_match_skills("plan the system architecture roadmap and design")
    assert [s.command for s in single] == ["/plan"]

    # 3. Multi-domain prompt -> multiple distinct skills
    multi = registry.auto_match_skills(
        "plan the architecture roadmap, delegate across parallel agents, and test on localhost in the browser"
    )
    multi_cmds = [s.command for s in multi]
    assert len(multi_cmds) >= 2
    assert "/plan" in multi_cmds
    assert "/multiagent" in multi_cmds
    assert "/browser" in multi_cmds


def test_api_skills_endpoint() -> None:
    """Verifies GET /api/skills returns skills list and supports search filtering."""
    client = TestClient(app)
    res = client.get("/api/skills")
    assert res.status_code == 200
    data = res.json()
    assert data["total"] >= 1
    commands = {s["command"] for s in data["skills"]}
    assert "/plan" in commands
    assert "/multiagent" in commands

    filtered = client.get("/api/skills?q=multiagent")
    assert filtered.status_code == 200
    assert any(s["command"] == "/multiagent" for s in filtered.json()["skills"])


def test_health_endpoints() -> None:
    """Verifies /health, /api/health, and /v1/models return 200 OK."""
    client = TestClient(app)
    for path in ("/health", "/api/health"):
        res = client.get(path)
        assert res.status_code == 200
        assert res.json()["status"] == "ok"

    models_res = client.get("/v1/models")
    assert models_res.status_code == 200
    assert models_res.json()["object"] == "list"
    assert len(models_res.json()["data"]) >= 1


def test_validate_leading_skills_strips_hallucinations_and_parens() -> None:
    """Verifies validate_leading_skills unwraps parens, removes fake commands, and caps at 3."""
    valid = {"/plan", "/multiagent", "/browser", "/boost"}
    cleaned, applied = validate_leading_skills("(/plan) /hallucinated /multiagent\nBuild the app", valid)
    assert cleaned == "/plan /multiagent\nBuild the app"
    assert applied == ["/plan", "/multiagent"]

    only_fake, applied_fake = validate_leading_skills("/does-not-exist\nJust answer directly", valid)
    assert only_fake == "Just answer directly"
    assert applied_fake == []


def test_filter_stream_validates_leading_skills_and_preserves_newline() -> None:
    """Verifies streaming filter strips fake slash commands without breaking line breaks."""
    chunks = ["/plan /fake-cmd\n", "# Architecture Plan\n", "Step 1"]
    out = "".join(filter_stream(chunks, valid_commands={"/plan", "/multiagent"}))
    assert out == "/plan\n# Architecture Plan\nStep 1"


def test_hybrid_fastembed_and_bm25_on_live_registry() -> None:
    """Verifies real BM25 + FastEmbed RRF ranking runs cleanly on the loaded skill registry."""
    matches = skill_registry.select_relevant("debug a slow python web app in chrome browser")
    assert len(matches) >= 1
    assert any(m.command in {"/browser", "/boost", "/systematic-debugging", "/dogfood"} for m in matches)


def test_word_boundary_skill_matching_does_not_trigger_substrings(tmp_path):
    custom_json = tmp_path / "skills.json"
    custom_json.write_text(
        '[{"id": "plan", "command": "/plan", "name": "Plan", "description": "Plan architecture", "keywords": ["plan"]}]',
        encoding="utf-8",
    )
    registry = SkillRegistry(config_path=custom_json, gemini_root=tmp_path / ".gemini", enable_semantic=False)
    assert registry.auto_match_skills("explain the airplane") == []


def test_leading_skill_cap_is_three(tmp_path):
    valid = {"/a", "/b", "/c", "/d"}
    cleaned, applied = validate_leading_skills("/a /b /c /d\nBody", valid)
    assert cleaned == "/a /b /c\nBody"
    assert applied == ["/a", "/b", "/c"]
