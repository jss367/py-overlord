import subprocess

import pytest

from scripts import build_pages


def test_pages_publish_only_committed_catalog_and_link_evidence(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    monkeypatch.setattr(build_pages, "ROOT", repo)

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=repo).decode().strip()

    def write(name, contents):
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents)

    git("init", "-q")
    write("assets/crowned-raven.svg", "<svg/>")
    write("assets/apple-touch-icon.png", "icon")
    write(
        "reports/index.html",
        '<head></head><img src="../assets/crowned-raven.svg"><a href="boards/sample.html">Board</a>',
    )
    write(
        "reports/boards/sample.html",
        """<head></head><a href="../strategies/demo.html#buy">Plan</a>
<a href="../../boards/my%20board.txt">Download</a>
<a href='../../README.md#notes'>Notes</a>
<a href="https://example.org/">External</a>""",
    )
    write("reports/strategies/demo.html", '<h1 id="buy">Buy</h1>')
    write("reports/private.html", "local report")
    write("reports/cards/cards.css", "body {}")
    write("reports/cards/index.html", '<link href="cards.css"><a href="witch.html">Witch</a>')
    write("reports/cards/witch.html", "Witch")
    write("reports/cards/private.json", "excluded")
    write("boards/my board.txt", "Village")
    write("README.md", "# Notes")
    git("add", ".")
    git(
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.org",
        "commit",
        "-qm",
        "Seed",
    )
    sha = git("rev-parse", "HEAD")
    write("reports/boards/untracked.html", "local")
    write("reports/index.html", "uncommitted")
    site = tmp_path / "public"
    assert build_pages.build(site) == 6
    assert {f.relative_to(site).as_posix() for f in site.rglob("*") if f.is_file()} == {
        ".nojekyll",
        "assets/crowned-raven.svg",
        "assets/apple-touch-icon.png",
        "cards/cards.css",
        "cards/index.html",
        "cards/witch.html",
        "index.html",
        "boards/sample.html",
        "strategies/demo.html",
    }
    assert "uncommitted" not in (site / "index.html").read_text()
    board = (site / "boards/sample.html").read_text()
    home = (site / "index.html").read_text()
    assert '<img src="assets/crowned-raven.svg">' in home
    assert 'href="assets/crowned-raven.svg"' in home
    assert 'href="../assets/crowned-raven.svg"' in board
    assert 'href="../assets/apple-touch-icon.png"' in board
    assert "../strategies/demo.html#buy" in board
    assert (
        f"raw.githubusercontent.com/jss367/py-overlord/{sha}/boards/my%20board.txt"
        in board
    )
    assert f"github.com/jss367/py-overlord/blob/{sha}/README.md#notes" in board
    assert "https://example.org/" in board
    with pytest.raises(ValueError, match="empty"):
        build_pages.build(site)
    git("rm", "boards/my board.txt")
    git(
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.org",
        "commit",
        "-qm",
        "Remove",
    )
    with pytest.raises(ValueError, match="Broken link"):
        build_pages.build(tmp_path / "broken")
