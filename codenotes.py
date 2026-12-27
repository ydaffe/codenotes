#!/usr/bin/env python3
"""codenotes: plain Markdown notes about a codebase, and one small script to search them.

There is no index, no database and nothing to install besides Python 3.9+.
Every command reads the files as they are right now.
"""
import argparse
import datetime
import difflib
import hashlib
import json
import math
import os
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

__version__ = "0.1.0"

NOTES = "notes"
TEMPLATE = "_template.md"  # marks the project root, and is what `new` copies
SAME_WORDS = "_words.md"  # optional lines such as: login = sign in, SSO

DEFAULT_TEMPLATE = """\
---
title: {title}
tags: {tags}
files: {files}
---

## Why it is like this

## What will bite you

## Where to start
"""


class Problem(Exception):
    """Something the person can fix. Shown as one line, without a traceback."""


# ---------------------------------------------------------------- finding files


def find_root(start=None):
    """The nearest folder, going up, that holds notes/_template.md."""
    here = Path(start or os.getcwd()).resolve()
    for folder in (here, *here.parents):
        if (folder / NOTES / TEMPLATE).is_file():
            return folder
    raise Problem("no notes folder here or above. Start one with: codenotes init")


def write(path, text):
    # Always \n, so a note has the same bytes on Windows, macOS and Linux.
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


SKIP_DIRS = {
    ".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__",
    "dist", "build", "target", ".next", ".tox", ".mypy_cache", "graphify-out",
}


def walk(folder):
    """Every file under a folder, leaving out dependency and build folders."""
    for base, dirs, names in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(names):
            yield Path(base) / name


def project_files(root):
    """Every file that belongs to the project: not ignored by git, not a dependency, not a note."""
    listed = git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    paths = walk(root) if listed is None else (root / name for name in listed.split("\0") if name)
    for path in paths:
        parts = path.relative_to(root).parts
        if parts[0] != NOTES and SKIP_DIRS.isdisjoint(parts[:-1]):
            yield path


def git(root, *args, raw=False):
    """Output of a git command run in root, or None when git cannot help."""
    try:
        done = subprocess.run(
            ["git", "-C", str(root), *args], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
        )
    except OSError:
        return None
    # git grep exits 1 for "nothing found", which is an answer.
    if done.returncode == 0 or (args[0] == "grep" and done.returncode == 1):
        return done.stdout if raw else done.stdout.decode("utf-8", "replace")
    return None


# --------------------------------------------------------------- reading notes


def as_list(value):
    if isinstance(value, list):
        return value
    if value.startswith("[") and value.endswith("]"):
        value = value[1:-1]
    return [item.strip().strip("\"'") for item in value.split(",") if item.strip()]


def split_lines(text):
    """Lines as git and editors count them.

    str.splitlines also cuts at form feeds and a few Unicode characters, which would give
    wrong line numbers and turn those characters into newlines when a note is written back.
    """
    lines = text.replace("\r\n", "\n").split("\n")
    return lines[:-1] if lines[-1] == "" else lines


def parse(text):
    """Split a note into (meta, body lines, line number of the first body line).

    Only the small part of YAML that notes need: `key: value`, comma lists,
    [a, b] lists and "- item" lists. meta is None when the block never closes.
    """
    lines = split_lines(text)
    if not lines or lines[0].strip() != "---":
        return {}, lines, 1
    meta, key = {}, None
    for number, line in enumerate(lines[1:], 1):
        bare = line.strip()
        if bare == "---":
            return meta, lines[number + 1:], number + 2
        if bare.startswith("- ") and key:
            if not isinstance(meta[key], list):
                meta[key] = []
            meta[key].append(bare[2:].strip().strip("\"'"))
        elif ":" in bare and not bare.startswith("#"):
            key, _, value = bare.partition(":")
            key, value = key.strip().lower(), value.strip()
            if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1].replace("''", "'") if value[0] == "'" else value[1:-1]
            meta[key] = value
    return None, lines, 1


@dataclass
class Note:
    slug: str
    path: Path
    title: str
    lines: list
    first_line: int
    tags: list = field(default_factory=list)
    files: list = field(default_factory=list)
    seen: list = field(default_factory=list)
    checked: str = ""
    broken: bool = False


def load_note(path, folder):
    meta, lines, first_line = parse(path.read_text(encoding="utf-8-sig", errors="replace"))
    broken = meta is None
    meta = meta or {}
    slug = path.relative_to(folder).with_suffix("").as_posix()
    title = meta.get("title")
    if not title or isinstance(title, list):
        heading = next((line.lstrip("# ") for line in lines if line.startswith("# ")), "")
        title = heading or slug
    return Note(
        slug=slug,
        path=path,
        title=title,
        lines=lines,
        first_line=first_line,
        tags=as_list(meta.get("tags", "")),
        files=as_list(meta.get("files", "")),
        seen=as_list(meta.get("seen", "")),
        checked=str(meta.get("checked", "")),
        broken=broken,
    )


def load_notes(root):
    folder = root / NOTES
    paths = sorted(p for p in folder.rglob("*.md") if p.is_file() and not p.name.startswith("_"))
    return [load_note(path, folder) for path in paths]


def get_note(notes, name):
    """Look a note up by slug, file name or path, so whatever `search` printed works."""
    wanted = name.replace("\\", "/")
    if wanted.endswith(".md"):
        wanted = wanted[:-3]
    if wanted.startswith("./"):
        wanted = wanted[2:]
    if wanted.startswith(NOTES + "/"):
        wanted = wanted[len(NOTES) + 1:]
    for note in notes:
        if note.slug == wanted:
            return note
    ends = [n for n in notes if n.slug.rsplit("/", 1)[-1] == wanted]
    if len(ends) == 1:
        return ends[0]
    if ends:
        raise Problem(f"'{name}' could be: " + ", ".join(n.slug for n in ends))
    close = difflib.get_close_matches(wanted, [n.slug for n in notes], 3, 0.5)
    raise Problem(f"no note called '{name}'" + (f". Close: {', '.join(close)}" if close else ""))


