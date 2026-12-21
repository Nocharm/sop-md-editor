"""System administrator check — APP_SYSADMINS login ids and the 403 dependency."""

from fastapi import Depends

from app.auth import get_current_user
from app.errors import raise_rule
from app.settings import settings


def is_sysadmin(login_id: str) -> bool:
    return login_id in settings.sysadmin_login_ids()


def require_sysadmin(login_id: str = Depends(get_current_user)) -> str:
    if not is_sysadmin(login_id):
        raise_rule(403, "not_admin")
    return login_id
