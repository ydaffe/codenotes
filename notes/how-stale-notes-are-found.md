---
title: How stale notes are found
tags: design, stale, fingerprint, hash
files: codenotes.py#digest, codenotes.py#drift, codenotes.py#checked_version
checked: 2026-12-26
seen: d190647e91, e3a858edb0, 0b044c1a3a
---

`seen` holds one short hash for each entry in `files`. The entry's own text is part of its hash,
so entries can be reordered by hand without raising a warning.

File dates are not used, because git sets them to the time of the checkout. Every note would
look stale after a fresh clone.

Changing what goes into the hash makes every existing note stale, in every project. Avoid it.

`changes` finds the old version by walking git history until a fingerprint matches, so a note never
stores a commit id. Those stop existing after a rebase or a squash merge.
