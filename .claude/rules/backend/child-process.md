---
paths:
  - "backend/app/child_process.py"
  - "backend/app/pdf/typst_*.py"
  - "backend/app/word/worker.py"
  - "backend/app/word/child.py"
  - "backend/app/word/process_guard.py"
  - "backend/tests/test_child_process.py"
  - "backend/tests/test_windows.py"
  - "backend/tests/windows_like.py"
---

# 격리 자식과 윈도우 — `app/child_process.py`

경로는 `backend/` 기준. 조판(Typst)과 Word 읽기는 올린 파일을 푸는 일이라 자식 프로세스에서만 돈다.

- `app/child_process.py` — 격리 자식(조판 · Word 읽기)의 두 부모가 함께 쓰는 **운영 체제의 갈림 한 곳**(`IS_WINDOWS` — 회사 로컬 검증 PC는 윈도우에서 backend를 그대로 띄운다, 표준 라이브러리만). `open_pipes(process)` → `read(limit, 초)`(온 조각 · None = 아직 · 빈 바이트 = 닫힘) · `write` · `stop()`: 서버(리눅스)와 맥은 `PosixPipes`(막히지 않는 파이프 + poll, 끝낼 때 묶음째 `os.killpg`), 윈도우는 `WindowsPipes`(막힐 부름은 스레드가 하고 부모는 큐에서 기한까지만 기다린다 — 파이프는 그 스레드만 닫는다: 남이 읽는 중인 파이프를 닫으면 닫는 쪽도 막힌다. 끝낼 때는 그 자식만 죽이고 파이프가 닫히기를 2초까지 기다린다: venv의 python.exe는 진짜 파이썬을 또 띄우는 껍데기다).
- 그 밖에 `add_system_environment`(윈도우만 `SYSTEMROOT` — 없으면 파이썬이 뜨지 못한다) · `open_work_folder`(윈도우만 백신이 쥔 임시 폴더를 남겨 두고 간다) · `open_left_file`(자식이 남긴 링크 · 파이프를 열지 않는다). **기한 · 크기 · 꼴의 판정은 두 부모에 한 벌만 있다.** 조판 자식의 본체는 윈도우에 없는 alarm · 자원 한도 대신 `faulthandler`로 제 기한에 끝난다.

## 시험

- `tests/test_child_process.py` — 자식과 주고받는 두 길: 기한에 돌아옴 · 늦게 온 것을 잃지 않음 · 같은 조각을 두 번 보내지 않음 · 끝낸 뒤 자식도 스레드도 남지 않음 · 누가 파이프를 닫는지. 못된 자식(답 없음 · 너무 큰 답 · 틀린 꼴 · 죽음 · 손자)은 `tests/pdf/test_typst_process.py` · `tests/word/test_worker.py`가 두 길로 본다.
- `tests/test_windows.py` — **윈도우 개발 PC에서만 깨지는 것**: 윈도우 파이썬에 없는 이름(표는 `tests/windows_like.py` — typeshed에서 뽑음)을 `app/` · `scripts/` · `alembic/`에서 허락한 파일(`ALLOWED` — `app/child_process.py`와 두 자식의 본체) 밖에 쓰면 깨진다. 그리고 그 이름들이 없는 것처럼 꾸민 프로세스(`python -m tests.windows_like` — 우리 코드가 들이는 표준 모듈만 바꾸고, 자식까지 · 줄 끝 `\r\n` · 로케일 cp949)에서 기동 · 그림 검사 · PDF · Word 읽기를 끝까지 돌린다. 윈도우 PC에서 돌리면 꾸미지 않고 진짜로 한다(README "1분 확인"). `alembic.ini`가 ASCII인지도 본다.