WIKI_LINK = re.compile(r"\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]")


def links(note):
    """Slugs this note points at with [[slug]], leaving out code blocks and code spans."""
    found = []
    for line, fenced in zip(note.lines, in_code(note.lines)):
        if not fenced:
            found += [m.strip() for m in WIKI_LINK.findall(re.sub(r"`[^`]*`", "", line))]
    return list(dict.fromkeys(found))


# ------------------------------------------------- tying notes to source files


def covered(root, pattern):
    """The files a `files:` entry stands for: a path, a folder or a glob like src/**/*.py."""
    root = root.resolve()
    pattern = pattern.partition("#")[0]
    pattern = pattern.replace("\\", "/").rstrip("/")
    if not pattern or pattern.startswith("/") or ":" in pattern or ".." in pattern.split("/"):
        return []  # a note may only point inside its own project
    exact = root / pattern  # tried first: src/[id].tsx is a real file name, not a glob
    if exact.is_file():
        found = [exact]
    else:
        # Build output and ignored files differ between machines, so they must not make a note stale.
        if exact.is_dir():
            found = [p for p in project_files(root) if exact == root or exact in p.parents]
        else:
            # Python before 3.13 reads a final ** as folders only.
            matches = set(root.glob(pattern + "/*" if pattern.endswith("**") else pattern))
            found = [p for p in project_files(root) if p in matches]
        found = [p for p in found if p.is_file()]
    return sorted(p for p in found if root in p.resolve().parents)


def span(lines, name):
    """Where one definition, such as login or Session.close, starts and ends. None when it is not there.

    Decorators above it count as part of it. The end is a guess from indentation and braces,
    which holds for Python and for normally formatted code.
    """
    start, end = 0, len(lines)
    for part in name.split("."):
        start = next((i for i in range(start, end) if is_definition(part, lines[i])), None)
        if start is None:
            return None
        end = end_of(lines, start, end)
    while not lines[end - 1].strip():
        end -= 1
    return with_decorators(lines, start), end


OPENS = re.compile(r"\{\s*(?://.*|/\*.*\*/\s*)?$")
DIRECTIVE = re.compile(r"#\s*(?:if|ifdef|ifndef|elif|else|endif|define|undef|pragma|include|error)\b")


def indent(line):
    return len(line) - len(line.lstrip())


def end_of(lines, start, limit, strings=True):
    """The line after a definition: its closing brace, or the next line indented no deeper."""
    depth, braced, quote = indent(lines[start]), False, None
    for i in range(start, limit):
        line, bare = lines[i], lines[i].strip()
        if i > start and bare and not quote and indent(line) <= depth:
            if bare[0] == "}" and (braced or indent(line) == depth):
                return i + 1
            # Inside braces, or in C between #if and #endif, text may sit at the margin.
            if not braced and not DIRECTIVE.match(bare) and bare[0] not in ")]{":
                return i
        if not quote and (i == start or indent(line) <= depth) and OPENS.search(line):
            braced = True
        for mark in re.findall(r"\"\"\"|\'\'\'", line) if strings else ():
            quote = None if quote == mark else quote or mark
    # A quote that never closes was not really a string, so look again without them.
    return end_of(lines, start, limit, strings=False) if quote else limit


def with_decorators(lines, start):
    depth, top, i = indent(lines[start]), start, start - 1
    while i >= 0 and lines[i].strip() and indent(lines[i]) >= depth:
        bare = lines[i].strip()
        if indent(lines[i]) == depth:
            if bare[0] == "@":
                top = i
            elif bare[0] != ")":
                break
        elif top == i + 1 or start == i + 1:
            break  # deeper lines only belong here inside a decorator's brackets
        i -= 1
    return top


def block(text, name):
    """The source of one definition, or None when it is not there."""
    lines = split_lines(text)
    found = span(lines, name)
    return "\n".join(lines[slice(*found)]).rstrip() if found else None


def fingerprint(root, pattern):
    """A short hash of what a `files:` entry holds now, or None when it matches nothing.

    The pattern itself is hashed too, so entries can be reordered by hand. Line
    endings are evened out, so a Windows checkout does not look like a change.
    """
    root = root.resolve()
    return digest(pattern, [(p.relative_to(root).as_posix(), p.read_bytes()) for p in covered(root, pattern)])


def digest(pattern, files):
    """The fingerprint of some (path, bytes) pairs, which may come from disk or from git."""
    if not files:
        return None
    total = hashlib.sha256(pattern.encode())
    name = pattern.partition("#")[2]
    if name:  # src/auth.py#Session.close watches that one definition, not the whole file
        blocks = [block(data.decode("utf-8", "replace"), name) for _, data in files]
        if not any(blocks):
            return None
        total.update("\0".join(filter(None, blocks)).encode())
        return total.hexdigest()[:10]
    for path, data in files:
        total.update(path.encode() + b"\0")
        total.update(hashlib.sha256(data.replace(b"\r\n", b"\n")).digest())
    return total.hexdigest()[:10]


def set_meta(path, values):
    """Change some frontmatter keys in place and leave every other line alone."""
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Problem(f"{path.name} is not saved as UTF-8. Save it as UTF-8 and try again") from None
    lines = split_lines(text)
    if not lines or lines[0].strip() != "---":
        lines = ["---", "---", ""] + lines
    end = next((i for i, line in enumerate(lines[1:], 1) if line.strip() == "---"), None)
    if end is None:
        raise Problem(f"{path.name}: the --- block at the top is never closed")
    kept, dropping = [], False
    for line in lines[1:end]:
        key = line.partition(":")[0].strip().lower()
        if line.strip().startswith("- "):
            if dropping:
                continue
        else:
            dropping = key in values
            if dropping:
                continue
        kept.append(line)
    kept += [f"{key}: {value}" for key, value in values.items() if value]
    write(path, "\n".join(["---", *kept, *lines[end:]]) + "\n")


