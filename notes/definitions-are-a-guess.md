---
title: Definitions are a guess
tags: design, where, parser, regex
files: codenotes.py#is_definition
checked: 2026-12-27
seen: c03caa4d5d
---

`where` decides what is a definition by looking at one line. A real parser needs a package for
each language, which is most of what makes similar tools large.

Patterns must match from the start of the line. When they could match anywhere, comments such as
"the class model" were counted as definitions. Add a line to `test_what_counts_as_a_definition`
before changing a pattern. See also [[how-stale-notes-are-found]]: `path#function` relies on this too.
