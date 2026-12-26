"""Stage the committed HTML catalog at the root of a GitHub Pages artifact."""

import argparse
from html import escape, unescape
from pathlib import Path
import posixpath
import re
import subprocess
from urllib.parse import quote, unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r"""(\b(?:href|src)\s*=\s*)(["'])(.*?)\2""", re.IGNORECASE)


def build(output: Path, revision: str = "HEAD") -> int:
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT)

    sha = git("rev-parse", "--verify", f"{revision}^{{commit}}").decode().strip()
    files = set(git("ls-tree", "-r", "--name-only", "-z", sha).decode().split("\0"))
    pages = {
        f
        for f in files
        if f in {"reports/index.html", "reports/cards/cards.css"}
        or (
            f.startswith(("reports/boards/", "reports/strategies/", "reports/cards/"))
            and f.endswith(".html")
        )
    }
    if "reports/index.html" not in pages:
        raise ValueError("Missing catalog home page")
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise ValueError("Use an empty output directory")

    def rewrite(match):
        attr, delimiter, value = match.groups()
        url = urlsplit(unescape(value))
        if url.scheme or url.netloc or not url.path:
            return match[0]
        path = posixpath.normpath(
            posixpath.join(posixpath.dirname(page), unquote(url.path))
        )
        if path not in files:
            raise ValueError(f"Broken link in {page}: {value}")
        if path in pages:
            return match[0]
        # Keep code, downloads and supporting evidence on GitHub at this exact revision.
        base = "https://github.com/jss367/py-overlord/blob"
        if path.endswith((".txt", ".json", ".jsonl")):
            base = "https://raw.githubusercontent.com/jss367/py-overlord"
        target = f"{base}/{sha}/{quote(path)}"
        if url.query:
            target += "?" + url.query
        if url.fragment:
            target += "#" + url.fragment
        return f"{attr}{delimiter}{escape(target)}{delimiter}"

    for page in sorted(pages):
        dest = output / page.removeprefix("reports/")
        dest.parent.mkdir(parents=True, exist_ok=True)
        html = git("show", f"{sha}:{page}").decode()
        dest.write_text(LINK.sub(rewrite, html), encoding="utf-8")
    (output / ".nojekyll").touch()
    return len(pages)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(f"Staged {build(args.output)} catalog pages")
