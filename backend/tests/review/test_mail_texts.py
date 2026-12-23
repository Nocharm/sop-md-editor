"""Review mail texts — golden mails (Korean first, English after "--"), name fallbacks, no doc number, clipping, the 30-line cap, two documents."""

from datetime import date

from app.review.mail_texts import (
    DIGEST_MAX_LINES,
    QUOTE_CLIP,
    DigestDoc,
    DigestLine,
    DocInfo,
    PersonNames,
    build_digest_mail,
    build_doc_label,
    build_due_mail,
    build_request_mail,
    flatten,
    read_label_number,
    read_subject_label,
)

DOC = DocInfo("칭량 SOP", "SOP-QA-001", "4")
LINK = "http://app.test/documents/3/revisions/5/review"  # 요청 · 마감 메일의 링크에는 lang이 없다(화면 언어로 열린다)
EDIT_LINK = "http://app.test/documents/3/revisions/5?lang=ko"
ASKER = PersonNames("jm", "Minseo Jung", "정민서")


def make_line(kind: str, who: str, thread_kind: str = "comment", *, wide: bool = False, quote: str = "", suggestion: str | None = None, body: str | None = None, applied: bool = False) -> DigestLine:
    return DigestLine(kind, PersonNames("x", korean_name=who), thread_kind, wide, quote, suggestion, body, applied)  # type: ignore[arg-type]


def test_the_request_mail_golden() -> None:
    mail = build_request_mail(doc=DOC, asker=ASKER, due_on=date(2026, 12, 30), message="6.2절 위주로 봐 주세요.", link=LINK)

    assert mail.subject == "[SOP] 검토 요청 · Review request: 칭량 SOP (SOP-QA-001 Rev. 4) · 12-30"
    assert mail.body == (
        "정민서 님이 검토를 요청했습니다.\n\n"
        "6.2절 위주로 봐 주세요.\n\n"
        "마감: 2026-12-30 (수)\n"
        f"열기: {LINK}\n\n"
        "--\n"
        "Minseo Jung asked you to review this document.\n"
        "Due: Wed 30 Dec 2026\n"
        f"Open: {LINK}\n"
    )


def test_the_request_mail_has_no_message_block_when_the_author_wrote_nothing() -> None:
    mail = build_request_mail(doc=DOC, asker=ASKER, due_on=date(2026, 12, 30), message="  \n ", link=LINK)

    assert mail.body.startswith("정민서 님이 검토를 요청했습니다.\n\n마감: ")


def test_the_authors_message_keeps_its_lines_but_loses_control_characters() -> None:
    mail = build_request_mail(doc=DOC, asker=ASKER, due_on=date(2026, 12, 30), message="첫 줄\r\n둘째 줄\x00\x07끝", link=LINK)

    assert "첫 줄\n둘째 줄  끝\n\n마감" in mail.body


def test_names_fall_back_in_each_language() -> None:
    korean_only = PersonNames("a.kim", korean_name="김아무")
    english_only = PersonNames("b.lee", name="Bee Lee")
    neither = PersonNames("c.park")

    assert (korean_only.get_ko(), korean_only.get_en()) == ("김아무", "김아무")  # 영어 쪽은 이름 → 한국어 이름 → 로그인 id
    assert (english_only.get_ko(), english_only.get_en()) == ("Bee Lee", "Bee Lee")
    assert (neither.get_ko(), neither.get_en()) == ("c.park", "c.park")
    mail = build_request_mail(doc=DOC, asker=neither, due_on=date(2026, 1, 5), message="", link=None)
    assert mail.body == "c.park 님이 검토를 요청했습니다.\n\n마감: 2026-01-05 (월)\n\n--\nc.park asked you to review this document.\nDue: Mon 5 Jan 2026\n"


