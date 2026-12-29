"""Deploy config guard — every Settings field reaches the backend container, and the compose file keeps its safety settings."""

import re
from pathlib import Path

import pytest
import yaml

from app.hr.client import HR_ALL_TIMEOUT_SECONDS, HR_DEPARTMENTS_TIMEOUT_SECONDS, MAX_RESPONSE_BYTES, WAIT_MARGIN_SECONDS
from app.settings import Settings

ROOT = Path(__file__).resolve().parents[2]
MEMORY_UNITS = {"K": 1024, "M": 1024**2, "G": 1024**3}
JSON_PARSE_FACTOR = 25  # HR 응답을 풀면 바이트의 약 16 ~ 25배(작은 행일수록 큼 — 64 MiB → 행 객체까지 RSS 1.6 GiB 실측), 위쪽 끝으로 잡는다
TIMEOUT_DIRECTIVES = ("proxy_read_timeout", "proxy_send_timeout")

Directive = tuple[str, str]


def load_compose() -> dict:
    return yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))


def read_memory_bytes(value: str) -> int:
    return int(value[:-1]) * MEMORY_UNITS[value[-1]]


def read_nginx_locations() -> dict[str, list[Directive]]:
    """nginx/default.conf의 location 덩이 → {경로: [(지시어, 값) 차례대로]} — 덩이 안에 중괄호가 없는 꼴만 읽는다."""
    text = "\n".join(line.split("#", 1)[0] for line in (ROOT / "nginx" / "default.conf").read_text(encoding="utf-8").splitlines())
    locations = {}
    for path, body in re.findall(r"location\s+(\S+)\s*\{([^{}]*)\}", text):
        directives = [statement.strip().split(None, 1) for statement in body.split(";") if statement.strip()]
        locations[path] = [(name, " ".join(rest)) for name, *rest in directives]
    return locations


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


def test_hr_response_cap_leaves_room_in_the_backend_memory_limit() -> None:
    # 응답 파싱은 지키는 문보다 먼저 돈다 — 상한 안의 큰 피드 하나가 bad_payload가 아니라 OOM으로 backend를 죽이지 않게 절반 안
    limit = read_memory_bytes(load_compose()["services"]["backend"]["deploy"]["resources"]["limits"]["memory"])
    assert MAX_RESPONSE_BYTES * JSON_PARSE_FACTOR <= limit // 2, "lower MAX_RESPONSE_BYTES in app/hr/client.py or raise the backend memory limit"


def test_equis_and_hr_answers_fit_together_in_half_the_backend_memory_limit() -> None:
    # EQUIS 고리는 5분마다 돌아 밤 HR 맞추기와 겹칠 수 있다 — 두 답을 한꺼번에 풀어도 절반 안
    from app.equis.client import MAX_RESPONSE_BYTES as EQUIS_RESPONSE_BYTES

    limit = read_memory_bytes(load_compose()["services"]["backend"]["deploy"]["resources"]["limits"]["memory"])
    assert (MAX_RESPONSE_BYTES + EQUIS_RESPONSE_BYTES) * JSON_PARSE_FACTOR <= limit // 2, "lower MAX_RESPONSE_BYTES in app/equis/client.py or raise the backend memory limit"


def test_word_import_result_caps_leave_room_in_the_backend_memory_limit() -> None:
    # 격리 자식이 보낸 머리 JSON(풀면 바이트의 몇 배)과 그림 바이트가 부모(backend)에 함께 올라온다 — 상한 안의 문서 하나가 OOM으로 backend를 죽이지 않게 절반 안
    from app.word.types import MAX_IMAGE_BYTES
    from app.word.worker import META_MEMORY_FACTOR, MAX_META_BYTES

    limit = read_memory_bytes(load_compose()["services"]["backend"]["deploy"]["resources"]["limits"]["memory"])
    # 꼴을 보고 JSON 사전을 버린 뒤에야 그림을 받으므로 둘은 겹치지 않는다 — 따로 센다
    assert MAX_META_BYTES * META_MEMORY_FACTOR <= limit // 2, "lower MAX_META_BYTES (app/word/worker.py) or raise the backend memory limit"
    assert MAX_IMAGE_BYTES <= limit // 2, "lower MAX_IMAGE_BYTES (app/word/types.py) or raise the backend memory limit"


