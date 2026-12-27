---
title: How stale notes are found
tags: design, stale, fingerprint, hash
files: codenotes.py#fingerprint, codenotes.py#drift
checked: 2026-12-26
seen: f37586936a, e3a858edb0
---

`seen` holds one short hash for each entry in `files`. The entry's own text is part of its hash,
so entries can be reordered by hand without raising a warning.

File dates are not used, because git sets them to the time of the checkout. Every note would
look stale after a fresh clone.

Changing what goes into the hash makes every existing note stale, in every project. Avoid it.
