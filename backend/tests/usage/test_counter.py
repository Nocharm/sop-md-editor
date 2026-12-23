"""세는 규칙(순수) — 이어서 쓴 것은 한 번, 날마다 따로, 쓰지 못한 것은 되돌려 더한다."""

from datetime import date, datetime, timedelta

from sqlalchemy.dialects import postgresql, sqlite

from app.clock import KST
from app.usage.counter import UseCounter, build_upsert

START = datetime(2026, 12, 24, 9, 0, tzinfo=KST)
TODAY = date(2026, 12, 24)


def read_uses(counter: UseCounter, at: datetime = START) -> dict[tuple[date, str, str], int]:
    return {key: use.uses for key, use in counter.take(at).items()}


def test_an_hour_of_autosaves_is_one_use_and_a_pause_starts_another() -> None:
    counter = UseCounter()
    for second in range(0, 3600, 5):
        counter.add("a", "write", START + timedelta(seconds=second))
    last = START + timedelta(seconds=3595)
    counter.add("a", "write", last + timedelta(minutes=10))  # 꼭 10분까지는 이어 쓴 것이다
    counter.add("a", "write", last + timedelta(minutes=20, seconds=1))
    [(key, use)] = counter.take(START).items()
    assert (key, use.uses, use.last_at) == ((TODAY, "a", "write"), 2, last + timedelta(minutes=20, seconds=1))


def test_people_and_features_are_counted_apart() -> None:
    counter = UseCounter()
    for login_id, feature in (("a", "write"), ("a", "pdf"), ("b", "write"), ("a", "write")):
        counter.add(login_id, feature, START)
    assert read_uses(counter) == {(TODAY, "a", "write"): 1, (TODAY, "a", "pdf"): 1, (TODAY, "b", "write"): 1}


def test_work_past_midnight_counts_on_both_days() -> None:
    counter = UseCounter()
    night = datetime(2026, 12, 24, 23, 58, tzinfo=KST)
    for minutes in (0, 4, 6):
        counter.add("a", "write", night + timedelta(minutes=minutes))
    assert read_uses(counter) == {(TODAY, "a", "write"): 1, (TODAY + timedelta(days=1), "a", "write"): 1}


def test_a_stretch_goes_on_after_the_rows_were_written() -> None:
    counter = UseCounter()
    counter.add("a", "write", START)
    assert read_uses(counter, START + timedelta(minutes=1)) == {(TODAY, "a", "write"): 1}
    counter.add("a", "write", START + timedelta(minutes=2))
    assert read_uses(counter) == {(TODAY, "a", "write"): 0}  # 마지막 때만 옮긴다


def test_what_could_not_be_written_is_added_to_what_came_since() -> None:
    counter = UseCounter()
    counter.add("a", "write", START)
    counter.add("b", "write", START)
    taken = counter.take(START)
    later = START + timedelta(minutes=30)
    counter.add("a", "write", later)
    counter.put_back(taken)
    found = counter.take(later)
    assert {key: (use.uses, use.last_at) for key, use in found.items()} == {(TODAY, "a", "write"): (2, later), (TODAY, "b", "write"): (1, START)}


def test_both_databases_add_to_the_row_that_is_there() -> None:
    for name, dialect in (("postgresql", postgresql.dialect()), ("sqlite", sqlite.dialect())):
        text = " ".join(str(build_upsert(name).compile(dialect=dialect)).split())
        assert "ON CONFLICT (day, login_id, feature) DO UPDATE SET uses = (usage_days.uses + excluded.uses), last_at = excluded.last_at" in text, name
