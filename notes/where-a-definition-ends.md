---
title: Where a definition ends
tags: span, block, braces, indentation, parser
files: codenotes.py#end_of, codenotes.py#with_decorators
checked: 2026-12-27
seen: 1f3bb7e473, ad6baa0e8d
---

Stopping too early is the dangerous mistake. A note then misses changes to the rest of the function
and nothing warns you. Text at the left margin causes it: long strings, `#ifdef`, template strings.

Changing where a definition ends changes fingerprints, so notes on affected functions go stale once.
See [[how-stale-notes-are-found]]. Compare against a real parser before and after any change.
