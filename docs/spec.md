# Project log: how it works

## Purpose
Answer two questions in under a minute, with nothing to fill in: what happened across all my
projects, and what did I leave unfinished?

## What the user sees
- **Thread:** one vertical line per project, newest work at the top. It ends at the last day with
  work, so a thread that stops low on the page has gone cold.
- **Star:** one day of work on one project. More commits make it bigger. A flare means a dev log
  entry was written that day. A hollow ring beside it means a branch whose last commit is dated that day is not
  merged.
- **Day detail:** choosing a star or its row shows the log entry and the commits.
- **Loose ends:** per project: branches not merged, commits not pushed, files not committed,
  repositories without a remote, and the latest "open" and "next" from its dev log.
- **Start here:** at most three suggestions, one for each question below.
- **Could be cleaned up:** branches that probably aren't needed any more, each with the reason.
- **Hide:** any loose end can be hidden. It comes back by itself when it changes: other commits,
  another list of changed files, another status or another text.
- **Quiet projects:** untouched for 14 days; folded away, never hidden without a count.

## First run
Without a `config.toml`, a run in a terminal asks which folder holds the projects, takes the name and
email from git's settings (or asks, if there are none), and writes the file. It never replaces one.
Without a terminal it only says that the settings are missing.

## Refresh to update
With `--serve`, every browser refresh rebuilds the page from the folders as they are then. A rebuild
that fails shows why, not an older page. The server answers only this machine, serves only the page,
and refuses requests sent to another host name. Without `--serve` the page is a file, as built.

## Rules that always hold
1. Source folders are only read. Git runs without optional locks and never fetches.
2. One piece of work is counted once, even if it sits on several branches, clones or worktrees.
3. A branch counts as merged if its commits, the same patches, or its exact files are already in
   the main branch. Main means the local one or the last fetched remote one.
4. A branch wholly contained in another unmerged branch is listed under that branch.
5. "Open" and "next" come only from the newest log entry that has them, and show its date.
6. A repository or log that can't be read is named on the page. It never disappears silently.
7. Text from notes and commits is shown as text, never run as HTML.
8. The page never deletes or changes a branch. It only names it.
9. Hidden loose ends are counted on the page, with a way to show them again.
10. The generated page stays out of git, because it quotes private notes.

## Worked example
`shop` (code) and `shop-notes` (log) become the project "shop". Monday: 3 commits and a log entry
make one large flared star. Tuesday: 1 commit on `basket`, not merged, makes a small star with a
ring. Loose ends lists `basket`, plus Monday's "next".

## Start here
| Slot | Question | Picked |
|---|---|---|
| Protect | What could be lost? | A repository without a remote in an active project; then the active project with the most commits not pushed; then a quiet repository without a remote |
| Finish | What is nearly done? | The unmerged branch with the most commits in an active project, last touched before today |
| Continue | Where was I? | The first "next" point of the active project worked on last |

A slot with nothing to show is left out. Hiding a suggestion moves the slot on to the next one.

## Could be cleaned up
Listed with the reason, newest work left alone:
- its work is in the main branch, by the same proof as rule 3, and it is at least 7 days old;
- its work is also in another unmerged branch, and it is at least 7 days old;
- it isn't merged and nobody touched it for 30 days: look before deleting. It stays under "Not
  merged" too.

The reason says only what is proven. Main may have undone work it once had, so files or patches found
there are "in the history of main", and patches also say to look first, because git ignores spaces
when it compares them. A branch that holds the work of others names them.

Age counts from the last commit made on it, including an amend or rebase. If a branch's commits are
in main but it also has merge commits of its own, the page says to check those, because git doesn't
compare them. Equal titles and dates are never proof: an amended commit keeps both.

A branch that is checked out in a folder says so, because git refuses to delete it.

## Awkward cases
| Case | Result |
|---|---|
| Repository with no commits | Left out unless it has a log |
| No main branch | The checked-out or only branch is used as main; with neither, it is named |
| The only unmerged change is inside a merge commit | Not under "Not merged", but its clean-up reason says to check its merges |
| Repository or worktree with its own filter programs | Named; uncommitted files there aren't checked, as git would run them. Filters from the user's global or system settings still run |
| Submodule | Its parent only compares the submodule's commit, so changes inside it are seen when it is read as its own repository: within the search depth, and with a commit by you |
| Log with no dates | Named as a log that couldn't be read |
| A date in another form, such as a week (`2026-W51`) | Not read as a date: only YYYY-MM-DD |
| Same date twice in a log | Both entries kept, one star |
| One log in several worktrees | Entries with the same date and title count once, as worded in the copy with the newest entry, or the one edited last. Untitled entries of one date count once only if their text is the same, so an edited one shows both ways |
| Oldest-first and newest-first logs | Order is worked out from the dates |
| Git fails or takes over 20 seconds | That repository is named under "Couldn't read" |
| A commit of yours has no readable date | Its repository is named and left out |
| A repository, worktree or log path isn't valid UTF-8 | Named, with the bytes escaped, and not read. In a daily log's file name they are only escaped |

## Decisions
- A separate page, not part of another app, so it opens when nothing else is running.
- No AI or database. The only server is the optional `--serve`, because a file can't rebuild itself.
- A local model may write a weekly summary later, if one is missed.
- Python's standard library and one HTML file, so there is nothing to keep updated.

## Possible later
- Update by itself, without a refresh.
