# Python

- 모든 함수 서명에 인자 · 반환 타입. API 경계는 Pydantic, 안쪽 자료는 dataclass.
- 참거짓은 `is_` · `has_` · `can_`, 그 모듈에서만 쓰는 것은 앞에 `_`.
- 비동기 함수 안에서 막는 일(조판 · Word 자식 · 방언 해석 · SMTP · 파일)은 `asyncio.to_thread`나 `run_in_threadpool`로 — 워커가 하나라 막히면 모두가 기다린다.
- 의존성은 `requirements.txt`(운영, Dockerfile이 까는 것) · `requirements-dev.txt`(시험)로 나눈다.
- 모양은 `ruff.toml`이 본다. 줄 길이 한도는 없다 — 둘레 코드를 따른다.
