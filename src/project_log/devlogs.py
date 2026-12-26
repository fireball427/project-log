"""Reads dev logs: one file with dated entries, or one file per day."""

import re
from dataclasses import dataclass, field
from datetime import date

DATE = re.compile(r"(?<!\d)(\d{4}-\d{2}-\d{2})(?!\d)")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*$")
BOLD_LINE = re.compile(r"^\*\*([^*]+?):?\*\*:?(\s*\(.*\))?$")
INLINE_LABEL = re.compile(
    r"^(?:[-*]\s+)?(?:\*\*)?([A-Za-z][A-Za-z /]{2,24}?)(?:\*\*)?:(?:\*\*)?\s+(\S.*)$"
)
DATED_BULLET = re.compile(
    r"^[-*]\s+(?:\*\*)?(\d{4}-\d{2}-\d{2})(?:\*\*)?\s*[-:\u2013\u2014]*\s*(.*)$"
)
BULLET = re.compile(r"^(?:[-*+]|\d+[.)])(?:\s+(.*))?$")
FENCE = re.compile(r"^\s*```[^`]*$")
# Before a colon only these count, so "Left sidebar: fixed" stays an ordinary point.
INLINE_LABELS = {"done", "what changed", "open", "still open", "open problems", "open questions"}
INLINE_LABELS |= {"next", "next step", "next steps", "todo", "left"}
NOTHING = {"", "-", "none", "nothing", "n/a"}

OPEN = "open"
NEXT = "next"
DONE = "done"
OTHER = "other"


@dataclass
class Section:
    kind: str
    label: str
    lines: list[str] = field(default_factory=list)


@dataclass
class Entry:
    day: str
    title: str
    sections: list[Section] = field(default_factory=list)


def section_kind(label: str) -> str:
    words = re.sub(r"[^a-z ]", " ", label.lower()).split()
    if not words or len(words) > 5:
        return OTHER
    if words[0] in {"next", "left", "todo"}:
        return NEXT
    if words[0] == "open" or words[:2] == ["still", "open"]:
        return OPEN
    if words[0] == "done" or words == ["what", "changed"]:
        return DONE
    return OTHER


def valid_day(text: str) -> bool:
    if not DATE.fullmatch(text):  # fromisoformat also takes week and compact dates
        return False
    try:
        date.fromisoformat(text)
    except ValueError:
        return False
    return True


def _dated(text: str) -> tuple[str, str] | None:
    """The date in a heading, and the heading without it."""
    match = DATE.search(text)
    if not match or not valid_day(match[1]):
        return None
    rest = text[: match.start()] + text[match.end() :]
    return match[1], rest.strip(" \t:-\u2013\u2014()")


def parse_log(text: str, file_day: str | None = None) -> list[Entry]:
    """All entries, newest first. `file_day` makes the whole text one entry for that day."""
    entries: list[Entry] = []
    entry = Entry(file_day, "") if file_day else None
    if entry:
        entries.append(entry)
    entry_level = 0
    in_code = False
    inline = False  # an "Open: ..." line covers itself and its indented lines only
    outer: Section | None = None

    def start(day: str, title: str, level: int) -> None:
        nonlocal entry, entry_level, inline, outer
        entry, entry_level, inline, outer = Entry(day, title), level, False, None
        entries.append(entry)

    for raw in text.splitlines():
        line = raw.rstrip()
        fence = FENCE.match(line) is not None
        if fence:
            in_code = not in_code
        if not in_code and not fence:
            heading = HEADING.match(line)
            if heading:
                level, label = len(heading[1]), heading[2]
                dated = _dated(label)
                # A date inside a deeper heading, as in "Next (by 2026-12-30)", starts nothing.
                deeper = entry is not None and level > entry_level
                if not file_day and dated and not (deeper and not label.startswith(dated[0])):
                    start(*dated, level)
                    continue
                if not file_day and entry and level <= entry_level:
                    entry = None
                if not entry:
                    continue
                if dated and level == 1:
                    entry.title = dated[1]
                    continue
                inline, outer = False, None
                entry.sections.append(Section(section_kind(label), label))
                continue
            bullet = DATED_BULLET.match(line)
            # Dated bullets are entries only outside a dated heading.
            if not file_day and bullet and valid_day(bullet[1]) and (not entry or entry_level == 7):
                start(bullet[1], "", 7)
                assert entry
                entry.sections.append(Section(OTHER, "", [bullet[2]]))
                continue
            if entry:
                bold = BOLD_LINE.match(line)
                if bold:
                    inline, outer = False, None
                    entry.sections.append(Section(section_kind(bold[1]), bold[1] + (bold[2] or "")))
                    continue
                label_line = INLINE_LABEL.match(line)
                if label_line and label_line[1].lower() in INLINE_LABELS:
                    if not inline:
                        outer = entry.sections[-1] if entry.sections else None
                    inline = True
                    entry.sections.append(
                        Section(section_kind(label_line[1]), label_line[1], ["- " + label_line[2]])
                    )
                    continue
        if not entry:
            continue
        if inline and line and not line.startswith((" ", "\t")):
            inline = False
            entry.sections.append(Section(outer.kind, outer.label) if outer else Section(OTHER, ""))
        if not entry.sections:
            entry.sections.append(Section(OTHER, ""))
        entry.sections[-1].lines.append(line)

    # Within one day the file's own direction says which entry is newer.
    if len(entries) > 1 and entries[0].day < entries[-1].day:
        entries.reverse()
    return sorted(entries, key=lambda e: e.day, reverse=True)


def items(section: Section) -> list[str]:
    """The section's points, one string each, without finished checkboxes."""
    found: list[str] = []
    gap = True
    for line in section.lines:
        text = line.strip()
        if not text:
            gap = True
            continue
        bullet = BULLET.match(text)
        indented = line.startswith(("  ", "\t"))
        # A box inside a point is a task of its own, whatever the state of its parent.
        box = bullet and re.match(r"\[[ xX]\]", bullet[1] or "")
        if bullet and (box or not (indented and found)):
            found.append((bullet[1] or "").strip())
        elif found and (indented or not gap):
            found[-1] += " " + ((bullet[1] or "") if bullet else text)
        else:
            found.append(text)
        gap = False
    kept = []
    for item in found:
        if re.match(r"\[[xX]\]", item):
            continue
        item = re.sub(r"^\[ \]\s*", "", item).strip()
        if item.lower().rstrip(".") not in NOTHING:
            kept.append(item)
    return kept


def latest(entries: list[Entry], kind: str) -> tuple[str, list[str]] | None:
    """The newest entry's points of this kind. An empty section means nothing is left."""
    for entry in entries:
        sections = [s for s in entry.sections if s.kind == kind]
        if sections:
            points = [item for s in sections for item in items(s)]
            return (entry.day, points) if points else None
    return None
