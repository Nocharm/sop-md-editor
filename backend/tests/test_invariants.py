"""저장소 불변식 — 업무 규칙 거절(raise_rule)과 검사(Issue)의 코드마다 화면 문구가 en · ko 두 쪽에 있고, 문구의 {이름}은 그 코드가 보내는 값이다."""

import ast
import re
from typing import get_args
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
APP_DIR = BACKEND_DIR / "app"
MESSAGES_FILE = BACKEND_DIR.parent / "frontend" / "src" / "lib" / "i18n-messages.ts"
MESSAGES_PATH = "frontend/src/lib/i18n-messages.ts"  # 실패 글에 적는 저장소 경로
MESSAGE_TABLES = {"en": "EN", "ko": "KO"}  # 화면 언어 → i18n-messages.ts의 const 이름
_MESSAGE_RE = re.compile(r'"([^"\\]+)":\s*"((?:[^"\\]|\\.)*)"')
_PLACEHOLDER_RE = re.compile(r"\{([A-Za-z0-9_]+)\}")


@dataclass(frozen=True)
class CodeUse:
    prefix: str  # 문구 키 머리 — rule(거절) · check(검사)
    code: str | None  # None = 글자가 아닌 식이라 읽지 못했다
    args: frozenset[str] | None  # 문구에 끼울 수 있는 이름, None = 식이라 모른다
    where: str


def _read_call_name(call: ast.Call) -> str | None:
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return None


def _pick_arg(call: ast.Call, position: int, keyword: str) -> ast.expr | None:
    if len(call.args) > position:
        return call.args[position]
    return next((item.value for item in call.keywords if item.arg == keyword), None)


def _read_literal(node: ast.expr | None) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _read_dict_keys(node: ast.expr | None) -> frozenset[str] | None:
    if node is None:
        return frozenset()
    if isinstance(node, ast.Dict) and all(isinstance(key, ast.Constant) and isinstance(key.value, str) for key in node.keys):
        return frozenset(key.value for key in node.keys if isinstance(key, ast.Constant))
    return None


def _read_rule_args(call: ast.Call) -> frozenset[str] | None:
    names = [item.arg for item in call.keywords]
    if None in names:  # **context — 이름을 모른다
        return None
    return frozenset(name for name in names if name not in (None, "status", "code"))


