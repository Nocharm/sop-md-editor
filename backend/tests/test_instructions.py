"""작업 지시문(CLAUDE.md · .claude/rules) — 폴더 지시문이 다시 불어나지 않는지, 규칙 파일의 paths가 있는 파일에 맞는지. 무늬가 아무 파일에도 맞지 않으면 그 규칙은 말없이 실리지 않는다."""

import re
from itertools import product
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
RULES_DIR = ROOT / ".claude" / "rules"
MAX_LINES = 200  # 폴더 CLAUDE.md의 줄 수 — 길면 뒤의 규칙이 묻힌다
MAX_CHARS = 40_000  # 파일을 읽을 때 실리는 지시문은 200K 창에서 여기까지만 실리고 나머지는 잘린다


def expand_braces(pattern: str) -> list[str]:
    parts = re.split(r"\{([^{}]*)\}", pattern)  # 짝수 자리는 그대로, 홀수 자리는 고를 것들
    return ["".join(picked) for picked in product(*(part.split(",") if index % 2 else [part] for index, part in enumerate(parts)))]


def read_paths(rule: Path) -> list[str]:
    head = re.match(r"---\n(.*?)\n---\n", rule.read_text(encoding="utf-8"), re.S)
    assert head, f"{rule.name} has no front matter — without paths it loads in every session"
    return [path for pattern in yaml.safe_load(head[1])["paths"] for path in expand_braces(pattern)]


def list_rules() -> list[Path]:
    return sorted(RULES_DIR.rglob("*.md"))


def test_instruction_files_stay_short_enough_to_load_whole() -> None:
    folders = [ROOT / "CLAUDE.md", *(ROOT / name / "CLAUDE.md" for name in ("backend", "frontend", "desktop"))]
    long = [path.relative_to(ROOT).as_posix() for path in folders if len(path.read_text(encoding="utf-8").splitlines()) > MAX_LINES]
    cut = [path.relative_to(ROOT).as_posix() for path in (*folders, *list_rules()) if len(path.read_text(encoding="utf-8")) > MAX_CHARS]
    assert (long, cut) == ([], []), "move what belongs to one module into its file under .claude/rules/"


def test_every_rule_path_matches_a_file() -> None:
    dead = [f"{rule.name}: {path}" for rule in list_rules() for path in read_paths(rule) if not any(ROOT.glob(path + "/*" if path.endswith("/**") else path))]
    assert not dead, "these patterns match nothing, so the rule never loads for them: " + ", ".join(dead)


def test_folder_instructions_name_every_rule_file() -> None:
    """이 저장소 밖에서 연 세션은 규칙이 저절로 실리지 않는다 — 폴더 지시문의 표가 유일한 길잡이다."""
    unnamed = [f"{folder}/{rule.name}" for folder in ("backend", "frontend") for rule in (RULES_DIR / folder).glob("*.md") if f"`{rule.name}`" not in (ROOT / folder / "CLAUDE.md").read_text(encoding="utf-8")]
    assert not unnamed, f"add these to the table in the folder's CLAUDE.md: {unnamed}"