def test_the_doc_label_drops_what_is_empty() -> None:
    assert build_doc_label(DocInfo("칭량 SOP", "", "")) == "칭량 SOP"
    assert build_doc_label(DocInfo("칭량 SOP", "SOP-QA-001", None)) == "칭량 SOP (SOP-QA-001)"
    assert build_doc_label(DocInfo("칭량 SOP", None, "Rev. 4")) == "칭량 SOP (Rev. 4)"  # 이미 Rev.로 시작하면 다시 붙이지 않는다
    assert build_doc_label(DocInfo("", "SOP-1", "2")) == "(제목 없음) (SOP-1 Rev. 2)"
    assert build_request_mail(doc=DocInfo("칭량 SOP"), asker=ASKER, due_on=date(2026, 12, 30), message="", link=None).subject == "[SOP] 검토 요청 · Review request: 칭량 SOP · 12-30"


def test_every_subject_can_be_read_back_to_its_document() -> None:
    """메일 줄에는 문서가 적혀 있지 않아 관리 화면이 제목에서 읽는다 — 짓는 꼴을 바꾸면 여기서 드러난다."""
    due_on = date(2026, 12, 30)
    for title, doc_no, rev, number in (("칭량: 원료 (고체)", "SOP-REV-001", "4", "SOP-REV-001"), ("칭량 SOP", "SOP-QA-001", None, "SOP-QA-001"), ("칭량 SOP", None, "Rev. 4", None), ("칭량 SOP", None, None, None)):
        doc = DocInfo(title, doc_no, rev)
        digest = build_digest_mail([DigestDoc(doc, LINK, [make_line("new", "이서준", body="봐 주세요")])])
        mails = [
            build_request_mail(doc=doc, asker=ASKER, due_on=due_on, message="", link=None),
            *(build_due_mail(doc=doc, due_on=due_on, is_due_today=today, link=None, is_changed=changed) for today in (True, False) for changed in (True, False)),
            digest,
        ]
        labels = {read_subject_label(mail.subject) for mail in mails}
        assert labels == {build_doc_label(doc)}
        assert {read_label_number(label) for label in labels} == {number}
    several = build_digest_mail([DigestDoc(DOC, LINK, [make_line("new", "이서준")]), DigestDoc(DocInfo("다른 문서"), LINK, [make_line("reply", "이서준")])])
    assert read_subject_label(several.subject) == "문서 2개 · 2 documents" and read_label_number("문서 2개 · 2 documents") is None
    assert read_subject_label("[SOP MD Editor] 메일 테스트 / Mail test") == "[SOP MD Editor] 메일 테스트 / Mail test"  # 문서 이야기가 아닌 제목은 그대로


def test_a_subject_loses_line_breaks_and_control_characters() -> None:
    mail = build_request_mail(doc=DocInfo("칭량\r\nSOP\x00\t끝"), asker=ASKER, due_on=date(2026, 12, 30), message="", link=None)

    assert mail.subject == "[SOP] 검토 요청 · Review request: 칭량 SOP 끝 · 12-30"
    assert flatten("a\n\n b\x1b c") == "a b c"


def test_the_due_mail_golden_and_its_same_day_wording() -> None:
    tomorrow = build_due_mail(doc=DOC, due_on=date(2026, 12, 30), is_due_today=False, link=LINK)
    today = build_due_mail(doc=DOC, due_on=date(2026, 12, 30), is_due_today=True, link=LINK)

    assert tomorrow.subject == "[SOP] 내일까지 검토 · Review due tomorrow: 칭량 SOP (SOP-QA-001 Rev. 4)"
    assert tomorrow.body == (
        "검토 마감이 내일입니다. 아직 '검토 완료'를 누르지 않았습니다.\n\n"
        "마감: 2026-12-30 (수)\n"
        f"열기: {LINK}\n\n"
        "--\n"
        "The review is due tomorrow. You have not marked it as done yet.\n"
        "Due: Wed 30 Dec 2026\n"
        f"Open: {LINK}\n"
    )
    assert today.subject.startswith("[SOP] 오늘까지 검토 · Review due today: ") and "due today." in today.body  # 서버가 꺼져 있다 마감일에 따라잡은 메일


