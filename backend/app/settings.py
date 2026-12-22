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


settings = Settings()
