"""Public auth-mode endpoint — the frontend reads it at boot to pick its login flow."""
# 출처: sop-archivist backend/app/routers/auth.py (2026-12-21 복사 후 수정)

from fastapi import APIRouter

from app.settings import settings

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/mode")
async def get_auth_mode() -> dict[str, str]:
    """인증 불필요 · 시크릿 금지 — issuer와 client id는 브라우저가 리다이렉트 URL로 이미 보는 값이다."""
    return {
        "mode": settings.resolved_auth_mode(),
        "keycloakIssuer": settings.keycloak_issuer,
        "keycloakClientId": settings.keycloak_client_id,
    }
