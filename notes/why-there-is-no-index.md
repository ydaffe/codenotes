---
title: Why there is no index
tags: design, performance, storage
files: codenotes.py#rank, codenotes.py#load_notes
checked: 2026-12-26
seen: 1fe7515761, 7b1e6543ea
---

Every search reads and ranks all notes again. An index would be faster, but it is one more
thing to store, rebuild and get out of step with the notes. At 1,000 notes a search takes under
a second, and most projects will never have that many.

If it does get slow, run `python bench/bench.py 5000` first. The time goes into splitting text
into terms, not into reading files.