def stamp(root, note):
    """Record that the note was true for its files as they are today."""
    prints = [fingerprint(root, pattern) for pattern in note.files]
    set_meta(note.path, {
        "checked": datetime.date.today().isoformat(),
        "seen": ", ".join(p for p in prints if p),
    })


def drift(root, note):
    """What happened to the note's files since it was last checked. Empty means it is current."""
    problems = []
    for pattern in note.files:
        now = fingerprint(root, pattern)
        if now is None:
            problems.append(f"{pattern} no longer exists")
        elif not note.seen:
            problems.append(f"{pattern} was never checked")
        elif now not in note.seen:
            problems.append(f"{pattern} changed" + (f" since {note.checked}" if note.checked else ""))
    return problems


def checked_version(root, note, pattern):
    """The text a note was last checked against, found in git by its fingerprint.

    Nothing about git is stored in the note. A commit id would be lost in a rebase or a
    squash merge, and `verify` usually runs before the change it approves is committed.
    """
    path, _, name = pattern.partition("#")
    commits = git(root, "log", "-200", "--format=%H", "--", f":(literal){path}")
    for commit in (commits or "").split():
        data = git(root, "show", f"{commit}:./{path}", raw=True)
        if data is not None and digest(pattern, [(path, data)]) in note.seen:
            text = data.decode("utf-8", "replace")
            return block(text, name) if name else text
    return None


# -------------------------------------------------------------------- searching


# Chinese, Japanese, Korean and Thai text has no spaces to split words on.
UNSPACED = "\u0e00-\u0e7f\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af"
WORD = re.compile(rf"[{UNSPACED}]+|[^\W{UNSPACED}]+")
PIECE = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[^\W\d_A-Z]+|\d+")


def stem(word):
    """Fold common English endings: retries, retried and retry become one term.

    Crude on purpose. It only has to do the same thing to notes and to queries.
    """
    if not word.isascii():
        return word
    if len(word) > 4 and word.endswith(("ies", "ied")):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        word = word[:-1]
    for ending in ("ing", "ed"):
        if word.endswith(ending) and len(word) - len(ending) >= 4:
            word = word[: -len(ending)]
            if word[-1] == word[-2] and word[-1] not in "lsz":
                word = word[:-1]
            break
    if len(word) > 4 and word.endswith("e"):
        word = word[:-1]
    return word


def terms(text):
    """Search terms in a text. parseHTTPHeader gives itself plus parse, http, header."""
    found = []
    for word in WORD.findall(text):
        if re.match(f"[{UNSPACED}]", word):
            found += [word[i:i + 2] for i in range(max(1, len(word) - 1))]
            continue
        pieces = PIECE.findall(word)
        if len(pieces) > 1:
            found.append(word.lower())
        found += [stem(piece.lower()) for piece in pieces]
    return found


STOPWORDS = set(
    "a an and are as at be by can do does for from has have how i in into is it its of on or "
    "our should that the their then there these this to us was we what when where which who "
    "why will with you".split()
)


def query_terms(query):
    words = [w for w in WORD.findall(query) if w.lower() not in STOPWORDS]
    return list(dict.fromkeys(terms(" ".join(words) or query)))


def load_same_words(root):
    """Groups of words that mean the same in this project, from notes/_words.md."""
    path = root / NOTES / SAME_WORDS
    if not path.is_file():
        return []
    groups = []
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        first, equals, rest = line.strip().lstrip("-*").partition("=")
        group = [phrase.strip() for phrase in [first, *rest.split(",")] if phrase.strip()]
        if equals and len(group) > 1:
            groups.append(group)
    return groups


def add_wordings(query, groups):
    """Repeat a query once for each phrase that means the same as one in it."""
    wordings = [w.strip() for w in re.split(r"\s/\s", query) if w.strip()]
    for wording in list(wordings):
        words = WORD.findall(wording)
        stems = [stem(word.lower()) for word in words]
        for group in groups:
            for phrase in group:
                wanted = [stem(word.lower()) for word in WORD.findall(phrase)]
                size = len(wanted)
                at = next((i for i in range(len(stems)) if size and stems[i:i + size] == wanted), None)
                if at is not None:
                    others = [other for other in group if other != phrase]
                    wordings += [" ".join([*words[:at], other, *words[at + size:]]) for other in others]
    return " / ".join(dict.fromkeys(wordings))


def in_code(lines):
    """For each line, whether it is part of a fenced code block."""
    fence = ""
    for line in lines:
        mark = re.match(r" {0,3}(`{3,}|~{3,})(.*)", line)
        if fence:
            yield True
            # Only a longer or equal fence of the same kind closes it, so ```` can wrap ```.
            if mark and mark[1].startswith(fence) and not mark[2].strip():
                fence = ""
        else:
            fence = mark[1] if mark else ""
            yield bool(fence)


@dataclass
class Section:
    heading: str
    line: int  # where it starts in the file, so an editor or an agent can jump there
    text: str


def sections(note):
    """Cut a note at its headings, so a search returns the useful part and not the file."""
    found, heading, start, held = [], "", note.first_line, []

    def close():
        text = "\n".join(held).strip("\n")
        if text.strip():
            found.append(Section(heading, start, text))

    for number, (line, fenced) in enumerate(zip(note.lines, in_code(note.lines)), note.first_line):
        title = None if fenced else re.match(r"#{1,6}\s+(.+)", line)
        if title:
            close()
            heading, start, held = title.group(1).rstrip("# "), number, []
        else:
            held.append(line)
    close()
    return found or [Section("", note.first_line, "")]


@dataclass
class Hit:
    note: Note
    section: Section
    score: float
    missing: list  # words of the query that appear nowhere in the note
    wording: str = ""  # which of the wordings found it


