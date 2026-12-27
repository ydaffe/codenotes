# Trade-offs

codenotes replaces a generated map of the code with a few notes written on purpose.
That makes it small. It also gives things up.

## What you lose compared with Graphify

- **Call chains.** Graphify can show the path from A to B, or everything a change could
  affect. `codenotes where` shows direct uses only.
- **Telling same-named functions apart.** `where save` lists every `save`. Writing
  `where Model.save` puts the likely one first, but uses are not sorted by owner.
- **A map on day one.** Graphify covers a whole project in minutes. Notes start empty.
- **PDFs, images and video.** codenotes reads Markdown.

## Where notes fail

- **Nobody writes them.** This is the most likely way for it to fail. `suggest` shows where
  to start, and `why` finds reasons already written in commit messages and comments. That only
  helps if they give reasons: "fix bug" says nothing. `agent` asks coding agents to save what they learned.
- **They go out of date.** A wrong note is worse than none. codenotes marks a note
  STALE when its code changes, and `changes` shows the difference, but someone still has to
  judge whether it matters. A note without `files:` only gets a reminder after 90 days.
- **Too many warnings.** A note tied to a whole busy file is stale most of the time, and
  people learn to ignore it. Tie notes to `path#function`.
- **Different words.** Search matches words, endings and small typos, not meaning. "Sign in"
  won't find a note that only says "login", unless the search gives both wordings or
  `notes/_words.md` says they are the same. Coding agents are told to give several.
- **Guesses.** `where` recognises definitions with patterns, not a parser. It can miss unusual
  styles, and it can't see dynamic calls.

## Measured

Taken on 26 December 2026 on a 2-core Linux machine. Graphify was version 0.9.134.

| | Graphify | codenotes |
|---|---|---|
| Installed | 162 MB, or 1,077 MB with every extra | about 50 KB |
| Data for FastAPI (3,306 files) | 83 MB, built in 41 s | your notes |
| Data for Django (7,109 files) | 178 MB, built in 114 s | your notes |
| 1,000 generated notes | not measured | 1.8 MB, 0.8 s a search |
| Instructions in every session | 1,704 characters | about 950 characters |

Graphify can grow well past those sizes. Once its groups have been named, it saves
a dated copy of the graph on each day it rebuilds, and we found no code that removes old copies.
`GRAPHIFY_NO_BACKUP=1` turns that off.

`where` was scored on 200 random names from Django's own source, against Python's parser.
It found all 350 definitions and reported 1 extra line. In JavaScript it recognised 99.9% of
3,680 functions, methods and classes of three or more lines in three.js, Express, Lodash and Vue.
Other languages have pattern tests, but have not been scored this way.

Search was scored by hiding headings in the Django and FastAPI documentation and searching for
them. The right section was among the first three for 72% of Django headings and 66% of FastAPI's.

How much each tool improves an agent's answers was not measured.
