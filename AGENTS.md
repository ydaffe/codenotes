<!-- codenotes:start -->
## Project notes

`notes/` holds what the code cannot tell you: reasons, traps, decisions.

- Before work in an area you do not know: `python3 codenotes.py search "login / sign in / auth"`.
  It matches words, not meaning, so give two or three wordings split by " / ".
- To find a function or its uses: `python3 codenotes.py where NAME`. It reads the live code.
- A result marked STALE may be wrong. See what changed first: `python3 codenotes.py changes NOTE`.
- After changing code: `python3 codenotes.py for FILE`. Fix those notes, then `python3 codenotes.py verify NOTE`.
- When you learn something that took real effort to find out, save it:
  `python3 codenotes.py new "Title" --tags a,b --files src/x.py#function --body "..."`.
  Never save what a quick look at the code would show.
- Before undoing something odd: `python3 codenotes.py why NAME` shows the commit messages behind it.
<!-- codenotes:end -->