def rank(notes, query):
    """BM25 over sections; a note scores as much as its best section.

    "login / sign in" is two wordings of one question. Each is scored on its own and a
    note keeps its best, so an extra wording can only add results, never push one down.
    """
    wordings = [w.strip() for w in re.split(r"\s/\s", query) if w.strip()]
    parts = []
    for note in notes:
        # Words in the title and tags say what a note is about, so they count extra.
        about = Counter()
        for text, weight in ((note.title, 3), (" ".join(note.tags), 3), (" ".join(note.files), 1)):
            for term in terms(text):
                about[term] += weight
        for section in sections(note):
            counts = Counter(terms(section.text))
            for term in terms(section.heading):
                counts[term] += 2
            counts.update(about)
            parts.append((note, section, counts))
    if not parts:
        return []
    holders = Counter()  # in how many notes a term appears
    for term, _ in {(t, note.slug) for note, _, counts in parts for t in counts}:
        holders[term] += 1
    best = {}
    for wording in wordings:
        # With several wordings, one that finds nothing is no typo. "login" must not become "logic".
        for hit in rank_wording(parts, holders, len(notes), wording, fix_typos=len(wordings) == 1):
            if hit.note.slug not in best or hit.score > best[hit.note.slug].score:
                best[hit.note.slug] = hit
    return sorted(best.values(), key=lambda hit: (-hit.score, hit.note.slug))


def rank_wording(parts, holders, note_count, query, fix_typos):
    wanted = query_terms(query)
    if not wanted:
        return []
    # A term no note contains is probably a typo, so try the nearest one that exists.
    for i, term in enumerate(wanted):
        if fix_typos and term not in holders and len(term) > 3:
            wanted[i] = (difflib.get_close_matches(term, holders, 1, 0.8) or [term])[0]
    average = sum(sum(counts.values()) for _, _, counts in parts) / len(parts) or 1
    best = {}
    present = {}
    for note, section, counts in parts:
        length = 0.4 + 0.6 * sum(counts.values()) / average
        score = 0.0
        for term in wanted:
            if counts[term]:
                rarity = math.log(1 + (note_count - holders[term] + 0.5) / (holders[term] + 0.5))
                score += rarity * counts[term] * 2.2 / (counts[term] + 1.2 * length)
                present.setdefault(note.slug, set()).add(term)
        if score and (note.slug not in best or score > best[note.slug].score):
            best[note.slug] = Hit(note, section, score, [], query)
    # A note matching every word beats one that repeats a single word many times.
    typed = {term: word.lower() for word in WORD.findall(query) for term in terms(word)}
    for hit in best.values():
        missing = [t for t in wanted if t not in present[hit.note.slug]]
        hit.score *= 1 - len(missing) / len(wanted)
        hit.missing = list(dict.fromkeys(typed.get(t, t) for t in missing))
    return list(best.values())


def trim(text, tokens):
    """Cut a text at a line end to about this many tokens (4 characters each)."""
    if len(text) <= tokens * 4:
        return text, 0
    lines, used = split_lines(text), 0
    for i, line in enumerate(lines):
        used += len(line) + 1
        if used > tokens * 4:
            return "\n".join(lines[:i]), len(lines) - i
    return text, 0


# ------------------------------------------------- looking at the code directly


@dataclass
class Line:
    path: str
    number: int
    text: str
    defines: bool = False


MODIFIERS = (
    r"export|default|declare|public|private|protected|internal|static|final|abstract|sealed|open|data|"
    r"partial|inline|virtual|override|async|suspend|unsafe|extern|const|readonly|local|pub(?:\([^)]*\))?"
)
KEYWORDS = (
    r"def|class|function\*?|fn|func|interface|struct|enum|union|trait|type|impl|module|mod|"
    r"namespace|macro_rules!|const|let|var|val|static|record|object|protocol|extension|sub|"
    r"#\s*define|(?i:create\s+(?:or\s+replace\s+)?(?:table|view|function|procedure))"
)
NOT_A_TYPE = r"(?!\s*(?:return|else|new|throw|await|yield|case|in|not|and|or|if|while|assert|raise|lambda)\b)"


PROSE = re.compile(r"\.(md|mdx|rst|txt|adoc|po|pot|json|ya?ml|lock|csv|svg|html?)$", re.I)


def reading_order(line):
    """Definitions, then code, then tests (full of fakes with real names), then documents."""
    kind = 2 if PROSE.search(line.path) else 1 if re.search(r"(^|[/_.])(tests?|spec)([/_.]|$)", line.path, re.I) else 0
    return not line.defines, kind, line.path, line.number


def is_definition(name, text):
    """A guess from one line, for any common language. Good enough to sort by, not a parser."""
    name = re.escape(name)
    return bool(
        re.match(rf"\s*(?:(?:{MODIFIERS})\s+)*(?:{KEYWORDS})\s+(?:\([^)]*\)\s*)?(?:[\w.]+[.:]+)?{name}(?!\w)", text)
        # name = ... at the left margin, and `name = (` or `name: function` inside objects
        or re.match(rf"{name}\s*(?::[^=]+)?=(?!=)", text)
        or re.match(rf"\s*(?:async\s+)?{name}\s*[:=]\s*(?:async\s*)?(?:function\b|\([^)]*\)\s*=>)", text)
        # name(...) { as a method in a JavaScript class
        or re.match(rf"\s*(?:(?:static|async|get|set|{MODIFIERS})\s+)*[*#]?{name}\s*\((?:[^()]|\([^()]*\))*\)[^(){{}};=]*\{{\s*$", text)
        # public static int name(...) {
        or re.match(rf"{NOT_A_TYPE}\s*(?:[\w<>\[\],.*&:?]+\s+)+[*&]?(?:\w+::)*{name}\s*\((?:[^;]*[{{(,)])?\s*$", text)
    )


def find_in_code(root, name):
    """Lines that use a name as a whole word, definitions first. Never stale: it reads the files."""
    out = git(root, "grep", "--untracked", "-I", "-n", "-z", "-w", "-F", "-e", name, "--", ".", f":!{NOTES}")
    if out is not None:
        lines = []
        for row in out.split("\n"):
            parts = row.split("\0", 2)
            if len(parts) == 3:
                lines.append(Line(parts[0], int(parts[1]), parts[2].rstrip()))
    else:
        lines = scan(root, name)
    for line in lines:
        line.defines = not PROSE.search(line.path) and is_definition(name, line.text)
    lines.sort(key=reading_order)
    return lines


