"""Security tests for SKILL.md discovery and skill selection."""

from engine.skills import SkillRegistry


def _write_skill(root, folder: str, content: str):
    skill_dir = root / "skills" / folder
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(content, encoding="utf-8")


def test_discovers_clean_skill_and_filters_unknown_selection(tmp_path):
    _write_skill(tmp_path, "safe-skill", "---\nname: Safe Skill\ndescription: Does safe things\n---\n\nBody")
    registry = SkillRegistry(gemini_root=tmp_path, enable_semantic=False)
    assert "/safe-skill" in registry.valid_commands()
    assert registry.resolve_selected_commands(["/safe-skill", "/missing", "safe-skill"]) == ["/safe-skill"]


def test_oversized_skill_file_is_skipped(tmp_path):
    _write_skill(tmp_path, "huge", "---\nname: Huge\ndescription: " + "x" * (64 * 1024 + 100) + "\n---\n")
    registry = SkillRegistry(gemini_root=tmp_path, enable_semantic=False)
    assert "/huge" not in registry.valid_commands()


def test_control_chars_and_brackets_are_sanitized(tmp_path):
    _write_skill(
        tmp_path,
        "evil",
        "---\nname: Bad <script>\x00name\ndescription: Line one <b>bold</b>\n---\n",
    )
    registry = SkillRegistry(gemini_root=tmp_path, enable_semantic=False)
    skill = next(s for s in registry.list_skills() if s.command == "/evil")
    assert "\x00" not in skill.name
    assert "<" not in skill.name and ">" not in skill.name
    assert "&lt;script&gt;" in skill.name
    assert "<b>" not in skill.description and "</b>" not in skill.description
    assert "&lt;b&gt;" in skill.description
