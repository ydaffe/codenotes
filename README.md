# codenotes

Plain Markdown notes about a codebase, and one small script to search them.

Coding agents can read code well. What they can't see is why it is like that, what
was tried before, and what will break. codenotes keeps that in a `notes/` folder,
finds the right paragraph when it's needed, and warns when the code has changed
since the note was written.

It is one Python file of under 50 KB. It has no dependencies, index, database or background process.

## Start

Copy `codenotes.py` into your project, then:

```bash
python3 codenotes.py init       # makes notes/
python3 codenotes.py agent      # adds about 230 tokens of instructions to AGENTS.md or CLAUDE.md
python3 codenotes.py suggest    # busy files with no note yet: good places to start
```

Or install it once for every project with `uv tool install .` or `pipx install .` from
this folder. The command is then `codenotes`. On Windows, use `python` instead of `python3`.

## Write a note

```bash
codenotes new "Why webhooks are retried twice" \
  --tags payments,billing \
  --files "src/webhooks.py#handle_event" \
  --body "The provider sends duplicates within 5 seconds, so ..."
```

That makes an ordinary Markdown file you can edit anywhere:

```markdown
---
title: Why webhooks are retried twice
tags: payments, billing
files: src/webhooks.py#handle_event
checked: 2026-12-26
seen: 3fb1c2a9d0
---

The provider sends duplicates within 5 seconds, so ...
```

`files` takes paths, folders, globs, and `path#function` or `path#Class.method`.
Prefer the `#` form: the note is then only questioned when that function changes.
Link notes to each other with `[[another-note]]`.

If your project has words of its own that mean the same, list them in `notes/_words.md`.
Search then tries each one:

```markdown
- login = sign in, SSO
- tenant = workspace, organisation
```

## Commands

| Command | What it does |
|---|---|
| `search WORDS` | The best paragraphs from your notes, within a token budget. Give several wordings as `login / sign in`. If the notes say little, it also shows matching definitions in the code. |
| `where NAME` | Where a function or class is defined and used, read from the code itself |
| `why NAME` | The commit messages behind a function, plus its notes and `WHY:`, `HACK:` or `NOTE:` comments. Needs git |
| `for FILE` | Notes that cover a file |
| `check` | Notes whose code changed, plus broken links. Exits 1 if there are any, so it works in CI. Also reminds you of old notes that name no files |
| `changes NOTE` | What changed in the code since the note was last checked. Needs git |
| `verify NOTE` | Says you re-read a note and it is still right |
| `suggest` | Files that change often and have no note |
| `show`, `list`, `new`, `init`, `agent` | As named. Each has `--help` |

## Is this the right tool?

Read [docs/tradeoffs.md](docs/tradeoffs.md) first. In short: use codenotes for reasons
and decisions in a project you or your team work on. Use a graph tool for call chains,
impact analysis, or a first look at a large codebase nobody has written about.

## Development

```bash
python -m unittest discover tests
python bench/bench.py 1000
```

codenotes was inspired by [Graphify](https://github.com/Graphify-Labs/graphify). It is
written from scratch, shares no code with it, and is not affiliated with it.
MIT licensed.