def scan(root, name):
    """The same search in plain Python, for projects without git."""
    whole = re.compile(rf"(?<!\w){re.escape(name)}(?!\w)")
    lines = []
    for path in walk(root):
        relative = path.relative_to(root).as_posix()
        try:
            if relative.startswith(NOTES + "/") or path.stat().st_size > 1_000_000:
                continue
            data = path.read_bytes()
        except OSError:  # a dangling link, or a file this person may not read
            continue
        if b"\0" in data[:8000] or name.encode() not in data:
            continue
        for number, text in enumerate(split_lines(data.decode("utf-8", "replace")), 1):
            if whole.search(text):
                lines.append(Line(relative, number, text.rstrip()))
    return lines


def find_definition(root, name):
    """Turn load, Session.close or src/db.py#load into (path, name), or explain what is unclear."""
    path, given, inner = name.partition("#")
    if given:
        if not (root / path).is_file() or not covered(root, path):
            raise Problem(f"no file called '{path}' (paths start at {root})")
        return path, inner
    *owner, last = re.split(r"\.|::", name.rstrip("()"))
    found = [line for line in find_in_code(root, last) if line.defines]
    if owner:
        homes = {line.path for line in find_in_code(root, owner[-1]) if line.defines}
        found = [line for line in found if line.path in homes]
    outside_tests = [line for line in found if reading_order(line)[1] == 0]
    found = outside_tests or found
    if not found:
        raise Problem(f"nothing in the code defines {name}")
    paths = list(dict.fromkeys(line.path for line in found))
    if len(paths) > 1 or (len(found) > 1 and not owner):
        places = "".join(f"\n  {show_line(line)}" for line in found[:10])
        raise Problem(f"{name} is defined {len(found)} times. Say which, as path#name or path#Class.name:{places}")
    return paths[0], ".".join([owner[-1], last]) if owner else last


def show_line(line):
    text = line.text.strip()
    return f"{line.path}:{line.number}  {text[:140]}{'...' if len(text) > 140 else ''}"


# --------------------------------------------------------------------- commands


def cmd_init(args):
    folder = Path.cwd() / NOTES
    template = folder / TEMPLATE
    if template.exists():
        print(f"already set up: {folder}")
        return 0
    folder.mkdir(exist_ok=True)
    write(template, DEFAULT_TEMPLATE)
    print(f"created {NOTES}/{TEMPLATE}. Edit it if you want different headings.")
    print('next: codenotes new "Title of your first note"')
    return 0


def slugify(title):
    slug = re.sub(r"[\W_]+", "-", title.lower()).strip("-")[:60].strip("-")
    # Windows cannot create files with these names, whatever the extension.
    return slug + "-note" if re.fullmatch(r"con|prn|aux|nul|com\d|lpt\d", slug) else slug


def quoted(value):
    """A value as YAML, in quotes only when other Markdown tools would misread it without."""
    if re.search(r": |:$| #|^[\W_]", value):
        return "'" + value.replace("'", "''") + "'"
    return value


def from_root(root, pattern):
    """A path the way notes store it: from the project root, with forward slashes.

    Accepts what a shell completes, such as .\\src\\a.py, a full path, or a path from a subfolder.
    """
    path, mark, name = pattern.partition("#")
    if fingerprint(root, pattern.replace("\\", "/")) is None or path.startswith("."):
        path = os.path.relpath(os.path.join(os.path.realpath(os.getcwd()), path.replace("\\", "/")), root.resolve())
    return path.replace("\\", "/").rstrip("/") + mark + name


def cmd_new(args):
    root = find_root()
    title = " ".join(args.title.split())
    slug = slugify(title)
    if not slug:
        raise Problem("the title needs at least one letter or digit")
    path = root / NOTES / f"{slug}.md"
    if path.exists():
        raise Problem(f"{NOTES}/{slug}.md already exists. Add to it instead of starting another")
    args.files = [from_root(root, pattern) for pattern in args.files]
    for pattern in args.files:
        if fingerprint(root, pattern) is None:
            raise Problem(f"nothing matches '{pattern}' (paths start at {root})")
    text = (root / NOTES / TEMPLATE).read_text(encoding="utf-8")
    values = {"title": quoted(title), "tags": ", ".join(args.tags), "files": ", ".join(args.files)}
    # One pass, so a title that contains {files} is left alone.
    text = re.sub(r"\{(title|tags|files)\}", lambda match: values[match[1]], text)
    text = re.sub(r"[ \t]+$", "", text, flags=re.M)
    if args.body:
        body = sys.stdin.read() if args.body == "-" else args.body
        end = text.find("\n---", 3)
        text = (text[: end + 4] if end > 0 else "") + "\n\n" + body.strip() + "\n"
    write(path, text)
    stamp(root, load_note(path, root / NOTES))
    print(f"{NOTES}/{slug}.md")
    return 0


def cmd_list(args):
    root = find_root()
    notes = load_notes(root)
    for note in notes:
        print(f"{note.slug}  {note.title}" + (f"  [{', '.join(note.tags)}]" if note.tags else ""))
    size = sum(note.path.stat().st_size for note in notes)
    print(f"{len(notes)} notes, {size / 1024:.1f} KB")
    return 0


