from datetime import date

from hypothesis import given
from hypothesis import strategies as st

from project_log.devlogs import (
    NEXT,
    OPEN,
    Section,
    items,
    latest,
    parse_log,
    section_kind,
    valid_day,
)


def test_newest_first_file_with_heading_sections() -> None:
    entries = parse_log(
        "# Dev log\n\n## 2026-12-19 - API contract\n### Done\n- a\n### Open\n- b\n"
        "## 2026-12-18\n**Next step**\n- old\n"
    )
    assert [(e.day, e.title) for e in entries] == [
        ("2026-12-19", "API contract"),
        ("2026-12-18", ""),
    ]
    assert latest(entries, OPEN) == ("2026-12-19", ["b"])
    assert latest(entries, NEXT) == ("2026-12-18", ["old"])


def test_oldest_first_file_puts_the_later_entry_of_a_day_first() -> None:
    entries = parse_log(
        "## 2026-12-03: one\n**Next step**\n- first\n## 2026-12-04: two\n**Next step**\n- second\n"
        "## 2026-12-04: three\n**Next step**\n- third\n"
    )
    assert [e.title for e in entries] == ["three", "two", "one"]
    assert latest(entries, NEXT) == ("2026-12-04", ["third"])


def test_daily_file_joins_the_open_points_of_all_topics() -> None:
    entries = parse_log(
        "# 2026-12-25\n## Web\n### Open\n- x\n## Notes\n### Open\n- y\n", "2026-12-25"
    )
    assert len(entries) == 1
    assert latest(entries, OPEN) == ("2026-12-25", ["x", "y"])


def test_dated_bullets_and_an_undated_section_before_them() -> None:
    entries = parse_log(
        "### Current state\n- x\n### History\n- 2026-11-05 \u2014 a\n- 2026-11-06 \u2014 b\n"
    )
    assert [(e.day, e.sections[0].lines) for e in entries] == [
        ("2026-11-06", ["b"]),
        ("2026-11-05", ["a"]),
    ]


def test_inline_label_covers_only_its_own_line() -> None:
    entries = parse_log("## 2026-12-24\n- built it\n- Open: check it\n  on the phone\n- fixed it\n")
    assert latest(entries, OPEN) == ("2026-12-24", ["check it on the phone"])
    assert entries[0].sections[-1].lines == ["- fixed it"]


def test_an_empty_open_section_means_nothing_is_open() -> None:
    assert (
        latest(parse_log("## 2026-12-24\n### Open\n-\n## 2026-12-23\n### Open\n- old\n"), OPEN)
        is None
    )


def test_dates_in_code_blocks_and_impossible_dates_start_nothing() -> None:
    assert len(parse_log("## 2026-12-24\n```\n## 2026-01-01\n```\n## 2026-13-40\n")) == 1
    assert parse_log("no dates here") == []


def test_items_skip_finished_boxes_and_join_wrapped_lines() -> None:
    section = Section(
        OPEN, "Open", ["- [x] done", "- [ ] still", "  to do", "", "A sentence", "that wraps."]
    )
    assert items(section) == ["still to do", "A sentence that wraps."]


def test_bold_label_with_a_note_behind_it() -> None:
    entries = parse_log("## 2026-12-24\n**Next step** (branch `x`)\n- go\n")
    assert latest(entries, NEXT) == ("2026-12-24", ["go"])


def test_a_date_inside_a_deeper_heading_starts_nothing() -> None:
    entries = parse_log("## 2026-12-24\n### Next (by 2026-12-30)\n- ship\n")
    assert latest(entries, NEXT) == ("2026-12-24", ["ship"])


def test_a_point_that_starts_like_a_label_stays_where_it_is() -> None:
    text = "## 2026-12-24\n### Done\n- Left sidebar: fixed\n- Open PR for login: merged\n"
    entries = parse_log(text)
    assert latest(entries, OPEN) is None and latest(entries, NEXT) is None
    assert len(entries[0].sections[0].lines) == 2


def test_an_unfinished_box_under_a_finished_one_is_kept() -> None:
    assert items(Section(OPEN, "Open", ["- [x] set up", "  - [ ] migrate"])) == ["migrate"]


def test_code_closed_on_its_own_line_does_not_swallow_the_rest() -> None:
    assert len(parse_log("## 2026-12-24\n```f()``` works\n## 2026-12-23\n- x\n")) == 2


def test_section_names() -> None:
    assert section_kind("Left / next") == NEXT
    assert section_kind("Open problems") == OPEN
    assert section_kind("Opening the app for the first time today") != OPEN


@given(st.text())
def test_any_text_is_read_without_failing(text: str) -> None:
    for entry in parse_log(text):
        date.fromisoformat(entry.day)
        for section in entry.sections:
            items(section)


@given(st.lists(st.dates(), min_size=1), st.booleans())
def test_every_dated_heading_becomes_one_entry_newest_first(days: list[date], rising: bool) -> None:
    ordered = sorted(days, reverse=not rising)
    entries = parse_log("\n".join(f"## {day.isoformat()}\n- x" for day in ordered))
    assert [e.day for e in entries] == [d.isoformat() for d in sorted(days, reverse=True)]


def test_only_a_full_calendar_date_is_a_day() -> None:
    assert valid_day("2026-12-24")
    for text in ("2026-W51", "2026-W51-4", "20261224", "2026-02-30"):
        assert not valid_day(text)
