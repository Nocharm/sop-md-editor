"""받는 주소 · 링크 만들기 — <로그인 id>@<MAIL_DOMAIN>, <APP_PUBLIC_URL><경로>."""

import re

from app.settings import settings

# 메일 앞부분에 쓸 수 있는 글자만(영문 · 숫자 · . _ + -). 공백 · @ · 꺾쇠 · 쉼표 · 제어 글자 · 한글은 머리 끼워 넣기나 SMTPUTF8 문제라 거른다
_LOCAL_PART_RE = re.compile(r"[A-Za-z0-9._+\-]{1,64}")
_DOMAIN_RE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?)*")


def build_mail_address(login_id: str, domain: str) -> str | None:
    """'<login_id>@<domain>' — 앞부분이나 도메인이 주소로 쓸 수 없는 글이면 None(그 메일 줄은 skipped · bad_address)."""
    local = login_id.strip()
    host = domain.strip().lstrip("@").lower()
    if not _LOCAL_PART_RE.fullmatch(local) or local.startswith(".") or local.endswith(".") or ".." in local:
        return None
    if not _DOMAIN_RE.fullmatch(host):
        return None
    return f"{local}@{host}"


def build_app_link(path: str) -> str | None:
    """메일 속 링크 — APP_PUBLIC_URL 뒤에 경로(예: '/documents/3/revisions/5/review'). 공개 주소가 비면 None."""
    base = settings.app_public_url.strip().rstrip("/")
    if not base:
        return None
    return f"{base}/{path.lstrip('/')}"
