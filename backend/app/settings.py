"""Application settings loaded from environment / .env."""
# 출처: sop-archivist backend/app/settings.py (2026-12-21 복사 후 수정)

import re
from email.utils import getaddresses
from typing import Literal
from urllib.parse import urlsplit

from pydantic_settings import BaseSettings, SettingsConfigDict


MAIL_SECURITY_VALUES = ("none", "starttls", "tls")
_MAIL_ADDRESS_RE = re.compile(r"[^\s@<>,;:()\[\]\\\"]+@[^\s@<>,;:()\[\]\\\"]+")
_CONTROL_CHAR_RE = re.compile("[\\x00-\\x1f\\x7f-\\x9f" + chr(0x2028) + chr(0x2029) + "]")
_VISIBLE_ASCII_RE = re.compile(r"[!-~]+")  # 빈칸 · 한글 · 제어 글자가 없는 글 — 주소에 자리 표시를 그대로 둔 것을 거른다
_EDW_TABLE_RE = re.compile(r"[\w$#@-]+\.[\w$#@-]+")  # <schema>.<table> — 웹훅이 SQL의 [ ] 안에 넣으므로 빈칸 · 따옴표 · 괄호는 받지 않는다


def is_valid_mail_from(value: str) -> bool:
    """MAIL_FROM이 주소 하나('a@b' 또는 '이름 <a@b>')인지 — 쉼표로 둘이거나 꺾쇠가 짝이 안 맞거나 제어 글자가 있으면 거짓."""
    text = value.strip()
    if not text or _CONTROL_CHAR_RE.search(text):
        return False
    parsed = getaddresses([text])
    if len(parsed) != 1 or not _MAIL_ADDRESS_RE.fullmatch(parsed[0][1]):
        return False
    if "<" in text or ">" in text:
        return text.count("<") == 1 and text.endswith(">") and text.endswith(f"<{parsed[0][1]}>")
    return text == parsed[0][1]


def is_http_url(value: str) -> bool:
    """http · https 주소 꼴인지 — 못 읽는 주소(닫히지 않은 [ · 글자 포트)는 예외가 아니라 거짓. 사용자 정보(@)가 든 주소도 거짓."""
    text = value.strip()
    try:
        parts = urlsplit(text)
        parts.port  # noqa: B018 -- 글자 포트 · 범위 밖 포트는 여기서 ValueError
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and bool(parts.hostname) and "@" not in parts.netloc and _VISIBLE_ASCII_RE.fullmatch(text) is not None


def is_edw_table(value: str) -> bool:
    return _EDW_TABLE_RE.fullmatch(value.strip()) is not None


