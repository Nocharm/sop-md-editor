---
paths:
  - "backend/app/practice/**"
  - "backend/app/documents/practice.py"
  - "backend/tests/practice/**"
---

# 연습 문서 — `app/practice/`

경로는 `backend/` 기준. 결정은 설계 §15 S36, 꼴은 [`docs/architecture/practice-api.md`](../../../docs/architecture/practice-api.md).

- **문서를 세거나 늘어놓거나 알리는 질의를 새로 쓰면 `documents/practice.py` `IS_REAL`을 넣는다** — 빠뜨리면 사람마다의 "저울 점검 (연습)"이 회사의 문서로 섞인다. 사용량에 새 라우트를 세면 그 길의 id를 `usage/practice.py`가 읽는지도(시험이 본다).
- **글은 `texts/ko.md` · `en.md` 한 벌(고칠 것이 없는 글)이고, 작성자 연습에서 할 일은 `content.py`가 심는다.** 장면은 화면의 것이라 심은 것을 바꾸면 화면의 그 장면도 같은 커밋에서. 표지 id는 화면이 짚는 자리이기도 하다.
- 글의 장은 기본 SOP 규칙(`templates/defaults/sop.json`)에 맞췄고 판은 SOP 규칙의 **첫 version**에 묶는다 — 관리자가 템플릿을 바꿔도 연습은 막히지 않는다. 기본 규칙을 고치면 `tests/practice/test_content.py`가 글이 아직 맞는지 본다.
- 다시 시작은 새것을 넣은 **뒤에** 옛것을 지운다 — 거꾸로면 sqlite가 같은 id를 다시 써 옛 화면과 해석 캐시가 새 문서의 것으로 보인다.
- 연습 동료의 로그인 id(`directory.py` `PRACTICE_PARTNER`)에는 계정과 메일 주소에 쓸 수 없는 ":"이 들어 있다. 이름은 직원 표가 아니라 `directory.py` · `review/views.py` `load_people`이 준다.
