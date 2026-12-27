"""Tests for codenotes. Run with: python -m unittest discover tests"""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import codenotes  # noqa: E402


class Case(unittest.TestCase):
    """Each test runs inside its own empty project folder."""

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name).resolve()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)

    def run_cli(self, *args):
        """Run a command and return (exit code, printed text)."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = codenotes.main(list(args))
        return code, out.getvalue()

    def file(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
        return path

    def note(self, slug, body, **meta):
        block = "".join(f"{key}: {value}\n" for key, value in meta.items())
        return self.file(f"notes/{slug}.md", f"---\n{block}---\n{body}\n")

    def git(self, *args):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
        subprocess.run(["git", *identity, *args], cwd=self.root, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


class CommandLine(Case):
    def test_no_command_prints_help(self):
        code, out = self.run_cli()
        self.assertEqual(code, 0)
        self.assertIn("usage: codenotes", out)

    def test_root_is_found_from_a_subfolder(self):
        self.file("notes/_template.md", "")
        self.file("src/deep/x.py", "")
        self.assertEqual(codenotes.find_root(self.root / "src/deep"), self.root)

    def test_missing_root_is_explained(self):
        with self.assertRaisesRegex(codenotes.Problem, "codenotes init"):
            codenotes.find_root(self.root)

    def test_init_twice_keeps_an_edited_template(self):
        self.assertEqual(self.run_cli("init")[0], 0)
        template = self.root / "notes/_template.md"
        template.write_text("mine")
        self.assertEqual(self.run_cli("init")[0], 0)
        self.assertEqual(template.read_text(), "mine")


class Parsing(Case):
    def test_frontmatter(self):
        meta, lines, first = codenotes.parse('---\ntitle: "A: b"\ntags: x, y\nfiles:\n- a.py\n- b.py\n---\nbody\n')
        self.assertEqual(meta, {"title": "A: b", "tags": "x, y", "files": ["a.py", "b.py"]})
        self.assertEqual((lines, first), (["body"], 8))

    def test_plain_file_and_unclosed_block(self):
        self.assertEqual(codenotes.parse("# Hi\n"), ({}, ["# Hi"], 1))
        self.assertIsNone(codenotes.parse("---\ntitle: x\nbody\n")[0])

    def test_lists(self):
        self.assertEqual(codenotes.as_list("[a, 'b']"), ["a", "b"])
        self.assertEqual(codenotes.as_list("src/[id].tsx, b"), ["src/[id].tsx", "b"])

    def test_load_notes(self):
        self.note("_template", "")
        self.note("sub/b", "# From heading\ntext")
        self.note("a", "text", title="A", tags="x, y")
        first, second = codenotes.load_notes(self.root)
        self.assertEqual((first.slug, first.title, first.tags), ("a", "A", ["x", "y"]))
        self.assertEqual((second.slug, second.title), ("sub/b", "From heading"))


class Notes(Case):
    def setUp(self):
        super().setUp()
        self.run_cli("init")

    def test_list(self):
        self.note("a", "text", title="A", tags="x, y")
        out = self.run_cli("list")[1]
        self.assertIn("a  A  [x, y]", out)
        self.assertIn("1 notes", out)

    def test_new_uses_the_template(self):
        code, out = self.run_cli("new", "Why logins retry!")
        self.assertEqual((code, out.strip()), (0, "notes/why-logins-retry.md"))
        text = (self.root / "notes/why-logins-retry.md").read_text()
        self.assertIn("title: Why logins retry!\n", text)
        self.assertIn("## What will bite you", text)

    def test_new_never_overwrites(self):
        self.run_cli("new", "Same")
        self.assertEqual(self.run_cli("new", "Same")[0], 2)

    def test_new_needs_a_usable_title(self):
        self.assertEqual(self.run_cli("new", "!!!")[0], 2)
        self.assertEqual(self.run_cli("new", "../../etc")[1].strip(), "notes/etc.md")

    def test_new_with_tags_and_body(self):
        self.file("a.py", "")
        with mock.patch("sys.stdin", io.StringIO("piped text\n")):
            self.run_cli("new", "T", "--tags", "x, y", "--files", "a.py", "--body", "-")
        text = (self.root / "notes/t.md").read_text()
        self.assertIn("tags: x, y\nfiles: a.py\n", text)
        self.assertTrue(text.endswith("---\n\npiped text\n"))

    def test_titles_survive_as_typed(self):
        for title in ('Why {files} is odd', '"Quoted" and "again"', "Why: it's 'so' # odd", "[x] done", "it's plain"):
            out = self.run_cli("new", title)[1]
            self.assertEqual(codenotes.load_note(self.root / out.strip(), self.root / "notes").title, title)
        self.assertEqual(self.run_cli("new", "two\nseen: lines")[1].strip(), "notes/two-seen-lines.md")

    def test_names_windows_reserves(self):
        self.assertEqual(self.run_cli("new", "CON")[1].strip(), "notes/con-note.md")
        self.assertEqual(self.run_cli("new", "Console")[1].strip(), "notes/console.md")

    def test_show_accepts_what_other_commands_print(self):
        self.note("sub/a", "hello", title="A")
        for name in ("sub/a", "a", "notes/sub/a.md", "a.md"):
            self.assertIn("hello", self.run_cli("show", name)[1])
        self.assertEqual(self.run_cli("show", "zzz")[0], 2)

    def test_backlinks(self):
        self.note("a", "see [[b]] and [[b|again]], not `[[c]]`\n```\n[[d]]\n```")
        self.note("b", "x")
        self.assertEqual(codenotes.links(codenotes.load_notes(self.root)[0]), ["b"])
        self.assertIn("linked from: a", self.run_cli("show", "b")[1])


class Terms(unittest.TestCase):
    def test_identifiers_are_split(self):
        self.assertEqual(
            set(codenotes.terms("parseHTTPHeader max_size v2")),
            {"parsehttpheader", "pars", "http", "header", "max_size", "max", "size", "v2", "v", "2"},
        )

    def test_endings_fold_together(self):
        for group in ("retry retries retried retrying", "cache caches cached caching", "map maps mapped mapping",
                      "test tests tested testing", "process processes processing", "call calls called calling"):
            self.assertEqual(len({codenotes.stem(word) for word in group.split()}), 1, group)
        self.assertEqual([codenotes.stem(w) for w in ("class", "status", "is")], ["class", "status", "is"])

    def test_question_words_are_ignored(self):
        self.assertEqual(codenotes.query_terms("how does the login work"), ["login", "work"])
        self.assertEqual(codenotes.query_terms("is it"), ["is", "it"])

    def test_text_without_spaces(self):
        self.assertEqual(codenotes.terms("重试逻辑"), ["重试", "试逻", "逻辑"])
        self.assertEqual(codenotes.terms("login重试"), ["login", "重试"])
        self.assertEqual(codenotes.terms("Überprüfung"), ["überprüfung"])


class Searching(Case):
    def setUp(self):
        super().setUp()
        self.run_cli("init")

    def slugs(self, query):
        return [hit.note.slug for hit in codenotes.rank(codenotes.load_notes(self.root), query)]

    def test_sections(self):
        self.note("a", "intro\n## One\ntext\n```\n# not a heading\n```\n## Empty\n### Two\nmore")
        parts = codenotes.sections(codenotes.load_notes(self.root)[0])
        self.assertEqual([p.heading for p in parts], ["", "One", "Two"])
        lines = (self.root / "notes/a.md").read_text().splitlines()
        self.assertEqual(lines[parts[1].line - 1], "## One")

    def test_fences_inside_fences(self):
        self.note("a", "````\n```\n# no [[x]]\n````\n# yes [[y]]\ntext\n~~~\n```\n# no\n~~~\n# also\nmore")
        note = codenotes.load_notes(self.root)[0]
        self.assertEqual([p.heading for p in codenotes.sections(note)], ["", "yes [[y]]", "also"])
        self.assertEqual(codenotes.links(note), ["y"])

    def test_rare_words_count_more(self):
        for i in range(5):
            self.note(f"n{i}", "database database notes")
        self.note("rare", "database webhook")
        self.assertEqual(self.slugs("database webhook")[0], "rare")
        self.assertEqual(self.slugs("nothinglikethis"), [])

    def test_search_prints_the_matching_section(self):
        self.note("a", "## One\napples\n## Two\nwebhook retries", title="A")
        code, out = self.run_cli("search", "webhook", "retry")
        self.assertEqual(code, 0)
        self.assertIn("## A > Two\nnotes/a.md:6\n", out)
        self.assertNotIn("apples", out)
        self.assertEqual(self.run_cli("search", "zebra")[0], 1)

    def test_title_and_tags_count_extra(self):
        self.note("body", "auth is mentioned here once", title="Other")
        self.note("title", "something else entirely here", title="Auth")
        self.note("tag", "something else entirely here", title="Else", tags="auth")
        self.assertEqual(self.slugs("auth")[-1], "body")

    def test_matching_every_word_wins(self):
        self.note("one", "webhook webhook webhook webhook")
        self.note("both", "webhook and also the signature, with plenty of other words around them")
        self.assertEqual(self.slugs("webhook signature"), ["both", "one"])
        self.assertIn("does not mention: signature)", self.run_cli("search", "webhook signature")[1])

    def test_typos(self):
        self.note("a", "authentication tokens")
        self.assertEqual(self.slugs("authentcation"), ["a"])

    def test_several_wordings(self):
        self.note("auth", "The login page keeps a session.")
        self.note("other", "A sign on the wall, and logic.")
        self.assertEqual(self.slugs("credentials / login"), ["auth"])
        self.assertEqual(self.slugs("password login session"), self.slugs("password login session / nothing"))
        out = self.run_cli("search", "credentials / login")[1]
        self.assertIn("(found as: login)", out)
        self.assertNotIn("does not mention", out)
        self.assertEqual(self.slugs(" / "), [])

    def test_a_wording_that_finds_nothing_is_not_a_typo(self):
        self.note("a", "business logic")
        self.assertEqual(self.slugs("login / sso"), [])

    def test_project_words(self):
        self.note("auth", "The login page keeps a session.")
        self.note("_words", "# Same words\n\n- login = sign in, SSO\nnot a group\n= \n")
        self.assertEqual(codenotes.load_same_words(self.root), [["login", "sign in", "SSO"]])
        out = self.run_cli("search", "sign", "in", "session")[1]
        self.assertIn("notes/auth.md", out)
        self.assertIn("(found as: login session)", out)
        self.assertNotIn("_words", self.run_cli("list")[1])

    def test_add_wordings(self):
        groups = [["login", "sign in"], ["db", "database"]]
        self.assertEqual(codenotes.add_wordings("Logins fail", groups), "Logins fail / sign in fail")
        self.assertEqual(codenotes.add_wordings("sign the in tray", groups), "sign the in tray")
        self.assertEqual(codenotes.add_wordings("db / x", groups), "db / x / database")

    def test_a_path_is_one_wording(self):
        self.note("a", "see src/auth.py")
        self.assertEqual([hit.wording for hit in codenotes.rank(codenotes.load_notes(self.root), "src/auth.py")], ["src/auth.py"])

    def test_budget(self):
        for i in range(3):
            self.note(f"n{i}", "\n".join(["apple pie recipe"] * 200))
        out = self.run_cli("search", "apple", "--budget", "100")[1]
        self.assertLess(len(out), 800)
        self.assertIn("more lines in the file", out)
        self.assertIn("2 more left out", out)

    def test_json(self):
        self.note("a", "## H\nапельсин", title="A")
        (hit,) = json.loads(self.run_cli("search", "апельсин", "--json")[1])
        self.assertEqual((hit["note"], hit["line"], hit["text"]), ("a", 4, "апельсин"))
        self.assertEqual(json.loads(self.run_cli("search", "zebra", "--json")[1]), [])


class StayingCurrent(Case):
    def setUp(self):
        super().setUp()
        self.run_cli("init")
        self.file("src/a.py", "one")
        self.file("src/deep/b.py", "two")

    def test_covered(self):
        def names(pattern):
            return [p.relative_to(self.root).as_posix() for p in codenotes.covered(self.root, pattern)]

        self.file("src/[id].tsx", "")
        self.file("src/i.tsx", "")
        self.assertEqual(names("src/a.py"), ["src/a.py"])
        self.assertEqual(names("src/**/*.py"), ["src/a.py", "src/deep/b.py"])
        self.assertEqual(names("src/deep/"), ["src/deep/b.py"])
        self.assertEqual(names("src/[id].tsx"), ["src/[id].tsx"])

    def test_covered_stays_in_the_project(self):
        for pattern in ("/etc/passwd", "../x", "src/../../x", "C:/x", ""):
            self.assertEqual(codenotes.covered(self.root, pattern), [], pattern)

    def test_fingerprint(self):
        before = codenotes.fingerprint(self.root, "src")
        self.file("src/a.py", "one\r\n")
        windows = codenotes.fingerprint(self.root, "src")
        self.file("src/a.py", "one\n")
        self.assertNotEqual(before, windows)
        self.assertEqual(windows, codenotes.fingerprint(self.root, "src"))
        self.assertIsNone(codenotes.fingerprint(self.root, "gone.py"))

    def test_new_refuses_a_path_that_does_not_exist(self):
        self.assertEqual(self.run_cli("new", "T", "--files", "src/typo.py")[0], 2)
        self.assertFalse((self.root / "notes/t.md").exists())

    def test_verify_only_touches_its_own_keys(self):
        path = self.note("a", "body  \n\ntext", title="A", files="src/a.py", owner="me")
        self.assertEqual(self.run_cli("verify", "a")[0], 0)
        text = path.read_text()
        self.assertRegex(text, r"^---\ntitle: A\nfiles: src/a.py\nowner: me\nchecked: \S+\nseen: \w{10}\n---\nbody  \n\ntext\n$")
        self.run_cli("verify", "a")
        self.assertEqual(len(re.findall("seen:", path.read_text())), 1)

    def test_check_notices_changes(self):
        self.run_cli("new", "Both", "--files", "src/a.py,src/deep")
        self.assertEqual(self.run_cli("check")[0], 0)
        self.file("src/deep/b.py", "changed")
        code, out = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("both: src/deep changed since", out)
        self.assertNotIn("src/a.py", out)
        self.run_cli("verify", "both")
        self.assertEqual(self.run_cli("check")[0], 0)
        (self.root / "src/a.py").unlink()
        self.assertIn("src/a.py no longer exists", self.run_cli("check")[1])

    def test_check_notices_broken_notes(self):
        self.note("a", "see [[gone]]")
        self.file("notes/b.md", "---\ntitle: never closed\n")
        out = self.run_cli("check")[1]
        self.assertIn("a: links to [[gone]]", out)
        self.assertIn("b: the --- block", out)

    def test_search_warns_about_stale_notes(self):
        self.run_cli("new", "Apples", "--files", "src/a.py")
        self.assertNotIn("STALE", self.run_cli("search", "apples")[1])
        self.file("src/a.py", "changed")
        for command in (("search", "apples"), ("show", "apples")):
            self.assertIn("STALE: src/a.py changed", self.run_cli(*command)[1])
        self.assertEqual(len(json.loads(self.run_cli("search", "apples", "--json")[1])[0]["stale"]), 1)

    def test_stale_notes_go_after_equal_ones(self):
        self.run_cli("new", "Apples one", "--files", "src/a.py", "--body", "fruit")
        self.file("src/b.py", "")
        self.run_cli("new", "Apples two", "--files", "src/b.py", "--body", "fruit")

        def order():
            return [hit["note"] for hit in json.loads(self.run_cli("search", "apples", "--json")[1])]

        self.assertEqual(order(), ["apples-one", "apples-two"])
        self.file("src/a.py", "changed")
        self.assertEqual(order(), ["apples-two", "apples-one"])

    def test_check_reminds_about_old_notes_without_files(self):
        self.run_cli("new", "Fresh")
        self.assertNotIn("not confirmed", self.run_cli("check")[1])
        self.note("old", "text", checked="2020-01-01")
        self.note("undated", "text")
        self.note("tied", "text", files="src/a.py", checked="2020-01-01", seen=codenotes.fingerprint(self.root, "src/a.py"))
        code, out = self.run_cli("check")
        self.assertEqual(code, 0)
        self.assertIn("not confirmed in 90 days: old, undated\n", out)

    def test_new_accepts_paths_as_shells_write_them(self):
        os.chdir(self.root / "src")
        given = ["src\\a.py", "./a.py", ".\\deep\\", "a.py", "src/a.py", str(self.root / "src/a.py"), "deep/*.py"]
        for number, path in enumerate(given):
            self.assertEqual(self.run_cli("new", f"Note {number}", "--files", path)[0], 0, path)
        files = [note.files[0] for note in codenotes.load_notes(self.root)]
        self.assertEqual(files, ["src/a.py", "src/a.py", "src/deep", "src/a.py", "src/a.py", "src/a.py", "src/deep/*.py"])
        self.assertEqual(self.run_cli("new", "Outside", "--files", "../../x")[0], 2)

    def test_verify_never_changes_the_text(self):
        path = self.note("a", "one\x0ctwo\u2028three\x85four", title="A")
        self.run_cli("verify", "a")
        self.assertTrue(path.read_bytes().decode().endswith("---\none\x0ctwo\u2028three\x85four\n"))

    def test_verify_refuses_other_encodings(self):
        (self.root / "notes/a.md").write_bytes(b"---\ntitle: caf\xe9\n---\n")
        self.assertIn("not saved as UTF-8", self.run_cli("verify", "a")[1])

    def test_folders_leave_out_what_is_not_source(self):
        self.file(".gitignore", "*.log\n")
        for use_git in (False, True):
            if use_git:
                self.git("init", "-q")
                self.file("src/debug.log", "1")
            self.file("src/node_modules/x.js", "1")
            for pattern in (".", "src", "src/**", "src/**/*"):
                names = [p.relative_to(self.root).as_posix() for p in codenotes.covered(self.root, pattern)]
                self.assertEqual([n for n in names if n != ".gitignore"], ["src/a.py", "src/deep/b.py"], (pattern, use_git))

    def test_a_note_on_the_whole_project_does_not_watch_itself(self):
        self.run_cli("new", "All", "--files", ".")
        self.assertEqual(self.run_cli("check")[0], 0)

    def test_check_notices_unfinished_merges(self):
        self.note("a", "text", title="A\n<<<<<<< HEAD\nseen: abc\n=======\nseen: def\n>>>>>>> other")
        self.assertIn("a: has git conflict markers", self.run_cli("check")[1])

    def test_changes_says_where_things_moved(self):
        self.file("src/a.py", "def go():\n    pass\n")
        self.run_cli("new", "Go", "--files", "src/a.py#go")
        self.run_cli("new", "File", "--files", "src/deep/b.py")
        (self.root / "src/a.py").rename(self.root / "core.py")
        (self.root / "src/deep/b.py").rename(self.root / "b.py")
        self.assertIn("change `files:` to: core.py#go\n", self.run_cli("changes", "go")[1])
        self.assertIn("change `files:` to: b.py\n", self.run_cli("changes", "file")[1])

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def test_changes_shows_the_difference(self):
        self.git("init", "-q")
        self.file("lib.py", "def go():\n    return 1\n\ndef other():\n    return 1\n")
        self.run_cli("new", "Go", "--files", "lib.py#go")
        self.assertIn("nothing it covers has changed", self.run_cli("changes", "go")[1])
        self.commit("first")
        self.file("lib.py", "def go():\n    return 2\n\ndef other():\n    return 2\n")
        self.commit("second")
        self.git("commit", "--amend", "-qm", "rewritten")
        out = self.run_cli("changes", "go")[1]
        self.assertIn("-    return 1\n+    return 2\n", out)
        self.assertNotIn("other", out)
        self.assertIn("verify go", out)

    def test_changes_without_an_old_version(self):
        self.run_cli("new", "A", "--files", "src/a.py")
        self.file("src/a.py", "changed")
        self.assertIn("no commits to show", self.run_cli("changes", "a")[1])

    def test_changes_lists_commits_for_folders_and_missing_files(self):
        self.git("init", "-q")
        self.run_cli("new", "Both", "--files", "src/deep,src/a.py")
        self.commit("first")
        self.file("src/deep/b.py", "changed")
        (self.root / "src/a.py").unlink()
        self.commit("changed two things")
        out = self.run_cli("changes", "both")[1]
        self.assertIn("## src/a.py: no longer exists", out)
        self.assertEqual(out.count("changed two things"), 2)

    def test_for(self):
        self.run_cli("new", "Deep things", "--files", "src/deep")
        os.chdir(self.root / "src")
        self.assertIn("notes/deep-things.md", self.run_cli("for", "deep/b.py")[1])
        self.assertEqual(self.run_cli("for", "a.py")[0], 1)


class Code(Case):
    def setUp(self):
        super().setUp()
        self.run_cli("init")
        self.file("app/main.py", "from lib import load\nx = load()\nreload()\n")
        self.file("lib.py", "def load():\n    pass\n")
        self.file("node_modules/x.js", "load()\n")
        self.file("notes/n.md", "load is great\n")

    def paths(self, name):
        return sorted(f"{line.path}:{line.number}" for line in codenotes.find_in_code(self.root, name))

    def test_where(self):
        self.assertEqual(self.paths("load"), ["app/main.py:1", "app/main.py:2", "lib.py:1"])
        self.assertIn("lib.py:1  def load():", self.run_cli("where", "lib.load()")[1])
        self.assertEqual(self.run_cli("where", "missing_name")[0], 1)

    def test_git_and_plain_search_agree(self):
        plain = self.paths("load")
        self.git("init", "-q")
        self.file(".gitignore", "node_modules/\n")
        self.file("lib.py", "def load():\n    pass\n")
        with mock.patch.object(codenotes, "scan", side_effect=AssertionError("git was not used")):
            self.assertEqual(self.paths("load"), plain)
            self.assertEqual(self.paths("-e"), [])

    def test_definitions_come_first(self):
        out = self.run_cli("where", "load")[1]
        self.assertIn("defined (1):\n  lib.py:1", out)
        self.assertIn("used (2):", out)

    def test_order(self):
        self.file("a_test.py", "def load():\n")
        self.file("README.md", "def load(): is an example\n")
        self.file("zoo.py", "class Zoo:\n    def load(self):\n")
        order = [line.path for line in codenotes.find_in_code(self.root, "load")]
        self.assertEqual(order, ["lib.py", "zoo.py", "a_test.py", "app/main.py", "app/main.py", "README.md"])
        self.assertIn("defined (3):\n  zoo.py:2", self.run_cli("where", "Zoo.load")[1])

    def test_what_counts_as_a_definition(self):
        yes = ["def go(self):", "async def go():", "class go(Base):", "func (s *Srv) go(x int) {", "pub fn go<T>() {",
               "export const go = 1", "go = 5", "go: int = 5", "  go: function () {", "public static List<X> go(int a) {",
               "CREATE TABLE go (", "#define go 1", "export default function go() {", "  go = async () => {",
               "function go() {", "interface go {", "  go() {", "  static async go(a, b = f()) {", "  go(a: number): string {", "void Server::go(int x) {"]
        no = ["go()", "return go(x)", "x = go(y)", "if go == 1:", "go == 1", "await go()", "import go", "  go = 5",
              "new go(", "# we go(there)", "self.go(x)", "foo(go=1)", "let x = go", "  lambda: go(1),", "go('x', function () {", "go(() => {", "if (go()) {", "Ensure all go (i.e. string) models resolve.", "the default type go is",
              "def gone():", "int x = go(1);"]
        self.assertEqual([t for t in yes if not codenotes.is_definition("go", t)], [])
        self.assertEqual([t for t in no if codenotes.is_definition("go", t)], [])

    def test_search_falls_back_to_the_code(self):
        self.file("lib.py", "def load_config():\n    pass\n")
        for note_exists in (True, False):  # first a weak match on "load", then no match
            code, out = self.run_cli("search", "what", "does", "load_config", "do")
            self.assertEqual(code, 0 if note_exists else 1)
            self.assertIn("in the code: lib.py:1  def load_config():", out)
            (self.root / "notes/n.md").unlink(missing_ok=True)

    def test_why(self):
        self.git("init", "-q")
        source = "def other():\n    return 0\n\ndef retry():\n    return {}\n"
        for value, message in ((1, "Add retry"), (2, "Retry twice\n\nThe provider drops the first call.\n\nSigned-off-by: Someone <s@example.com>")):
            self.file("app/pay.py", source.format(value))
            self.git("add", "app")
            self.git("commit", "-qm", message)
        self.file("app/pay.py", "# not committed\n" * 9 + source.format(2).replace("return 0", "return 9"))
        self.git("commit", "-qam", "Change other")
        self.file("app/pay.py", "# moved\n" * 5 + source.format(2))
        self.run_cli("new", "Retries", "--files", "app/pay.py#retry")
        code, out = self.run_cli("why", "retry")
        self.assertEqual(code, 0)
        self.assertIn("notes/retries.md  Retries\n", out)
        self.assertIn("The provider drops the first call.", out)
        self.assertIn("Add retry", out)
        self.assertNotIn("Someone", out)
        self.assertNotIn("Change other", out)
        self.assertEqual(self.run_cli("why", "app/pay.py#retry"), (code, out))

    def test_comments_that_explain(self):
        self.git("init", "-q")
        self.file("pay.py", "# WHY: the provider drops\n# the first call\n@retry\ndef pay():\n    x = 1  # HACK(sam): off by one\n    return x\n\n# NOTE: elsewhere\n")
        self.file("pay.js", "/* NOTE: refunds are\n * asynchronous\n */\nlet note = 'NOTE: not a comment'\n")
        self.file("guide.md", "# NOTE: documents are skipped\n")
        found = {note.slug: note.lines[0] for note in codenotes.code_comments(self.root)}
        self.assertEqual(found, {
            "pay.py:1": "WHY: the provider drops the first call",
            "pay.py:5": "HACK(sam): off by one",
            "pay.py:8": "NOTE: elsewhere",
            "pay.js:1": "NOTE: refunds are asynchronous",
        })
        self.assertIn("in a comment: pay.js:1  NOTE: refunds", self.run_cli("search", "asynchronous", "refunds")[1])
        self.git("add", ".")
        self.git("commit", "-qm", "Add pay")
        out = self.run_cli("why", "pay")[1]
        self.assertIn("pay.py:1  WHY: the provider", out)
        self.assertIn("pay.py:5  HACK", out)
        self.assertNotIn("elsewhere", out)

    def test_why_in_a_project_inside_a_bigger_repository(self):
        inner = self.root / "app"
        self.git("init", "-q")
        self.file("app/pay.py", "def retry():\n    return 1\n")
        self.git("add", "app")
        self.git("commit", "-qm", "Add retry")
        os.chdir(inner)
        self.run_cli("init")
        self.assertIn("Add retry", self.run_cli("why", "retry")[1])

    def test_why_asks_when_a_name_is_unclear(self):
        self.file("a.py", "class A:\n    def go(self):\n        pass\n")
        self.file("b.py", "class B:\n    def go(self):\n        pass\n")
        self.file("tests/test_a.py", "def go():\n    pass\ndef load():\n    pass\n")
        self.assertEqual(codenotes.find_definition(self.root, "A.go"), ("a.py", "A.go"))
        self.assertEqual(codenotes.find_definition(self.root, "load"), ("lib.py", "load"))
        code, out = self.run_cli("why", "go")
        self.assertEqual(code, 2)
        self.assertIn("defined 2 times", out)
        for name in ("nope", "gone.py#x", "../x#y"):
            self.assertEqual(self.run_cli("why", name)[0], 2)

    def test_line_numbers_match_git(self):
        self.file("feed.py", "x = 1\n\x0c\ndef feed():\n    pass\n")
        self.assertEqual(self.paths("feed"), ["feed.py:3"])
        self.git("init", "-q")
        self.assertEqual(self.paths("feed"), ["feed.py:3"])

    def test_where_skips_files_it_cannot_read(self):
        real = Path.read_bytes

        def read(path):
            if path.name == "main.py":
                raise PermissionError(13, "Permission denied", str(path))
            return real(path)

        with mock.patch.object(Path, "read_bytes", read):
            self.assertEqual(self.paths("load"), ["lib.py:1"])

    def test_file_errors_are_one_line(self):
        (self.root / "sub").mkdir()
        os.chdir(self.root / "sub")
        self.file("sub/notes", "a file, not a folder")
        code, out = self.run_cli("init")
        self.assertEqual((code, out.count("\n")), (2, 1))

    def test_a_definition_is_followed_to_its_real_end(self):
        """The last line of go is always `return 1`, and z is never part of it."""
        sources = {
            "text at the margin": 'def go():\n    s = """\nSELECT\n"""\n    return 1\n\ndef z():\n    pass\n',
            "preprocessor": "int go(int a) {\n#ifdef X\n  a++;\n#endif\n  return 1;\n}\nint z(void) {\n}\n",
            "template string": "function go() {\n  const a = `\nhello\n`\n  return 1\n}\nfunction z() {\n}\n",
            "brace on its own line": "int go(int a)\n{\n  return 1;\n}\nint z(void)\n{\n}\n",
            "long header": "def go(\n    a,\n) -> int:\n    return 1\n\nz = 2\n",
            "last method of a class": "class A {\n  go() {\n    return 1\n  }\n}\nclass z {\n}\n",
            "lone quotes": "def go():\n    a = \"\'\'\'\"\n    return 1\n\ndef z():\n    pass\n",
        }
        for case, source in sources.items():
            text = codenotes.block(source, "go")
            self.assertIn("return 1", text, case)
            self.assertNotIn("z", text, case)
            self.assertLess(text.count("}"), 2, case)

    def test_decorators_belong_to_the_function(self):
        source = '@first\n@app.get(\n    "/x",\n)\ndef go():\n    pass\n'
        self.assertEqual(codenotes.block("a = 1\n" + source, "go"), source.rstrip())
        self.assertEqual(codenotes.block("if a:\n    b()\ndef go():\n    pass\n", "go"), "def go():\n    pass")

    def test_suggest(self):
        self.git("init", "-q")
        for i in range(3):
            self.file("app/main.py", f"{i}")
            self.file("lib.py", f"{i}")
            self.file("tests/test_x.py", f"{i}")
            self.git("add", "app", "lib.py", "tests")
            self.git("commit", "-qm", f"{i}")
        self.run_cli("new", "Lib", "--files", "lib.py")
        self.assertEqual(self.run_cli("suggest")[1], "   3 commits  app/main.py\n")

    def test_suggest_without_git(self):
        self.assertEqual(self.run_cli("suggest")[0], 2)

    def test_agent_block_is_updated_in_place(self):
        path = self.file("AGENTS.md", "# Mine\n")
        self.run_cli("agent")
        once = path.read_text()
        self.assertTrue(once.startswith("# Mine\n\n<!-- codenotes:start -->"))
        path.write_text(once + "\nafter\n")
        self.run_cli("agent")
        self.assertEqual(path.read_text(), once + "\nafter\n")
        self.assertFalse((self.root / "CLAUDE.md").exists())

    def test_a_note_can_watch_one_definition(self):
        source = "import os\n\nclass A:\n    def go(\n        self,\n    ):\n        return 1\n\n    def other(self):\n        return 2\n\ndef go():\n    pass\n"
        self.file("lib.py", source)
        self.run_cli("new", "Go", "--files", "lib.py#A.go")
        self.file("lib.py", "# moved down\n" + source.replace("return 2", "return 3"))
        self.assertEqual(self.run_cli("check")[0], 0)
        self.assertEqual(self.run_cli("for", "lib.py")[0], 0)
        self.file("lib.py", source.replace("return 1", "return 9"))
        self.assertIn("lib.py#A.go changed", self.run_cli("check")[1])
        self.file("lib.py", "x = 1\n")
        self.assertIn("lib.py#A.go no longer exists", self.run_cli("check")[1])
        self.assertEqual(self.run_cli("new", "T", "--files", "lib.py#nope")[0], 2)

    def test_block_with_braces(self):
        text = "function a() {\n  if (x) {\n    y()\n  }\n}\n\nfunction b() {\n}\n"
        self.assertEqual(codenotes.block(text, "a"), "function a() {\n  if (x) {\n    y()\n  }\n}")


if __name__ == "__main__":
    unittest.main()