def cmd_search(args):
    root = find_root()
    typed = " ".join(args.query)
    query = add_wordings(typed, load_same_words(root))
    hits = rank(load_notes(root), query)[: args.limit]
    # A stale note is still shown, but a current one that matches nearly as well goes first.
    hits.sort(key=lambda hit: hit.score * (0.7 if drift(root, hit.note) else 1), reverse=True)
    if args.json:
        print(json.dumps([
            {
                "note": hit.note.slug,
                "title": hit.note.title,
                "path": f"{NOTES}/{hit.note.slug}.md",
                "line": hit.section.line,
                "heading": hit.section.heading,
                "score": round(hit.score, 3),
                "missing": hit.missing,
                "stale": drift(root, hit.note),
                "text": hit.section.text,
            }
            for hit in hits
        ], ensure_ascii=False, indent=2))
        return 0 if hits else 1
    if not hits:
        print(f"no note mentions: {query}")
        search_code_instead(root, query)
        return 1
    left = args.budget
    for shown, hit in enumerate(hits):
        if shown and left < 40:
            print(f"({len(hits) - shown} more left out to stay in budget: {', '.join(h.note.slug for h in hits[shown:])})")
            break
        heading = f" > {hit.section.heading}" if hit.section.heading else ""
        print(f"## {hit.note.title}{heading}")
        print(f"{NOTES}/{hit.note.slug}.md:{hit.section.line}")
        for problem in drift(root, hit.note):
            print(f"STALE: {problem}. Check the code before trusting this.")
        if hit.wording != typed:
            print(f"(found as: {hit.wording})")
        if hit.missing:
            print(f"(does not mention: {', '.join(hit.missing)})")
        text, cut = trim(hit.section.text, max(left, 40))
        print(text)
        if cut:
            print(f"({cut} more lines in the file)")
        print()
        left -= len(text) // 4 + 25
    asked = {w.lower() for w in WORD.findall(hits[0].wording)} - STOPWORDS
    if len(hits[0].missing) * 2 >= max(1, len(asked)):  # the best note is a weak match
        search_code_instead(root, query)
    return 0


def search_code_instead(root, query):
    """When the notes have little to say, point at comments that explain, and definitions."""
    for hit in rank(code_comments(root), query)[:3]:
        if len(hit.missing) * 2 < len(query_terms(query)):
            print(f"in a comment: {hit.note.slug}  {hit.note.lines[0]}")
    words = [w for w in re.findall(r"\w+", query) if len(w) > 2 and w.lower() not in STOPWORDS]
    for word in list(dict.fromkeys(words))[:6]:
        for line in [found for found in find_in_code(root, word) if found.defines][:3]:
            print(f"in the code: {show_line(line)}")


def cmd_show(args):
    root = find_root()
    notes = load_notes(root)
    note = get_note(notes, args.note)
    print(note.path.read_text(encoding="utf-8-sig", errors="replace").rstrip())
    backlinks = [n.slug for n in notes if note.slug in links(n) and n is not note]
    if backlinks:
        print(f"\nlinked from: {', '.join(backlinks)}")
    for problem in drift(root, note):
        print(f"\nSTALE: {problem}. Check the code before trusting this.")
    return 0


def cmd_verify(args):
    root = find_root()
    notes = load_notes(root)
    for note in [get_note(notes, name) for name in args.note]:
        stamp(root, note)
        print(f"{note.slug}: marked as correct today")
    return 0


OLD_AFTER_DAYS = 90


def untied_and_old(note):
    """True for a note that names no files and that nobody has confirmed for a while."""
    if note.files:
        return False
    try:
        checked = datetime.date(*map(int, note.checked.split("-")))
    except (TypeError, ValueError):
        return True
    return (datetime.date.today() - checked).days > OLD_AFTER_DAYS


def cmd_check(args):
    root = find_root()
    notes = load_notes(root)
    slugs = {note.slug for note in notes}
    count = 0
    for note in notes:
        problems = drift(root, note)
        text = note.path.read_text(encoding="utf-8", errors="replace")
        if re.search(r"^<{7} ", text, re.M) and re.search(r"^>{7} ", text, re.M):
            problems.append("has git conflict markers left in it")
        if note.broken:
            problems.append("the --- block at the top is never closed")
        problems += [f"links to [[{slug}]], which does not exist" for slug in links(note) if slug not in slugs]
        for problem in problems:
            print(f"{note.slug}: {problem}")
        count += bool(problems)
    # Only a reminder: a check that starts to fail because time passed would break CI for no reason.
    old = [note.slug for note in notes if untied_and_old(note)]
    if old:
        print(f"no files named, and not confirmed in {OLD_AFTER_DAYS} days: {', '.join(old)}")
    print(f"{len(notes)} notes, {count} to look at")
    return 1 if count else 0


def where_now(root, pattern):
    """Places a missing file or definition may have moved to."""
    path, _, name = pattern.partition("#")
    if name:
        found = [line for line in find_in_code(root, name.split(".")[-1]) if line.defines]
        return [f"{line.path}#{name}" for line in found][:3]
    names = [p.relative_to(root).as_posix() for p in project_files(root) if p.name == path.rsplit("/", 1)[-1] and p.is_file()]
    return names[:3]


def cmd_changes(args):
    """What changed in the code since a note was checked, to judge whether it still holds."""
    root = find_root()
    note = get_note(load_notes(root), args.note)
    if not drift(root, note):
        print(f"{note.slug}: nothing it covers has changed")
        return 0
    left = args.budget
    for pattern in note.files:
        now = fingerprint(root, pattern)
        if now in note.seen:
            continue
        path, _, name = pattern.partition("#")
        old = checked_version(root, note, pattern) if (root / path).is_file() else None
        if old is None or now is None:
            print(f"## {pattern}: {'no longer exists' if now is None else 'changed'}")
            moved = where_now(root, pattern) if now is None else []
            if moved:
                print(f"It may have moved. If so, change `files:` to: {' or '.join(moved)}")
            # Midnight is spelled out because git reads a bare date as that day at the current time.
            since = [f"--since={note.checked}T00:00:00"] if note.checked else []
            where = f":(literal){path}" if (root / path).exists() else f":(glob){path}"
            print(git(root, "log", "-10", "--format=%h %as %s", *since, "--", where) or "(no commits to show)")
            continue
        new = (root / path).read_text(encoding="utf-8", errors="replace")
        new = block(new, name) if name else new
        lines = difflib.unified_diff(split_lines(old), split_lines(new), "checked", "now", lineterm="", n=2)
        text, cut = trim("\n".join(lines), max(left, 40))
        print(f"## {pattern}\n{text}" + (f"\n({cut} more lines)" if cut else "") + "\n")
        left -= len(text) // 4
    print(f"Still right? {own_command(root)} verify {note.slug}. If not, edit {NOTES}/{note.slug}.md first.")
    return 0


