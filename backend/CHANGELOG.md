# Changelog

<!-- 관리 화면의 버전 기록이 읽는 파일(app/versions.py). 맨 위가 지금 버전이고 frontend/package.json "version"과 같아야 한다(tests/test_versions.py).
꼴: "## 번호 - 날짜", 다음 줄 "제목(영어) | 제목(한국어)", 그 아래 "- new·better·fixed | 영어 | 한국어". 화면 글이라 말투는 설계 §15 S34. 공개 저장소다 - 서버 주소 · 사내 이름을 적지 않는다. -->

## 0.11.3 - 2026-12-30
Markdown name and logo | Markdown 이름과 로고
- new | Name Markdown on every screen, in mail and in the Windows app | 화면 · 메일 · 윈도우 앱의 이름을 Markdown으로 변경
- new | Logo of an open book and a pen | 펼친 책과 만년필 모양의 새 로고

## 0.11.2 - 2026-12-29
Sign-in screen | 로그인 화면
- fixed | Sign-in box in the middle of the screen | 로그인 상자를 화면 가운데로 이동

## 0.11.1 - 2026-12-29
DocuMD name and logo | DocuMD 이름과 로고
- new | Name DocuMD on every screen, in mail and in the Windows app | 화면 · 메일 · 윈도우 앱의 이름을 DocuMD로 통일
- new | Logo on the sign-in screen and the browser tab | 로그인 화면과 브라우저 탭에 로고 표시

## 0.11.0 - 2026-12-29
Preview effects and word cursor | 미리보기 효과와 단어 커서
- new | Effect on what changed in the preview | 미리보기에서 바뀐 곳에 효과 표시
- new | Press a word in the preview to place the cursor there | 미리보기의 단어를 누르면 본문의 그 글자로 이동
- new | Version history on the admin screen | 관리 화면의 버전 기록
- better | Word and PDF tabs set apart as the fixed original | Word · PDF 탭을 고정된 원본으로 구분

## 0.10.0 - 2026-12-28
Screen motion | 화면 움직임
- better | Documents unfold from the pressed row and fold back into it | 누른 줄에서 문서가 펼쳐지고 닫으면 그 줄로 복귀
- better | Margin bar where you arrived, changed or finished something | 이동 · 변경 · 처리한 자리를 여백 막대로 표시

## 0.9.0 - 2026-12-25
Tutorials | 튜토리얼
- new | Author tutorial in ten scenes | 작성자 튜토리얼 열 장면
- new | Reviewer tutorial in three scenes | 검토자 튜토리얼 세 장면
- new | One practice document per person | 사용자마다 하나인 연습 문서

## 0.8.0 - 2026-12-24
Usage, settings and manual | 사용량 · 설정 · 매뉴얼
- new | Usage by feature | 기능별 사용량 화면
- new | Settings screen | 설정 화면
- new | Translation check dashboard | 번역 점검 대시보드
- new | Manual inside the app | 앱 안 매뉴얼
- new | Table column widths | 표의 열 폭 조절
- better | Shorter wording on every screen | 모든 화면의 문구를 간결하게 통일

## 0.7.0 - 2026-12-23
EQUIS lookup and check report | EQUIS 조회와 점검 보고서
- new | EQUIS status and dates by document number | 문서 번호로 EQUIS 상태와 날짜 조회
- new | Check report | 점검 보고서
- new | Links inside a document | 문서 안 링크
- better | Automatic clause numbers | 조항 번호 자동 매김
- better | Flowcharts edited on the drawing | 흐름도를 그림 위에서 바로 편집

## 0.6.0 - 2026-12-23
Suggested translations | 자동 번역
- new | Suggested translations for untranslated paragraphs | 번역하지 않은 문단의 번역 제안
- new | Check for differences in meaning between the two languages | 두 언어의 뜻 차이 점검

## 0.5.0 - 2026-12-23
Import from Word | Word 가져오기
- new | Import an existing Word document, split into two languages | 기존 Word 문서를 두 언어로 나눠 가져오기
- new | Compare side by side with the original Word | 원본 Word와 나란히 대조

## 0.4.0 - 2026-12-23
Reviews and flowcharts | 검토와 흐름도
- new | Review requests, comments and suggested edits | 검토 요청 · 의견 · 수정 제안
- new | Mails for review requests and due dates | 검토 요청과 마감 메일
- new | Flowchart drawing | 흐름도 그리기

## 0.3.0 - 2026-12-22
Windows app and operations | 윈도우 앱과 운영 준비
- new | Windows app | 윈도우 앱
- new | Daily backup and directory sync | 일간 백업과 직원 동기화

## 0.2.0 - 2026-12-22
Two languages and a new look | 두 언어와 새 화면
- new | English and Korean side by side, with checks between them | 국문 · 영문 나란히 보기와 비교 검사
- new | English and Korean in one PDF | 영문 · 국문을 PDF 하나로 출력
- better | Left menu and a colour per person | 왼쪽 메뉴와 사용자별 포인트 색

## 0.1.0 - 2026-12-21
First editor | 기본 편집기
- new | Markdown editing with autosave | 마크다운 편집과 자동 저장
- new | Preview, checks and PDF | 미리보기 · 검사 · PDF
- new | Confirm, publish and compare revisions | 확정 · 발행 · 개정 비교
