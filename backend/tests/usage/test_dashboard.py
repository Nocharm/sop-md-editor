"""GET /api/admin/usage — 사람 · 문서 · 확정 · PDF의 수와 앞 기간, 날마다 · 기능마다 · 부서마다 · 사람마다, 부서로 거르기."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.usage.features import SHOWN_FEATURES
from app.usage.stats import find_activity_step
from tests.documents import SRC, as_user, post_doc, put_source
from tests.usage import ADMIN, OUTSIDER, REVIEWER, WRITER, FakeClock, add_use, list_logins, make_document, read_usage, set_revision


@pytest.fixture(autouse=True)
def as_administrator(sysadmin: None) -> None:
    """이 파일은 모두 관리자의 화면이다."""


def test_only_an_administrator_reads_it_and_only_three_periods(client: TestClient) -> None:
    assert client.get("/api/admin/usage", headers=as_user(WRITER)).status_code == 403
    for days in ("8", "soon", ""):
        assert client.get("/api/admin/usage", params={"days": days}, headers=ADMIN).status_code == 422
    assert client.get("/api/admin/usage", params={"dept": "x" * 101}, headers=ADMIN).status_code == 422
    assert [read_usage(client, **params)["days"] for params in ({}, {"days": 7}, {"days": 90})] == [30, 7, 90]


def test_a_server_that_has_counted_nothing_answers_with_zeros(client: TestClient, usage_clock: FakeClock) -> None:
    usage = read_usage(client)
    assert (usage["since"], usage["persons"], usage["departments"]) == (None, [], [])
    assert usage["tiles"]["people"] == {"count": 0, "before": None, "series": [0] * 10}
    assert len(usage["daily"]) == 30 and {each["people"] for each in usage["daily"]} == {0}
    assert (usage["daily"][0]["day"], usage["daily"][-1]["day"]) == (usage["start"], usage["end"])
    assert usage["end"] == usage_clock.at.date().isoformat()
    assert [each["key"] for each in usage["features"]] == list(SHOWN_FEATURES)


def test_people_are_compared_only_with_a_whole_period_before(client: TestClient, usage_clock: FakeClock, people: None) -> None:
    now = usage_clock.at
    for login_id, days_ago in ((WRITER, 0), (WRITER, 1), (REVIEWER, 6), (OUTSIDER, 7), (WRITER, 12)):
        add_use(client, login_id, "open", now - timedelta(days=days_ago))
    assert read_usage(client, days=7)["tiles"]["people"] == {"count": 2, "before": None, "series": [1, 0, 0, 0, 0, 1, 1]}  # 앞 7일은 하루가 모자라다

    add_use(client, OUTSIDER, "open", now - timedelta(days=13))
    usage = read_usage(client, days=7)
    assert usage["tiles"]["people"]["before"] == 2
    assert usage["since"] == (now - timedelta(days=13)).date().isoformat()
    month = read_usage(client, days=30)
    assert (month["tiles"]["people"]["count"], month["tiles"]["people"]["before"]) == (3, None)
    assert [each["people"] for each in month["daily"]][-14:] == [1, 1, 0, 0, 0, 0, 1, 1, 0, 0, 0, 0, 1, 1]


def test_the_trend_of_ninety_days_goes_by_whole_weeks(client: TestClient, usage_clock: FakeClock) -> None:
    now = usage_clock.at
    for days_ago in (0, 6, 7, 83, 84, 89):
        add_use(client, "someone", "pdf", now - timedelta(days=days_ago), uses=2)
    usage = read_usage(client, days=90)
    assert (usage["series_days"], usage["series_step"]) == (7, 7)
    assert usage["tiles"]["pdfs"]["count"] == 12
    assert usage["tiles"]["pdfs"]["series"] == [2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2, 4]  # 최근 84일 — 여섯 날뿐인 맨 앞은 그리지 않는다


def test_weekends_do_not_make_the_trend_of_a_month_a_saw(client: TestClient, usage_clock: FakeClock) -> None:
    days = [usage_clock.at - timedelta(days=days_ago) for days_ago in range(40)]
    for at in days:
        if at.weekday() < 5:
            add_use(client, "a", "pdf", at)
    usage = read_usage(client, days=30)
    assert (usage["series_days"], usage["series_step"]) == (7, 3)
    assert usage["tiles"]["pdfs"]["series"] == [5] * 10  # 평일마다 한 번이면 어느 이레에나 다섯 번이다
    assert usage["tiles"]["people"]["series"] == [1] * 10


def test_features_come_most_used_first_and_opening_the_app_is_not_one(client: TestClient, usage_clock: FakeClock) -> None:
    now = usage_clock.at
    for login_id, feature, uses in (("a", "write", 4), ("b", "write", 3), ("a", "flow", 9), ("a", "open", 50), ("a", "gone_feature", 5)):
        add_use(client, login_id, feature, now, uses)
    add_use(client, "c", "check", now - timedelta(days=7), 99)  # 기간 밖
    features = read_usage(client, days=7)["features"]
    assert features[:2] == [{"key": "flow", "uses": 9, "people": 1}, {"key": "write", "uses": 7, "people": 2}]
    assert [each["key"] for each in features[2:]] == [key for key in SHOWN_FEATURES if key not in ("flow", "write")]
    assert {each["uses"] for each in features[2:]} == {0}


def test_each_person_has_a_name_what_they_did_and_fourteen_days(client: TestClient, usage_clock: FakeClock, people: None) -> None:
    now = usage_clock.at
    add_use(client, WRITER, "write", now - timedelta(hours=2), uses=8)
    add_use(client, WRITER, "write", now - timedelta(days=3), uses=2)
    add_use(client, WRITER, "comment", now - timedelta(days=3, hours=1), uses=1)
    add_use(client, WRITER, "open", now - timedelta(days=13), uses=1)  # 기간(7일) 밖이지만 활동 14일에는 든다
    add_use(client, REVIEWER, "comment", now, uses=5)
    add_use(client, "not.in.directory", "open", now - timedelta(days=1))
    for title in ("첫 문서", "둘째 문서"):
        assert put_source(client, post_doc(client, WRITER, title=title), WRITER, SRC, base=1).status_code == 200
    post_doc(client, WRITER)  # 만들기만 한 문서는 쓴 문서가 아니다

    usage = read_usage(client, days=7)
    assert list_logins(usage) == [REVIEWER, WRITER, "not.in.directory"]  # 마지막에 쓴 사람부터
    reviewer, writer, stranger = usage["persons"]
    assert writer["person"] == {"login_id": WRITER, "name": "Usage Writer", "korean_name": "쓰는이", "department": "Usage Team", "korean_dept": "사용팀"}
    assert (writer["documents"], writer["writes"], writer["comments"]) == (2, 10, 1)
    assert writer["last_at"].startswith((now - timedelta(hours=2)).isoformat(timespec="minutes")[:16])
    assert writer["activity"] == [1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2, 0, 0, 3]
    assert (reviewer["documents"], reviewer["writes"], reviewer["comments"]) == (0, 0, 5)
    assert (stranger["person"]["name"], stranger["writes"]) == ("", 0)
    assert usage["departments"] == [
        {"dept_code": "USE-DIV", "name": "Usage Division", "name_ko": "사용본부", "people": 1},
        {"dept_code": "USE-TEAM", "name": "Usage Team", "name_ko": "사용팀", "people": 1},
        {"dept_code": None, "name": "", "name_ko": "", "people": 1},
    ]


def test_the_steps_of_a_day_go_from_none_to_a_day_of_work() -> None:
    assert [find_activity_step(uses) for uses in (0, 1, 2, 3, 7, 8, 40)] == [0, 1, 1, 2, 2, 3, 3]


def test_a_department_takes_the_people_of_the_departments_below(client: TestClient, usage_clock: FakeClock, people: None) -> None:
    now = usage_clock.at
    for login_id in (WRITER, REVIEWER, OUTSIDER):
        add_use(client, login_id, "pdf", now)
    assert list_logins(read_usage(client, dept="USE-TEAM")) == [WRITER]
    division = read_usage(client, dept="USE-DIV")
    assert (sorted(list_logins(division)), division["dept_code"]) == ([REVIEWER, WRITER], "USE-DIV")
    assert (division["tiles"]["people"]["count"], division["tiles"]["pdfs"]["count"], division["daily"][-1]["people"]) == (2, 2, 2)
    assert next(each for each in division["features"] if each["key"] == "pdf") == {"key": "pdf", "uses": 2, "people": 2}
    assert {each["dept_code"] for each in division["departments"]} == {"USE-DIV", "USE-TEAM"}
    assert list_logins(read_usage(client, dept="NO-SUCH")) == []
    assert len(list_logins(read_usage(client, dept=""))) == 3  # 비우면 모두


def test_new_documents_and_confirmed_revisions_are_counted_by_who_did_it(client: TestClient, usage_clock: FakeClock, people: None) -> None:
    now = usage_clock.at
    make_document(client, now - timedelta(days=200))  # 기록이 앞 기간까지 닿는다
    ids = [make_document(client, now - timedelta(days=days_ago)) for days_ago in (0, 2, 9)]
    make_document(client, now, login_id=OUTSIDER)  # 부서가 다른 사람이 이 부서의 문서로 만든 것
    set_revision(client, ids[0], state="frozen", frozen_at=now, frozen_by=REVIEWER)
    set_revision(client, ids[2], state="published", frozen_at=now - timedelta(days=8), frozen_by=REVIEWER)

    team = read_usage(client, days=7, dept="USE-TEAM")["tiles"]
    assert (team["documents"]["count"], team["documents"]["before"], team["documents"]["series"]) == (2, 1, [0, 0, 0, 0, 1, 0, 1])
    assert team["confirmed"]["count"] == 0  # 확정한 사람은 본부 사람이다
    division = read_usage(client, days=7, dept="USE-DIV")["tiles"]
    assert (division["confirmed"]["count"], division["confirmed"]["before"]) == (1, 1)
    assert division["people"]["before"] is None and division["pdfs"]["before"] is None  # 세기 시작한 것은 문서보다 늦다