def test_the_changed_due_mail_says_so_in_both_languages() -> None:
    mail = build_due_mail(doc=DOC, due_on=date(2026, 12, 30), is_due_today=True, link=LINK, is_changed=True)

    assert mail.subject == "[SOP] 마감 변경, 오늘까지 검토 · Due date changed, review due today: 칭량 SOP (SOP-QA-001 Rev. 4)"
    assert mail.body.startswith("검토 마감이 변경되었습니다. 새 마감은 오늘이며") and "The review due date has changed. It is now due today" in mail.body


def test_the_digest_mail_golden_for_one_document() -> None:
    lines = [
        make_line("new", "이서준", "suggestion", quote="±0.5%", suggestion="±0.3%"),
        make_line("new", "박지우", quote="닦는다", body="무엇으로 닦는지 적으면 좋겠습니다."),
        make_line("new", "김하늘", wide=True, body="전체적으로 좋습니다"),
        make_line("reply", "박지우", body="네 적겠습니다"),
        make_line("accepted", "정민서", "suggestion", quote="±0.5%", suggestion="±0.3%"),
        make_line("rejected", "정민서", "suggestion", quote="a", suggestion="b", body="근거가 없습니다"),
        make_line("resolved", "정민서", quote="닦는다", applied=True),
        make_line("reopened", "정민서", quote="닦는다"),
    ]

    mail = build_digest_mail([DigestDoc(DOC, EDIT_LINK, lines)])

    assert mail.subject == "[SOP] 새 의견 3 · 답글 1 · 처리 4 (3 new, 1 reply, 4 updates): 칭량 SOP (SOP-QA-001 Rev. 4)"
    assert mail.body == (
        '이서준 - 수정 제안: "±0.5%" → "±0.3%"\n'
        '박지우 - "닦는다": 무엇으로 닦는지 적으면 좋겠습니다.\n'
        "김하늘 - 문서 전체: 전체적으로 좋습니다\n"
        "박지우 - 답글: 네 적겠습니다\n"
        '정민서 - 반영: "±0.5%" → "±0.3%"\n'
        "정민서 - 거절: 근거가 없습니다\n"
        '정민서 - 직접 반영: "닦는다"\n'
        '정민서 - 다시 열림: "닦는다"\n\n'
        f"열기: {EDIT_LINK}\n\n"
        "--\n"
        "3 new comments, 1 reply and 4 updates\n"
        f"Open: {EDIT_LINK}\n"
    )


def test_more_kinds_and_a_deleting_suggestion() -> None:
    lines = [
        make_line("resolved", "정민서", quote="닦는다"),
        make_line("rejected", "정민서", "suggestion", quote="가나다", suggestion=""),
        make_line("follow_up", "정민서", "suggestion", quote="±0.5%", suggestion="±0.3%"),
        make_line("new", "정민서", quote="", body="이 문단 전체가 길다"),
    ]

    mail = build_digest_mail([DigestDoc(DocInfo("SOP"), None, lines)])

    assert mail.subject == "[SOP] 새 의견 1 · 처리 2 · 함께 수정할 항목 1 (1 new, 2 updates, 1 follow-up): SOP"
    assert mail.body.splitlines()[:4] == [
        '정민서 - 닫음: "닦는다"',
        '정민서 - 거절: "가나다" → (삭제)',
        '정민서 - 함께 수정할 항목: "±0.5%" → "±0.3%"',
        "정민서 - 문단 전체: 이 문단 전체가 길다",
    ]
    assert mail.body.endswith("--\n1 new comment, 2 updates and 1 follow-up\n")  # 링크가 없으면 Open 줄도 없다


