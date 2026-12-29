# 파서 지시어(syntax 선언) 금지 — 서버(사내 71번)는 Docker Hub 차단이라 프룬 뒤 docker/dockerfile 이미지 조회로 빌드가 죽는다.
# 베이스 이미지는 amd64 tar로 반입(docker load)한다 — 태그를 바꾸면 서버에 새 tar가 필요하다.
# 출처: sop-archivist backend/Dockerfile (2026-12-21 복사 후 수정 — scripts/ 제외)
FROM python:3.11-slim

WORKDIR /app

# 프로덕션 의존성만 설치(requirements-dev.txt 제외). typst · cryptography 등은 manylinux 휠이라 컴파일러가 필요 없다.
# 사내망에서 GHCR(uv 이미지)이 차단되므로 python 내장 pip를 쓴다.
COPY requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r requirements.txt

# app/ 안에 PDF 글꼴(pdf/fonts) · 인쇄 꼴(pdf/styles) · 글자 표(pdf/font_coverage.json) · 기본 템플릿(templates/defaults)이 함께 있다 — 서버 빌드는 외부에서 못 받는다.
COPY app/ app/
# 기동 시 lifespan이 alembic.ini 기준으로 마이그레이션을 head까지 적용한다(app/db.py run_migrations).
COPY alembic/ alembic/
COPY alembic.ini .
# 관리 화면의 버전 기록(app/versions.py) — 버전을 올리면 이 층이 바뀌어 backend도 새로 뜨고 올라온 때를 남긴다
COPY CHANGELOG.md .

# 비루트 사용자로 실행
RUN useradd --create-home appuser
USER appuser

EXPOSE 8000
# 단일 워커 전제 — 마이그레이션을 lifespan에서 적용하므로 워커가 둘이면 경합한다. --workers 추가 금지.
# 설정값은 Dockerfile ENV가 아니라 docker-compose의 environment가 소스 오브 트루스(Settings 기본값이 폴백).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