def test_nginx_gives_the_hr_sync_routes_time_for_both_feeds() -> None:
    locations = read_nginx_locations()
    api, hr_sync = locations["/api/"], locations["/api/admin/hr-sync"]
    # 미리 보기 · 지금 맞추기는 부서 피드 뒤 직원 피드를 차례로 받는다 — 프록시가 먼저 끊으면 504(지금 맞추기는 뒤에서 끝까지 돈다)
    needed = HR_DEPARTMENTS_TIMEOUT_SECONDS + HR_ALL_TIMEOUT_SECONDS + 2 * WAIT_MARGIN_SECONDS
    timeouts = {name: value for name, value in hr_sync if name in TIMEOUT_DIRECTIVES}
    assert set(timeouts) == set(TIMEOUT_DIRECTIVES)
    for name, value in timeouts.items():
        assert value.endswith("s") and int(value[:-1]) > needed, f"{name} {value} must exceed {needed}s (nginx/default.conf)"
    # 나머지는 /api/와 같아야 한다 — nginx는 이웃 location의 proxy_set_header · add_header를 물려받지 않는다
    assert [item for item in hr_sync if item[0] not in TIMEOUT_DIRECTIVES] == [item for item in api if item[0] not in TIMEOUT_DIRECTIVES]


@pytest.mark.parametrize("path", ["/api/ai/", "/api/admin/ai/"])
def test_nginx_gives_the_ai_routes_more_time_than_the_whole_request_cap(path: str) -> None:
    from app.ai.llm import REQUEST_LIMIT_SECONDS

    locations = read_nginx_locations()
    api, ai = locations["/api/"], locations[path]
    # 자리 기다림 · 모델 차례 · 다시 하기를 다 쓴 요청 하나가 REQUEST_LIMIT_SECONDS까지 갈 수 있다(관리 시험도) — 프록시가 먼저 끊으면 504(서버는 뒤에서 끝까지 돈다)
    timeouts = {name: value for name, value in ai if name in TIMEOUT_DIRECTIVES}
    assert set(timeouts) == set(TIMEOUT_DIRECTIVES)
    for name, value in timeouts.items():
        assert value.endswith("s") and int(value[:-1]) > REQUEST_LIMIT_SECONDS, f"{name} {value} must exceed {REQUEST_LIMIT_SECONDS}s (nginx/default.conf)"
    assert int(timeouts["proxy_read_timeout"][:-1]) == 270
    assert [item for item in ai if item[0] not in TIMEOUT_DIRECTIVES] == [item for item in api if item[0] not in TIMEOUT_DIRECTIVES]


def test_nginx_lets_a_whole_word_file_through_and_waits_for_its_reading() -> None:
    from app.imports.printout import MAX_PRINT_BYTES
    from app.imports.reading import IMAGE_CHECK_SECONDS, QUEUE_SECONDS
    from app.word.types import MAX_FILE_BYTES
    from app.word.worker import WORKER_TIMEOUT_SECONDS

    locations = read_nginx_locations()
    api, imports = locations["/api/"], dict(locations["/api/imports"])
    own = (*TIMEOUT_DIRECTIVES, "client_max_body_size")
    # 줄 서기 → 격리 자식 → 그림 검사가 차례로 기한까지 갈 수 있다 — 프록시가 먼저 끊으면 504(들여오기는 뒤에서 만들어져 7일을 남는다)
    needed = QUEUE_SECONDS + WORKER_TIMEOUT_SECONDS + IMAGE_CHECK_SECONDS + 10
    for name in TIMEOUT_DIRECTIVES:
        assert int(imports[name].removesuffix("s")) >= needed, f"{name} {imports[name]} must be at least {needed}s (nginx/default.conf)"
    assert read_memory_bytes(imports["client_max_body_size"].upper()) > max(MAX_FILE_BYTES, MAX_PRINT_BYTES), "a file at the limit must reach the app, which answers with the reason"
    assert [item for item in locations["/api/imports"] if item[0] not in own] == [item for item in api if item[0] not in own]