def test_an_undo_task_is_counted_and_worded_apart_from_a_follow_up() -> None:
    undo = DigestLine("follow_up", PersonNames("x", korean_name="정민서"), "suggestion", False, "±0.5%", "±0.3%", None, False, True)
    only_undo = build_digest_mail([DigestDoc(DOC, None, [undo])])
    mixed = build_digest_mail([DigestDoc(DOC, None, [undo, make_line("follow_up", "박지우", "suggestion", quote="가", suggestion="나"), make_line("new", "김하늘", wide=True, body="좋음")])])

    assert only_undo.subject == "[SOP] 되돌릴 항목 1 (1 to undo): 칭량 SOP (SOP-QA-001 Rev. 4)"
    assert only_undo.body.splitlines()[0] == '정민서 - 되돌릴 항목(이미 수정했다면 되돌리세요): "±0.5%" → "±0.3%"'
    assert only_undo.body.endswith("--\n1 to undo\n")
    assert mixed.subject == "[SOP] 새 의견 1 · 함께 수정할 항목 1 · 되돌릴 항목 1 (1 new, 1 follow-up, 1 to undo): 칭량 SOP (SOP-QA-001 Rev. 4)"
    assert mixed.body.splitlines()[:3] == [
        '정민서 - 되돌릴 항목(이미 수정했다면 되돌리세요): "±0.5%" → "±0.3%"',
        '박지우 - 함께 수정할 항목: "가" → "나"',
        "김하늘 - 문서 전체: 좋음",
    ]
    assert mixed.body.endswith("--\n1 new comment, 1 follow-up and 1 to undo\n")


def test_long_text_is_cut_at_eighty_characters() -> None:
    long = "가" * 200
    line = make_line("new", "이서준", "suggestion", quote=long, suggestion=long, body=long)

    mail = build_digest_mail([DigestDoc(DOC, EDIT_LINK, [line])])

    cut = "가" * QUOTE_CLIP + "…"
    assert mail.body.splitlines()[0] == f'이서준 - 수정 제안: "{cut}" → "{cut}" ({cut})'


def test_a_digest_over_thirty_lines_says_how_many_more() -> None:
    lines = [make_line("reply", "박지우", body=f"답 {number}") for number in range(DIGEST_MAX_LINES + 5)]

    mail = build_digest_mail([DigestDoc(DOC, EDIT_LINK, lines)])

    body_lines = mail.body.splitlines()
    assert body_lines[DIGEST_MAX_LINES - 1] == f"박지우 - 답글: 답 {DIGEST_MAX_LINES - 1}"
    assert body_lines[DIGEST_MAX_LINES] == "외 5개"
    assert mail.subject == f"[SOP] 답글 {DIGEST_MAX_LINES + 5} ({DIGEST_MAX_LINES + 5} replies): 칭량 SOP (SOP-QA-001 Rev. 4)"  # 제목의 수는 모두


def test_two_documents_share_one_mail_with_a_link_each() -> None:
    other = DocInfo("세척 WI", "WI-PD-002", "")
    mail = build_digest_mail(
        [
            DigestDoc(DOC, EDIT_LINK, [make_line("new", "이서준", quote="닦는다", body="구체적으로"), make_line("reply", "박지우", body="네")]),
            DigestDoc(other, "http://app.test/documents/4/revisions/9/review?lang=ko", [make_line("new", "김하늘", wide=True, body="좋음")]),
        ]
    )

    assert mail.subject == "[SOP] 새 의견 2 · 답글 1 (2 new, 1 reply): 문서 2개 · 2 documents"
    assert mail.body == (
        "칭량 SOP (SOP-QA-001 Rev. 4)\n"
        '  이서준 - "닦는다": 구체적으로\n'
        "  박지우 - 답글: 네\n"
        f"  열기: {EDIT_LINK}\n\n"
        "세척 WI (WI-PD-002)\n"
        "  김하늘 - 문서 전체: 좋음\n"
        "  열기: http://app.test/documents/4/revisions/9/review?lang=ko\n\n"
        "--\n"
        "2 new comments and 1 reply\n"
        f"Open: 칭량 SOP (SOP-QA-001 Rev. 4): {EDIT_LINK}\n"
        "Open: 세척 WI (WI-PD-002): http://app.test/documents/4/revisions/9/review?lang=ko\n"
    )
