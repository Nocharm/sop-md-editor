"""AI 층의 경계를 소스로 본다 — 망으로 나가는 곳은 client.py 하나, 그것을 부르는 곳은 llm.py 하나, 외부 모델 · SDK · MCP는 코드에도 의존성에도 없다."""

import ast
import hashlib
from pathlib import Path

from app.ai import llm

APP = Path(__file__).resolve().parents[2] / "app"
BACKEND = APP.parent
BANNED_PACKAGES = {"anthropic", "openai", "mcp", "litellm", "langchain", "langchain_openai", "cohere", "mistralai", "ollama", "google.generativeai", "google.genai", "vertexai", "boto3"}
NETWORK_MODULES = {"http.client", "urllib.request", "socket", "httpx", "httpx2", "requests", "aiohttp"}


def read_imports(path: Path) -> set[str]:
    """파일이 들이는 모듈 이름 — import x.y · from x.y import z(둘 다 x.y와 x.y.z를 낸다)."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module)
            found.update(f"{node.module}.{alias.name}" for alias in node.names)
    return found


def list_app_files() -> list[Path]:
    return sorted(path for path in APP.rglob("*.py") if "__pycache__" not in path.parts)


def test_only_client_py_knows_the_chat_completions_path_and_calls_the_network_for_ai() -> None:
    mentions = [path.relative_to(APP).as_posix() for path in list_app_files() if "chat/completions" in path.read_text(encoding="utf-8")]
    ai_network = {
        path.relative_to(APP).as_posix(): sorted(read_imports(path) & NETWORK_MODULES)
        for path in sorted((APP / "ai").glob("*.py"))
        if read_imports(path) & NETWORK_MODULES
    }

    assert mentions == ["ai/client.py"]
    assert ai_network == {"ai/client.py": ["http.client", "socket"]}, "app/ai/ must reach the network only through client.py (http.client)"


def test_only_llm_py_calls_call_chat_and_only_llm_and_admin_import_the_client() -> None:
    callers, importers = [], []
    for path in list_app_files():
        relative = path.relative_to(APP).as_posix()
        text = path.read_text(encoding="utf-8")
        if relative != "ai/client.py" and "call_chat" in text:
            callers.append(relative)
        if "app.ai.client" in read_imports(path):
            importers.append(relative)

    assert callers == ["ai/llm.py"], "call_chat may be used only in app/ai/llm.py — go through llm.ask_model"
    assert importers == ["ai/admin_router.py", "ai/llm.py"]  # admin_router는 설정 꼴(AiEndpoint)만 들인다


def test_no_outside_model_sdk_in_the_code_or_the_requirements() -> None:
    imported = {name for path in list_app_files() for name in read_imports(path)}
    leaks = sorted(name for name in imported if any(name == banned or name.startswith(f"{banned}.") for banned in BANNED_PACKAGES))
    requirements = "\n".join((BACKEND / name).read_text(encoding="utf-8").lower() for name in ("requirements.txt", "requirements-dev.txt"))
    listed = sorted(banned for banned in BANNED_PACKAGES if banned.split(".")[0].replace("_", "-") in requirements)

    assert (leaks, listed) == ([], []), "outside models, SDKs and MCP never enter this repo (only the company model through app/ai/client.py)"


def test_the_prompts_are_the_files_that_have_a_version() -> None:
    assert sorted(path.name for path in (APP / "ai" / "prompts").iterdir()) == ["check.md", "correct.md", "terms.md", "translate.md"] == sorted(f"{name}.md" for name in llm.PROMPT_VERSIONS)


PROMPT_PRINTS = {("translate", 2): "2d8c23fb585b", ("check", 2): "4420ad7771de", ("correct", 2): "fbbab77223e9", ("terms", 1): "a6a484dd8b01"}  # (파일, 판) → 글의 지문


def test_a_changed_prompt_gets_a_new_version() -> None:
    """판 번호는 번역 확인의 결과와 함께 남는다(D83) — 같은 번호면 같은 글이어야 한다."""
    prints = {(name, version): hashlib.sha256(llm.load_prompt(name).encode()).hexdigest()[:12] for name, version in llm.PROMPT_VERSIONS.items()}

    assert prints == PROMPT_PRINTS, "a prompt changed — raise its number in app/ai/llm.py PROMPT_VERSIONS and write the new print here"


PURE_MODULES = ("segments", "replies", "targets", "payloads", "insert", "check_replies", "help_payloads", "help_replies")
PURE_IMPORTS = (
    "app.dialect", "app.pairs.check", "app.pairs.numbers", "app.pairs.units", "app.pairs.verdicts", "app.pairs.wrong_lang", "app.pairs.excerpts", "app.pairs.facts",
    "app.templates.numbering", "app.templates.rules", "app.text_input", "app.pdf.glyphs", "app.checks.report_schemas", "markdown_it", *(f"app.ai.{name}" for name in PURE_MODULES),
)  # report_schemas는 보고서의 꼴일 뿐이다 — 도움은 이미 낸 보고서에서 물을 것을 고른다


def test_choosing_checking_and_inserting_drafts_stay_pure() -> None:
    """초안의 판정은 DB · 망 없이 — 잠그지 않고 스레드에서 돌고, 시험이 원문만 주고 본다."""
    for name in PURE_MODULES:
        for found in read_imports(APP / "ai" / f"{name}.py"):
            is_own = found.startswith(("app.", "markdown_it", "fastapi", "sqlalchemy", "pydantic"))
            assert not is_own or found.startswith(PURE_IMPORTS), f"app/ai/{name}.py imports {found} — keep DB, network and settings in drafts.py and views.py"
        assert not read_imports(APP / "ai" / f"{name}.py") & NETWORK_MODULES