def cmd_for(args):
    """Which notes to read before, and re-check after, touching a file."""
    root = find_root()
    notes = load_notes(root)
    count = 0
    targets = [Path(os.path.abspath(name)).resolve() for name in args.file]
    for note in notes:
        files = {p.resolve() for pattern in note.files for p in covered(root, pattern)}
        if any(target in files for target in targets):
            stale = "  STALE" if drift(root, note) else ""
            print(f"{NOTES}/{note.slug}.md  {note.title}{stale}")
            count += 1
    if not count:
        print("no note covers that")
    return 0 if count else 1


def code_comments(root):
    """WHY:, HACK: and NOTE: comments in the code, in the shape of notes so `rank` can search them."""
    found = []
    texts = {}
    for mark in ("WHY", "HACK", "NOTE"):
        for line in find_in_code(root, mark):
            start = re.search(rf"(#|//|\*|--|;|<!--)\s*{mark}(?:\([^)]*\))?:", line.text)
            if not start or PROSE.search(line.path):
                continue
            if line.path not in texts:
                texts[line.path] = split_lines((root / line.path).read_text(encoding="utf-8", errors="replace"))
            said = [line.text[start.start():]]
            for after in texts[line.path][line.number:line.number + 15]:  # the rest of the same comment
                bare = after.strip()
                if not bare.startswith(start[1]) or bare.startswith("*/") or re.search(r"\b(WHY|HACK|NOTE)\b.*:", bare):
                    break
                said.append(bare)
            text = " ".join(part.strip("#/*-;<!> \t") for part in said)
            found.append(Note(f"{line.path}:{line.number}", root / line.path, "", [text], line.number))
    return found


TRAILER = re.compile(r"^(?:[A-Z][\w-]+-by: .*|\(cherry picked from .*|.*Generated with \[.*)\n?", re.M | re.I)


def cmd_why(args):
    """The commit messages behind one definition: reasons somebody already wrote down."""
    root = find_root()
    path, name = find_definition(root, args.name)
    for note in load_notes(root):
        if path in note.files or f"{path}#{name}" in note.files:
            print(f"{NOTES}/{note.slug}.md  {note.title}" + ("  STALE" if drift(root, note) else ""))
    # git counts lines in the last commit, so measure there and not in the edited file.
    committed = git(root, "show", f"HEAD:./{path}")
    found = span(split_lines(committed), name) if committed else None
    if not found:
        print(f"{path}#{name} has no commits yet")
        return 1
    log = git(root, "log", "-s", f"-{args.limit}", "--format=%h %as %s%n%b%x00", f"-L{found[0] + 1},{found[1]}:{path}")
    now = split_lines((root / path).read_text(encoding="utf-8", errors="replace"))
    here = span(now, name)
    while here and here[0] and re.match(r"\s*(#|//|/?\*|--|@)", now[here[0] - 1]):  # comments just above it
        here = here[0] - 1, here[1]
    for comment in code_comments(root):
        if here and comment.path == root / path and here[0] < comment.first_line <= here[1]:
            print(f"{comment.slug}  {comment.lines[0]}")
    print(f"commits that changed {path}#{name}:")
    left = args.budget
    for message in filter(None, (TRAILER.sub("", part).strip() for part in (log or "").split("\0"))):
        text, cut = trim(re.sub(r"\n{2,}", "\n", message).replace("\n", "\n    "), max(left, 40))
        print(f"  {text}" + (f"\n    ({cut} more lines)" if cut else ""))
        left -= len(text) // 4
        if left <= 0:
            print("  (older ones left out to stay in budget)")
            break
    return 0


def cmd_where(args):
    root = find_root()
    # Class.method and module::name are searched by their last part.
    *owner, name = re.split(r"\.|::|#", args.name.rstrip("()"))
    if not name:
        raise Problem("give one name, such as parse_config or Session.close")
    lines = find_in_code(root, name)
    if not lines:
        print(f"nothing in the code is called {name}")
        return 1
    if owner and owner[-1]:  # and the files that define Class come first
        homes = {line.path for line in find_in_code(root, owner[-1]) if line.defines}
        lines.sort(key=lambda line: line.path not in homes)
    defined = [line for line in lines if line.defines]
    used = [line for line in lines if not line.defines]
    for label, group in (("defined", defined), ("used", used)):
        if group:
            print(f"{label} ({len(group)}):")
            for line in group[: args.limit]:
                print(f"  {show_line(line)}")
            if len(group) > args.limit:
                print(f"  ({len(group) - args.limit} more)")
    return 0


NOT_WORTH_A_NOTE = re.compile(
    r"(^|/)(tests?|docs?|vendor|\.github)/|(^|/)test_|[._](test|spec)\.|"
    r"\.(md|rst|txt|po|mo|json|ya?ml|toml|svg|png|jpe?g|gif|csv|snap|map|cfg|ini|lock|sum)$|(^|/)\.[^/]+$",
    re.I,
)


def cmd_suggest(args):
    """Files that change most and have no note: the best place to start writing."""
    root = find_root()
    log = git(root, "log", f"--since={args.days}.days", "--name-only", "--relative", "--no-merges", "--format=", "-z")
    if log is None:
        raise Problem("suggest reads git history, and there is none here")
    has_note = {p.resolve() for note in load_notes(root) for pattern in note.files for p in covered(root, pattern)}
    commits = Counter(name.strip("\n") for name in log.split("\0") if name.strip("\n"))
    shown = 0
    for name, count in commits.most_common():
        path = root / name
        if shown == args.limit or count < 2:
            break
        if NOT_WORTH_A_NOTE.search(name) or name.startswith(NOTES + "/") or not path.is_file():
            continue
        if path.resolve() not in has_note:
            print(f"{count:4} commits  {name}")
            shown += 1
    if not shown:
        print(f"nothing without a note changed twice in {args.days} days")
    return 0


