"""Deploy config guard — every Settings field reaches the backend container, and the compose file keeps its safety settings."""

from pathlib import Path

import yaml

from app.settings import Settings

ROOT = Path(__file__).resolve().parents[2]


def load_compose() -> dict:
    return yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))


def test_every_settings_field_is_mapped_in_compose_backend_environment() -> None:
    # backend에 env_file이 없어 compose에 빠진 칸은 서버에서만 조용히 기본값이 된다
    environment = load_compose()["services"]["backend"]["environment"]
    missing = [name.upper() for name in Settings.model_fields if name.upper() not in environment]
    assert missing == [], f"add {missing} to docker-compose.yml backend environment (VAR: ${{VAR:-}})"


def test_every_settings_field_is_documented_in_env_example() -> None:
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    missing = [name.upper() for name in Settings.model_fields if name.upper() not in text]
    assert missing == [], f"add {missing} to .env.example"


def test_backend_container_has_no_env_file_and_a_memory_limit() -> None:
    backend = load_compose()["services"]["backend"]
    assert "env_file" not in backend
    assert backend["deploy"]["resources"]["limits"]["memory"] == "1G"


def test_proxy_port_is_required_and_the_database_has_a_health_check() -> None:
    services = load_compose()["services"]
    assert services["proxy"]["ports"] == ["${APP_PORT:?APP_PORT is required}:80"]
    assert "healthcheck" in services["db"]
    assert services["backend"]["depends_on"]["db"]["condition"] == "service_healthy"


def test_images_are_the_four_the_server_has() -> None:
    services = load_compose()["services"]
    assert services["proxy"]["image"] == "nginx:1.27-alpine"
    assert services["db"]["image"] == "postgres:16-alpine"
    for dockerfile, base in (("backend/Dockerfile", "python:3.11-slim"), ("frontend/Dockerfile", "node:24.22.1-alpine")):
        text = (ROOT / dockerfile).read_text(encoding="utf-8")
        froms = [line.split()[1] for line in text.splitlines() if line.startswith("FROM ")]
        assert froms and set(froms) == {base}, dockerfile
        assert "# syntax=" not in text, dockerfile


def test_db_backup_sidecar_reuses_the_db_image_and_backend_reads_its_folder_read_only() -> None:
    services = load_compose()["services"]
    sidecar = services["db-backup"]
    assert sidecar["image"] == services["db"]["image"] == "postgres:16-alpine"  # 서버에 있는 이미지 넷 그대로
    assert "./scripts/db-backup.sh:/db-backup.sh:ro" in sidecar["volumes"]
    assert "${BACKUP_DIR:-./backups}:/backups" in sidecar["volumes"]  # 쓰기 마운트는 사이드카만
    assert sidecar["entrypoint"] == ["sh", "/db-backup.sh"]
    assert sidecar["depends_on"]["db"]["condition"] == "service_healthy"
    assert sidecar["deploy"]["resources"]["limits"]["memory"] == "512M"  # pg_dump는 큰 값 하나(COPY 한 메시지)의 약 4배를 쓴다 — 64M이면 큰 PDF · 그림 행에서 OOM
    backend = services["backend"]
    assert "${BACKUP_DIR:-./backups}:/backups:ro" in backend["volumes"]
    assert backend["environment"]["APP_BACKUP_DIR"] == "/backups"  # 호스트 경로 BACKUP_DIR과 이름을 나눈 컨테이너 안 경로