def iter_code_uses() -> Iterator[CodeUse]:
    """app/ 아래 raise_rule(status, code, **context)의 둘째 인자와 Issue(code, severity, line, args, …)의 첫 인자."""
    for path in sorted(APP_DIR.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = _read_call_name(node)
            where = f"backend/{path.relative_to(BACKEND_DIR).as_posix()}:{node.lineno}"
            if name == "raise_rule":
                yield CodeUse("rule", _read_literal(_pick_arg(node, 1, "code")), _read_rule_args(node), where)
            elif name == "Issue":
                yield CodeUse("check", _read_literal(_pick_arg(node, 0, "code")), _read_dict_keys(_pick_arg(node, 3, "args")), where)


def read_messages(table: str) -> dict[str, str]:
    text = MESSAGES_FILE.read_text(encoding="utf-8")
    start = text.index(f"const {table}: Record<string, string> = {{")
    end = text.index("\n};", start)
    return dict(_MESSAGE_RE.findall(text[start:end]))


def test_code_collector_reads_the_app() -> None:
    codes = {(use.prefix, use.code) for use in iter_code_uses()}
    assert {("rule", "version_conflict"), ("rule", "not_author"), ("check", "raw_html"), ("check", "glyph_missing")} <= codes


def test_rule_codes_have_messages() -> None:
    uses = list(iter_code_uses())
    opaque = [use.where for use in uses if use.code is None]
    assert not opaque, "write the code as a string literal so tests/test_invariants.py can read it: " + ", ".join(opaque)
    tables = {lang: read_messages(table) for lang, table in MESSAGE_TABLES.items()}
    missing: dict[str, tuple[list[str], str]] = {}
    for use in uses:
        key = f"{use.prefix}.{use.code}"
        langs = [lang for lang, messages in tables.items() if key not in messages]
        if langs and key not in missing:
            missing[key] = (langs, use.where)
    problems = [
        f"add {key} to {MESSAGES_PATH} (en and ko) — missing in {', '.join(langs)}; used at {where}"
        for key, (langs, where) in sorted(missing.items())
    ]
    assert not problems, "\n".join(problems)


def test_messages_fill_only_args_the_code_sends() -> None:
    """문구의 {이름}은 그 코드를 내는 모든 자리가 보내는 값이어야 한다 — 아니면 화면에 {이름}이 글자 그대로 보인다."""
    tables = {lang: read_messages(table) for lang, table in MESSAGE_TABLES.items()}
    problems: list[str] = []
    for use in iter_code_uses():
        if use.code is None or use.args is None:
            continue
        key = f"{use.prefix}.{use.code}"
        for lang, messages in tables.items():
            extra = set(_PLACEHOLDER_RE.findall(messages.get(key, ""))) - use.args
            if extra:
                names = ", ".join(sorted(extra))
                problems.append(f"{lang} {key} shows {{{names}}} but {use.where} does not send it — drop it from {MESSAGES_PATH} or pass it there")
    assert not problems, "\n".join(problems)


def test_word_report_codes_have_messages() -> None:
    """Word 들여오기 보고의 코드(읽기의 audit.REPORT_LEVELS · 고름의 compose.CHOICE_REPORT_LEVELS · 다시 들여오기의 reimport.REIMPORT_REPORT_LEVELS)마다 import.<code> 문구가
    en · ko에 있고, 끼우는 값은 ReportItem의 text · count와 그 언어의 이름(lang)뿐이다."""
    from app.imports.compose import CHOICE_REPORT_LEVELS
    from app.imports.reimport import REIMPORT_REPORT_LEVELS
    from app.word.audit import REPORT_LEVELS

    codes = {**REPORT_LEVELS, **CHOICE_REPORT_LEVELS, **REIMPORT_REPORT_LEVELS}

    problems: list[str] = []
    for lang, table in MESSAGE_TABLES.items():
        messages = read_messages(table)
        problems += [f"add import.{code} ({lang}) to {MESSAGES_PATH}" for code in codes if f"import.{code}" not in messages]
        for key in (f"import.{code}" for code in codes):
            extra = set(_PLACEHOLDER_RE.findall(messages.get(key, ""))) - {"text", "count", "lang"}
            problems += [f"{lang} {key} shows {{{name}}} but a report line carries only text, count and the name of its language" for name in sorted(extra)]
    assert not problems, "\n".join(problems)


def test_word_count_names_are_copied_by_the_screen() -> None:
    """화면의 "수만 복사"는 아는 머리의 수만 싣는다 — 서버가 세는 이름의 머리가 그 목록에 없으면 회사에서 가져온 글에서 말없이 빠진다(짝 · 그림의 수가 그렇게 빠져 있었다)."""
    from scripts.make_import_samples import build_sop, build_wi
    from tests.word.converting import convert
    from tests.word.shapes import build_shapes

    path = "frontend/src/lib/import-model.ts"
    [pattern] = re.findall(r"const COUNT_NAME_PATTERN = /(.+)/;", (BACKEND_DIR.parent / path).read_text(encoding="utf-8"))
    [heads] = re.findall(r"^\^\(([a-z|]+)\)", pattern)
    documents = [*build_shapes().values(), build_sop(), build_wi()]
    names = {name for data in documents for name, _ in convert(data).counts} | {"read.ms"}  # read.ms는 읽기를 부른 쪽(imports/reading.py)이 단다

    left_out = sorted(name for name in names if not re.search(pattern, name))
    assert not left_out, f"add the head to COUNT_NAME_PATTERN in {path} — these counts are dropped from the copied text: {', '.join(left_out)}"
    assert {name.partition(".")[0] for name in names} == set(heads.split("|"))  # 표본이 모든 머리를 한 번씩은 낸다 — 아니면 위의 대조가 빈말이다


def _collect_call_codes() -> set[str]:
    """client.py · llm.py가 ai_calls.code · 모델 마지막 실패로 남기는 코드 — AiCallError("…") · x.code = "…" · code = "a" if … else "b" · code: str = "…". ok는 실패가 아니다."""
    codes: set[str] = set()
    for name in ("client.py", "llm.py"):
        tree = ast.parse((APP_DIR / "ai" / name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and _read_call_name(node) == "AiCallError":
                codes.add(_read_literal(node.args[0] if node.args else None) or "")
            elif isinstance(node, ast.Assign) and len(node.targets) == 1:
                target = node.targets[0]
                is_code_target = (isinstance(target, ast.Attribute) and target.attr == "code") or (isinstance(target, ast.Name) and target.id == "code")
                values = [node.value.body, node.value.orelse] if isinstance(node.value, ast.IfExp) else [node.value]
                if is_code_target:
                    codes.update(literal for value in values if (literal := _read_literal(value)) is not None)
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == "code":
                codes.add(_read_literal(node.value) or "")
    return codes - {"ok", ""}


def test_ai_failure_codes_have_admin_messages() -> None:
    """관리 AI 탭이 까닭으로 보이는 코드 — 호출의 결과 코드(client.py · llm.py)는 admin.ai.code.<code>, 조각의 까닭(replies.py · help_replies.py)은 admin.ai.code.<code> 또는 ai.reason.<code> 문구가 en · ko에 있어야 한다(없으면 화면에 코드만 보인다)."""
    from app.ai.help_replies import HelpProblem
    from app.ai.replies import DraftFailure, Problem

    call_codes = _collect_call_codes()
    assert {"timeout", "connection", "server_error", "client_error", "bad_reply", "config", "public_address", "busy", "disconnected", "error"} <= call_codes, call_codes  # 모으는 길이 깨지지 않았는지
    piece_codes = {*get_args(Problem), *get_args(DraftFailure), *get_args(HelpProblem)}
    problems: list[str] = []
    for lang, table in MESSAGE_TABLES.items():
        messages = read_messages(table)
        problems += [f"add admin.ai.code.{code} ({lang}) to {MESSAGES_PATH}" for code in sorted(call_codes) if f"admin.ai.code.{code}" not in messages]
        problems += [f"add admin.ai.code.{code} or ai.reason.{code} ({lang}) to {MESSAGES_PATH}" for code in sorted(piece_codes) if f"admin.ai.code.{code}" not in messages and f"ai.reason.{code}" not in messages]
    assert not problems, "\n".join(problems)