def _can_read_file(path: str) -> bool:
    try:
        with open(path, "rb") as handle:
            handle.read(1)
    except OSError:
        return False
    return True


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Environment — 배포마다 달라지는 값. .env / docker-compose가 소스 오브 트루스.
    # 로컬 네이티브(Docker 없음)는 sqlite 파일로 무설정 실행, 서버 compose는 postgres로 오버라이드.
    database_url: str = "sqlite+aiosqlite:///./dev.db"

    # 인증 모드 — keycloak(운영 OIDC) | dev(로컬 우회, X-Dev-User를 믿는다). 비우면 dev.
    auth_mode: str = "dev"
    # 예: http://<keycloak-host>:8080/realms/<realm> (하드코딩 금지 — .env 경유)
    keycloak_issuer: str = ""
    # 토큰 aud 검증값. 비우면 aud 검증 생략(Keycloak 기본 토큰의 aud는 가변)
    keycloak_audience: str = ""
    # 이 앱의 public 클라이언트 id — 토큰 azp와 대조하고, 프런트에도 알린다(비밀 아님)
    keycloak_client_id: str = ""
    # dev 모드에서 X-Dev-User 헤더가 없을 때 쓰는 사용자 loginId
    dev_user: str = "dev.admin"
    # 시스템 관리자 loginId(콤마 구분)
    app_sysadmins: str = ""
    # db-backup 사이드카가 덤프를 쓰는 폴더의 컨테이너 안 경로(compose가 /backups를 읽기 전용으로 붙인다). 비면 백업 화면 기능이 꺼진다(로컬 기본)
    app_backup_dir: str = ""
    # 사내 n8n HR 웹훅 — sop-archivist · bpm과 같은 원천 · 같은 env 이름(설계 S1 · S12). 주소와 키가 다 있어야 관리자 미리 보기 · 지금 맞추기가 열린다
    n8n_hr_url: str = ""  # 예: http://<n8n-host>:5678/webhook/<path> — http · https만
    n8n_hr_token: str = ""  # X-API-Key 시크릿 — 서버 .env에만
    # 자동 맞추기 둘(매일 06:30 KST · 로그인 때 그 사람)을 켠다. 꺼져 있어도 관리자의 미리 보기 · 지금 맞추기는 된다(설계 S7)
    hr_sync_enabled: bool = False
    # 한 번 맞추기가 바꾸는 관리 행(source=hr)의 상한(%) — 넘으면 아무것도 바꾸지 않고 멈춘다. 사람은 비활성으로 바뀌는 수 ÷ 재직 관리 행
    # (사람은 지우지 않는다 — 떠나면 비활성), 부서는 지워질 수 ÷ 관리 부서 행. 둘 중 하나라도 넘으면 멈춘다. 0 = 문 끔
    hr_sync_delete_cap_pct: int = 20
    # EQUIS 문서 조회(설계 §15 S5) — 사내 n8n 질의 웹훅으로 EDW의 EQUIS 문서 표를 문서 번호 하나씩 읽는다(읽기만, 인증 헤더 없음). sop-archivist와 같은 이름 셋이라
    # 서버 .env 줄을 그대로 옮긴다. 앞의 둘이 맞으면 켜지고, 셋째가 없으면 EQUIS 링크만 빠진다
    n8n_query_url: str = ""  # 예: http://<n8n-host>:5678/webhook/<path> — http · https만
    equis_edw_table: str = ""  # 스키마를 붙인 표 이름 — <schema>.EQUIS_DOCUMENT
    equis_doc_url_base: str = ""  # EQUIS 문서 링크의 앞 — https://<equis-host>
    # 사내 SMTP 릴레이 — 검토 요청 · 의견 묶음 · 마감 전날 메일(설계 §6.5 · D39). host · from · domain · public url이 다 있어야 메일이 켜진다
    smtp_host: str = ""
    smtp_port: int = 25  # 사내 릴레이는 보통 25(평문) — STARTTLS는 587, 암묵 TLS는 465
    smtp_security: str = "none"  # none(평문) | starttls | tls(접속부터 TLS). 모르는 값은 기동을 죽이지 않고 메일을 끈다(problems)
    # 평문 접속에서 SMTP_USERNAME으로 로그인하면 암호가 망에 그대로 나간다 — 알고 켤 때만 true
    smtp_allow_plaintext_auth: bool = False
    smtp_ca_file: str = ""  # 사설 CA(PEM) 경로 — 비면 시스템 CA만, 있으면 그 CA도 믿는다. compose가 ./certs를 /certs:ro로 붙인다
    smtp_username: str = ""  # 비면 로그인하지 않는다(IP 허용 릴레이)
    smtp_password: str = ""  # 시크릿 — 서버 .env에만
    mail_from: str = ""  # 보내는 주소 — 'a@b' 또는 '이름 <a@b>'
    mail_domain: str = ""  # 받는 주소 = <로그인 id>@<이 도메인>(sop-archivist와 같은 꼴 — 앞의 @는 떼고 읽는다)
    app_public_url: str = ""  # 메일 속 링크의 앞 — http://<server-ip>:<APP_PORT>
    review_digest_minutes: int = 30  # 새 의견 · 답글을 한 통으로 묶는 간격(분, R3가 쓴다)
    # 사내 AI 모델(6단계 D71 · D72) — sop-archivist와 같은 이름 여덟이라 서버 .env의 AI 줄을 그대로 옮긴다. 켬 + 모델 하나 이상 + 주소가 틀리지 않아야 켜진다
    ai_enabled: bool = False
    ai_base_url: str = ""  # OpenAI 호환 주소(…/v1) — 요청 경로는 app/ai/client.py가 붙인다. http · https만
    ai_api_token: str = ""  # 비면 Authorization 헤더를 아예 빼는 게이트웨이용 — 서버 .env에만
    ai_model: str = ""
    ai_endpoints: str = ""  # JSON 배열 — 있으면 앞의 base_url · token · model 대신(부를 차례는 적힌 순서)
    ai_timeout_seconds: int = 120  # 모델 하나에 한 번 부르는 기한(초). 요청 하나의 전체 상한은 240초 고정
    ai_max_tokens: int = 8000  # 답의 상한(생각 토큰 포함 — 작으면 빈 답)
    ai_max_concurrency: int = 2  # 한꺼번에 모델에 물을 수 — 넘으면 차례를 지켜 30초까지 기다린 뒤 ai_busy. 저쪽(sop-archivist) 4와 같은 GPU를 나눈다
    # 접속한 상대가 공인 주소(ipaddress is_global)면 글을 보내기 전에 멈춘다(원문이 사내 모델 밖으로 나가지 않게). 사내가 공인 대역을 쓰는 곳만 true
    ai_allow_public_address: bool = False

    def resolved_auth_mode(self) -> Literal["keycloak", "dev"]:
        """항상 keycloak|dev 중 하나. 비면 dev, 그 밖의 값은 오타로 보고 거부한다."""
        raw = self.auth_mode.strip().lower()
        if not raw or raw == "dev":
            return "dev"
        if raw == "keycloak":
            return "keycloak"
        raise ValueError(f"unknown AUTH_MODE: {self.auth_mode!r}")

    def sysadmin_login_ids(self) -> set[str]:
        return {x.strip() for x in self.app_sysadmins.split(",") if x.strip()}

    def is_hr_configured(self) -> bool:
        """HR 웹훅 주소와 키가 다 있다 — 관리자 미리 보기 · 지금 맞추기의 조건."""
        return bool(self.n8n_hr_url.strip() and self.n8n_hr_token.strip())

    def list_missing_equis_settings(self) -> list[str]:
        """비어 있는 EQUIS env 이름(값은 싣지 않는다) — 앞의 둘이 비면 조회가 꺼지고, EQUIS_DOC_URL_BASE만 비면 링크만 빠진다."""
        wanted = (("N8N_QUERY_URL", self.n8n_query_url), ("EQUIS_EDW_TABLE", self.equis_edw_table), ("EQUIS_DOC_URL_BASE", self.equis_doc_url_base))
        return [name for name, value in wanted if not value.strip()]

    def list_equis_problems(self) -> list[str]:
        """채워져 있지만 쓸 수 없는 EQUIS 설정의 짧은 코드(값은 안 낸다) — bad_query_url · bad_table이면 조회가 꺼지고, bad_doc_url이면 링크만 빠진다."""
        checks = (
            ("bad_query_url", self.n8n_query_url, is_http_url(self.n8n_query_url)),
            ("bad_table", self.equis_edw_table, is_edw_table(self.equis_edw_table)),
            ("bad_doc_url", self.equis_doc_url_base, is_http_url(self.equis_doc_url_base)),
        )
        return [code for code, value, is_usable in checks if value.strip() and not is_usable]

    def is_equis_configured(self) -> bool:
        """EQUIS 조회가 켜졌나 — 웹훅 주소와 표 이름이 있고 둘 다 꼴이 맞을 때. 링크 앞부분은 보지 않는다."""
        return is_http_url(self.n8n_query_url) and is_edw_table(self.equis_edw_table)

    def read_equis_doc_url_base(self) -> str:
        """EQUIS 문서 링크의 앞(끝의 / 없이) — 없거나 주소 꼴이 아니면 빈 글이고, 그때는 링크를 내지 않는다."""
        return self.equis_doc_url_base.strip().rstrip("/") if is_http_url(self.equis_doc_url_base) else ""

    def read_mail_domain(self) -> str:
        """MAIL_DOMAIN — 앞 · 뒤 공백과 앞의 @를 뗀 값(sop-archivist .env의 '@도메인' 꼴을 그대로 써도 되게)."""
        return self.mail_domain.strip().lstrip("@").strip()

    def read_smtp_security(self) -> str:
        return self.smtp_security.strip().lower() or "none"

    def list_missing_mail_settings(self) -> list[str]:
        """메일을 켜려면 채워야 하는데 비어 있는 env 이름 — 값은 절대 싣지 않는다(관리 화면이 무엇이 빠졌는지만 보인다)."""
        required = (
            ("SMTP_HOST", self.smtp_host),
            ("MAIL_FROM", self.mail_from),
            ("MAIL_DOMAIN", self.read_mail_domain()),
            ("APP_PUBLIC_URL", self.app_public_url),
        )
        return [name for name, value in required if not value.strip()]

    def list_mail_problems(self) -> list[str]:
        """채워져 있지만 쓸 수 없는 메일 설정의 짧은 코드 — 기동도 줄마다 실패도 아니라 메일을 끄고 관리 화면에 이름만 보인다(값은 안 낸다).

        bad_security(모르는 SMTP_SECURITY) · plaintext_auth_not_allowed(평문 접속 + 로그인 + 허용 없음) · password_missing(사용자만 있고 암호가 빔)
        · ca_file_unreadable(SMTP_CA_FILE을 못 읽음) · mail_from_invalid(MAIL_FROM 꼴이 틀림).
        """
        problems = []
        security = self.read_smtp_security()
        if security not in MAIL_SECURITY_VALUES:
            problems.append("bad_security")
        if self.smtp_username.strip() and security == "none" and not self.smtp_allow_plaintext_auth:
            problems.append("plaintext_auth_not_allowed")
        if self.smtp_username.strip() and not self.smtp_password:
            problems.append("password_missing")
        if self.smtp_ca_file.strip() and not _can_read_file(self.smtp_ca_file.strip()):
            problems.append("ca_file_unreadable")
        if self.mail_from.strip() and not is_valid_mail_from(self.mail_from):
            problems.append("mail_from_invalid")
        return problems

    def is_mail_configured(self) -> bool:
        """채울 것이 다 있고(host · from · domain · public url) 쓸 수 없는 설정이 없다 — 메일 보내기 고리 · 시험 메일의 조건."""
        return not self.list_missing_mail_settings() and not self.list_mail_problems()

    def is_hr_auto_sync_on(self) -> bool:
        """밤 · 로그인 자동 맞추기 — 켬(HR_SYNC_ENABLED)과 주소 · 키가 함께일 때만."""
        return self.hr_sync_enabled and self.is_hr_configured()


settings = Settings()
