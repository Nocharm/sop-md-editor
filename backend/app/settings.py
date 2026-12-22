"""Application settings loaded from environment / .env."""
# 출처: sop-archivist backend/app/settings.py (2026-12-21 복사 후 수정)

from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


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
    # 사내 SMTP 릴레이 — 검토 요청 · 의견 묶음 · 마감 전날 메일(설계 §6.5 · D39). host · from · domain · public url이 다 있어야 메일이 켜진다
    smtp_host: str = ""
    smtp_port: int = 25  # 사내 릴레이는 보통 25(평문) — 587이면 SMTP_STARTTLS도
    smtp_starttls: bool = False
    smtp_username: str = ""  # 비면 로그인하지 않는다(IP 허용 릴레이)
    smtp_password: str = ""  # 시크릿 — 서버 .env에만
    mail_from: str = ""  # 보내는 주소 — 'a@b' 또는 '이름 <a@b>'
    mail_domain: str = ""  # 받는 주소 = <로그인 id>@<이 도메인>(sop-archivist와 같은 꼴)
    app_public_url: str = ""  # 메일 속 링크의 앞 — http://<server-ip>:<APP_PORT>
    review_digest_minutes: int = 30  # 새 의견 · 답글을 한 통으로 묶는 간격(분, R3가 쓴다)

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

    def list_missing_mail_settings(self) -> list[str]:
        """메일을 켜려면 채워야 하는데 비어 있는 env 이름 — 값은 절대 싣지 않는다(관리 화면이 무엇이 빠졌는지만 보인다)."""
        required = (
            ("SMTP_HOST", self.smtp_host),
            ("MAIL_FROM", self.mail_from),
            ("MAIL_DOMAIN", self.mail_domain),
            ("APP_PUBLIC_URL", self.app_public_url),
        )
        return [name for name, value in required if not value.strip()]

    def is_mail_configured(self) -> bool:
        """SMTP 주소 · 보내는 주소 · 메일 도메인 · 공개 주소가 다 있다 — 메일 보내기 고리 · 시험 메일의 조건."""
        return not self.list_missing_mail_settings()

    def is_hr_auto_sync_on(self) -> bool:
        """밤 · 로그인 자동 맞추기 — 켬(HR_SYNC_ENABLED)과 주소 · 키가 함께일 때만."""
        return self.hr_sync_enabled and self.is_hr_configured()


settings = Settings()
