# 새 설정 값을 둘 자리

| 갈래 | 자리 |
|---|---|
| 배포마다 다르거나 코드 없이 조정할 값 | `app/settings.py` + `.env.example` + `docker-compose.yml` backend `environment:` — `tests/test_deploy_config.py`가 Settings의 모든 칸을 뒤의 둘과 대조한다 |
| 업무 상수(바꾸면 핵심 규칙이 바뀐다) | 그 모듈의 상수. Settings에 두지 않는다 |

- backend에 `env_file`이 없어 compose에 빠지면 서버에서만 조용히 기본값이 된다.
- int · bool 칸은 compose에 Settings 기본값과 같은 폴백을 둔다(`${SMTP_PORT:-25}`) — 빈 글이 들어가면 기동이 죽는다.
- 같은 값을 모듈 상수와 Settings에 함께 두지 않는다. 시크릿은 서버 `.env`에만.
