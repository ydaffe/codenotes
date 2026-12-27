"""Time and size of codenotes with many notes. Run: python bench/bench.py [how many notes]"""
import random
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "codenotes.py"
WORDS = """account address archive batch billing branch buffer cache cancel channel client commit config
connection cookie counter currency customer deadline delay deploy domain email error event export field
filter folder gateway handler header import index invoice job key language limit lock log login merge message
metric migration network notice order owner page parser password patch payment permission plugin policy price
profile proxy queue quota rate receipt record refund region release report request retry role route rule
schedule schema search secret server session signal signature socket source status storage stream template
tenant thread timeout token trace upload user validation vendor version webhook window worker""".split()


def main():
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
    pick = random.Random(7)
    with tempfile.TemporaryDirectory() as folder:
        notes = Path(folder) / "notes"
        notes.mkdir()
        (notes / "_template.md").write_text("")
        for i in range(count):
            body = "\n\n".join(
                f"## {' '.join(pick.choices(WORDS, k=3))}\n\n" + " ".join(pick.choices(WORDS, k=80)) for _ in range(3)
            )
            title = " ".join(pick.choices(WORDS, k=4))
            (notes / f"note-{i}.md").write_text(f"---\ntitle: {title}\ntags: {pick.choice(WORDS)}\n---\n\n{body}\n")
        size = sum(path.stat().st_size for path in notes.iterdir())
        times = []
        for _ in range(5):
            start = time.perf_counter()
            query = pick.sample(WORDS, 3)
            subprocess.run([sys.executable, str(SCRIPT), "search", *query], cwd=folder, stdout=subprocess.DEVNULL, check=False)
            times.append(time.perf_counter() - start)
    print(f"{count} notes: {size / 1e6:.2f} MB, one search {sorted(times)[2]:.2f} s (script: {SCRIPT.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