BLOCK_START, BLOCK_END = "<!-- codenotes:start -->", "<!-- codenotes:end -->"
AGENT_BLOCK = """\
{start}
## Project notes

`notes/` holds what the code cannot tell you: reasons, traps, decisions.

- Before work in an area you do not know: `{command} search "login / sign in / auth"`.
  It matches words, not meaning, so give two or three wordings split by " / ".
- To find a function or its uses: `{command} where NAME`. It reads the live code.
- A result marked STALE may be wrong. See what changed first: `{command} changes NOTE`.
- After changing code: `{command} for FILE`. Fix those notes, then `{command} verify NOTE`.
- When you learn something that took real effort to find out, save it:
  `{command} new "Title" --tags a,b --files src/x.py#function --body "..."`.
  Never save what a quick look at the code would show.
- Before undoing something odd: `{command} why NAME` shows the commit messages behind it.
{end}
"""


def own_command(root):
    """How to call this script: by path when it was copied into the project, else by name."""
    here = Path(__file__).resolve()
    if root.resolve() in here.parents and "site-packages" not in here.parts:
        python = "python" if os.name == "nt" else "python3"
        return f"{python} {here.relative_to(root.resolve()).as_posix()}"
    return "codenotes"


def cmd_agent(args):
    """Tell coding agents about the notes. Running it again updates the same block."""
    root = find_root()
    names = [args.file] if args.file else [n for n in ("AGENTS.md", "CLAUDE.md") if (root / n).is_file()]
    block = AGENT_BLOCK.format(start=BLOCK_START, end=BLOCK_END, command=own_command(root))
    for name in names or ["AGENTS.md"]:
        path = root / name
        old = path.read_text(encoding="utf-8") if path.is_file() else ""
        start, end = old.find(BLOCK_START), old.find(BLOCK_END)
        if 0 <= start < end:
            new = old[:start] + block.rstrip("\n") + old[end + len(BLOCK_END):]
        else:
            new = old.rstrip("\n") + ("\n\n" if old.strip() else "") + block
        write(path, new)
        print(f"{name}: about {len(block) // 4} tokens of instructions")
    return 0


# ----------------------------------------------------------------- command line


def comma_list(text):
    return [item.strip() for item in text.split(",") if item.strip()]


def positive(text):
    number = int(text)
    if number < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return number


def build_parser():
    parser = argparse.ArgumentParser(
        prog="codenotes", description="Plain Markdown notes about a codebase, and a small search."
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")

    p = commands.add_parser("init", help="start a notes/ folder here")
    p.set_defaults(run=cmd_init)

    p = commands.add_parser("new", help="write a note")
    p.add_argument("title")
    p.add_argument("--tags", type=comma_list, default=[], help="words people would search for: a,b")
    p.add_argument("--files", type=comma_list, default=[], help="what it is about: a.py,src/api,lib/b.py#function")
    p.add_argument("--body", help="the note's text, or - to read it from standard input")
    p.set_defaults(run=cmd_new)

    p = commands.add_parser("search", help="search the notes")
    p.add_argument("query", nargs="+", help="words, or several wordings: login / sign in / auth")
    p.add_argument("-n", "--limit", type=positive, default=3, help="how many notes (default 3)")
    p.add_argument("--budget", type=positive, default=800, help="roughly how many tokens to print (default 800)")
    p.add_argument("--json", action="store_true", help="full sections as JSON")
    p.set_defaults(run=cmd_search)

    p = commands.add_parser("where", help="find a name in the code itself")
    p.add_argument("name")
    p.add_argument("-n", "--limit", type=positive, default=15, help="lines per group (default 15)")
    p.set_defaults(run=cmd_where)

    p = commands.add_parser("why", help="commit messages behind a function or class")
    p.add_argument("name", help="load, Session.close or src/db.py#load")
    p.add_argument("-n", "--limit", type=positive, default=10, help="how many commits (default 10)")
    p.add_argument("--budget", type=positive, default=800, help="roughly how many tokens to print (default 800)")
    p.set_defaults(run=cmd_why)

    p = commands.add_parser("for", help="notes that cover a file")
    p.add_argument("file", nargs="+")
    p.set_defaults(run=cmd_for)

    p = commands.add_parser("show", help="print one note")
    p.add_argument("note")
    p.set_defaults(run=cmd_show)

    p = commands.add_parser("list", help="list every note")
    p.set_defaults(run=cmd_list)

    p = commands.add_parser("check", help="find notes whose code changed; exits 1 if there are any")
    p.set_defaults(run=cmd_check)

    p = commands.add_parser("changes", help="what changed in the code since a note was checked")
    p.add_argument("note")
    p.add_argument("--budget", type=positive, default=800, help="roughly how many tokens to print (default 800)")
    p.set_defaults(run=cmd_changes)

    p = commands.add_parser("verify", help="say a note is still correct")
    p.add_argument("note", nargs="+")
    p.set_defaults(run=cmd_verify)

    p = commands.add_parser("suggest", help="busy files that have no note yet")
    p.add_argument("--days", type=positive, default=90, help="how far back to look (default 90)")
    p.add_argument("-n", "--limit", type=positive, default=10)
    p.set_defaults(run=cmd_suggest)

    p = commands.add_parser("agent", help="add short instructions to AGENTS.md or CLAUDE.md")
    p.add_argument("file", nargs="?", help="another file name")
    p.set_defaults(run=cmd_agent)
    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):  # Windows consoles default to a legacy code page
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0
    try:
        return args.run(args)
    except Problem as problem:
        print(f"codenotes: {problem}", file=sys.stderr)
        return 2
    except BrokenPipeError:  # `codenotes search x | head -1`
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
    except OSError as error:
        print(f"codenotes: {error.strerror}: {error.filename}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