def test_the_largest_stored_file_fits_the_backup_sidecar() -> None:
    """pg_dump는 행 하나의 약 4배를 쓴다 — 올린 Word와 그 출력물(한 행에 함께 있다)이나 그 안의 그림 하나가 밤 백업을 죽이지 않게."""
    from app.imports.printout import MAX_PRINT_BYTES
    from app.imports.reading import MAX_RAW_IMAGE_BYTES
    from app.media.images import MAX_ASSET_BYTES
    from app.word.types import MAX_FILE_BYTES

    limit = read_memory_bytes(load_compose()["services"]["db-backup"]["deploy"]["resources"]["limits"]["memory"])
    assert max(MAX_FILE_BYTES + MAX_PRINT_BYTES, MAX_RAW_IMAGE_BYTES, MAX_ASSET_BYTES) * 4 <= limit // 2


def test_backend_mounts_the_deploy_folders_certs_read_only_and_git_ignores_it() -> None:
    # SMTP_CA_FILE=/certs/<파일> — 사설 CA는 서버 배포 폴더에 손으로 두고(저장소 · 배포가 건드리지 않는다) 컨테이너는 읽기만 한다
    assert "./certs:/certs:ro" in load_compose()["services"]["backend"]["volumes"]
    assert "certs/" in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    copied = re.search(r"for item in ([a-z\- .]+); do", (ROOT / "ci" / "deploy.sh").read_text(encoding="utf-8"))
    assert copied is not None and "certs" not in copied.group(1).split(), "ci/deploy.sh must not delete certs/ when it copies the code"


def test_compose_gives_the_mail_ints_and_bools_the_settings_default_as_a_blank_fallback() -> None:
    environment = load_compose()["services"]["backend"]["environment"]
    assert environment["SMTP_PORT"] == "${SMTP_PORT:-25}"
    assert environment["SMTP_SECURITY"] == "${SMTP_SECURITY:-none}"
    assert environment["SMTP_ALLOW_PLAINTEXT_AUTH"] == "${SMTP_ALLOW_PLAINTEXT_AUTH:-false}"
    assert environment["REVIEW_DIGEST_MINUTES"] == "${REVIEW_DIGEST_MINUTES:-30}"


def test_compose_gives_the_ai_ints_and_bools_the_settings_default_as_a_blank_fallback() -> None:
    environment = load_compose()["services"]["backend"]["environment"]
    settings = Settings()
    assert environment["AI_ENABLED"] == f"${{AI_ENABLED:-{str(settings.ai_enabled).lower()}}}"
    assert environment["AI_ALLOW_PUBLIC_ADDRESS"] == f"${{AI_ALLOW_PUBLIC_ADDRESS:-{str(settings.ai_allow_public_address).lower()}}}"
    assert environment["AI_TIMEOUT_SECONDS"] == f"${{AI_TIMEOUT_SECONDS:-{settings.ai_timeout_seconds}}}"
    assert environment["AI_MAX_TOKENS"] == f"${{AI_MAX_TOKENS:-{settings.ai_max_tokens}}}"
    assert environment["AI_MAX_CONCURRENCY"] == f"${{AI_MAX_CONCURRENCY:-{settings.ai_max_concurrency}}}"
    for name in ("AI_BASE_URL", "AI_API_TOKEN", "AI_MODEL", "AI_ENDPOINTS"):
        assert environment[name] == f"${{{name}:-}}"


def test_dev_deploys_on_push_and_production_waits_for_the_tests_and_a_person() -> None:
    jobs = yaml.safe_load((ROOT / ".gitlab-ci.yml").read_text(encoding="utf-8"))
    dev, production = jobs["deploy-dev"], jobs["deploy-production"]
    assert dev["needs"] == []
    assert dev["rules"] == [{"if": '$CI_COMMIT_BRANCH == "dev"'}]  # when이 없으면 자동
    assert {name for name, job in jobs.items() if isinstance(job, dict) and job.get("stage") == "test"} == set(production["needs"])
    assert production["rules"] == [{"if": "$CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH", "when": "manual", "allow_failure": False}]
    assert dev["resource_group"] != production["resource_group"]
