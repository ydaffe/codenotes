---
title: Search ranking was tuned once and left alone
tags: search, bm25, ranking, tuning, quality
files: codenotes.py#rank_wording
checked: 2026-12-27
seen: 4bec5d481d
---

In December 2026, 96 settings were tried on Django's documentation: headings were hidden, then
searched for. The changes were to term weight, length weight, how missing words count, and a bonus
for neighbouring words.

The best one put the right section first for 54% of headings instead of 51%. On FastAPI's
documentation, which it was not tuned on, it did worse: 39% instead of 44%. So the settings were not changed.

Try any new idea on two unrelated sets of text before keeping it.
