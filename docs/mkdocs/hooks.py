"""MkDocs hook: build the HTML documentation from the whole repository.

The project's Markdown lives at the repository root, in docs/, in the toolkit
guides under pytest-pqtls/ and in the archived editions. MkDocs refuses a
docs_dir that is the config file's own directory and checks that before hooks
run, so mkdocs.yml names docs/ and this hook widens docs_dir to the repository
root afterwards. The exclude_docs list in mkdocs.yml keeps the site output and
tool files out of the build.

Output paths:
- docs/mkdocs/index.md is the site's landing page (index.html). The repository
  README, which GitHub shows on the project page, becomes overview.html.
- Paths that start with a dot (.agents/, .github/) are published without the
  dot. GitHub Pages uploads skip hidden directories, and some web servers
  refuse to serve them.
- The licence and checksum files the guides link to (PLAIN_TEXT) get a .txt
  name, so browsers show them instead of downloading them.

The landing page reads the release version and Python floor from
pytest-pqtls/pyproject.toml, so it never states a stale version.

The package README (pytest-pqtls/README.md) is also the description shown on
PyPI, where relative links do not work, so its links to other files are full
GitHub URLs. For the site they are turned back into links between the site's
own pages, which MkDocs then checks like any other link.

Archived editions (editions/<code>/...):
- Their pages get a lower search weight, because they repeat the same terms
  in fifteen languages and the current guides should rank first.
- Each page declares its language and writing direction (pq_lang, pq_dir),
  which overrides/main.html applies, so Arabic reads right to left and
  screen readers use the right pronunciation.
- The language list comes from extra.editions in mkdocs.yml. It renders as
  flag tiles where a page contains <!-- pq:languages -->, and above the
  editions table on editions/README.md.
"""

import html
import logging
import posixpath
import re
import tomllib
from pathlib import Path

log = logging.getLogger("mkdocs.hooks.pqtls")

LANDING_PAGE = "docs/mkdocs/index.md"
REPOSITORY_README = "README.md"
PACKAGE_README = "pytest-pqtls/README.md"
REPOSITORY_FILES = "https://github.com/PelagionRobotics/pelagion-quantum-handshake/blob/main/"
REPOSITORY_LINK = re.compile(r"\]\(" + re.escape(REPOSITORY_FILES) + r"([^)#\s]+)(#[^)\s]*)?\)")
PLAIN_TEXT = ("LICENSE", "pytest-pqtls/LICENSE", "SHA256SUMS", "examples/cloud/SHA256SUMS")
ARCHIVED_EDITION_SEARCH_BOOST = 0.25


def on_config(config):
    root = Path(config.config_file_path).resolve().parent
    config.docs_dir = str(root)

    project = tomllib.loads((root / "pytest-pqtls/pyproject.toml").read_text("utf-8"))["project"]
    floor = re.fullmatch(r">=\s*(\d+\.\d+)", project["requires-python"].strip())
    config.extra["pqtls_version"] = project["version"]
    config.extra["pqtls_python"] = f"Python {floor.group(1)}+" if floor else None
    return config


def _move(file, dest_uri):
    file.dest_uri = dest_uri
    # url and abs_dest_path are cached separately from dest_uri.
    file.__dict__.pop("url", None)
    file.__dict__.pop("abs_dest_path", None)


def on_files(files, config):
    for file in files:
        if file.src_uri == LANDING_PAGE:
            _move(file, "index.html")
        elif file.src_uri == REPOSITORY_README:
            _move(file, "overview.html")
        elif file.src_uri in PLAIN_TEXT:
            _move(file, file.dest_uri + ".txt")
        elif file.dest_uri.startswith("."):
            _move(file, file.dest_uri[1:])
    return files


def _edition(config, path):
    """Return the extra.editions entry for a page under editions/<code>/."""
    parts = path.split("/")
    if len(parts) < 3 or parts[0] != "editions":
        return None
    return next((e for e in config.extra.get("editions", []) if e["code"] == parts[1]), None)


def _site_links(markdown, page, config, files):
    """Turn the package README's GitHub links back into links within the site."""
    folder = posixpath.dirname(page.file.src_uri)

    def local(match):
        target, anchor = match.group(1), match.group(2) or ""
        if files.get_file_from_path(target) is None:
            if not (Path(config.docs_dir) / target).exists():
                log.warning("Link to '%s' in %s: no such file in the repository", target, page.file.src_uri)
            return match.group(0)
        return "](" + posixpath.relpath(target, folder) + anchor + ")"

    return REPOSITORY_LINK.sub(local, markdown)


def on_page_markdown(markdown, page, config, files):
    path = page.file.src_uri
    if path == PACKAGE_README:
        markdown = _site_links(markdown, page, config, files)
    if path.startswith("editions/") and path != "editions/README.md":
        search = page.meta.setdefault("search", {})
        search.setdefault("boost", ARCHIVED_EDITION_SEARCH_BOOST)
        edition = _edition(config, path)
        if edition:
            page.meta.setdefault("pq_lang", edition["code"])
            page.meta.setdefault("pq_dir", edition.get("dir", "ltr"))
    return markdown


LANGUAGES_PLACEHOLDER = "<!-- pq:languages -->"


def _language_tiles(page, config, files):
    def href(path):
        target = files.get_file_from_path(path)
        if target is None:
            raise ValueError(f"language tiles: {path} is not part of the site")
        return html.escape(target.url_relative_to(page.file), quote=True)

    items = []
    for edition in config.extra.get("editions", []):
        raw_code = edition["code"]
        code = html.escape(raw_code, quote=True)
        native = html.escape(edition["native"])
        guide = href("editions/" + raw_code + "/paper/hybrid-tls-field-guide.md")
        flag = href("docs/assets/flags/" + raw_code + ".svg")
        direction = ""
        if edition.get("dir"):
            direction = ' dir="' + html.escape(edition["dir"], quote=True) + '"'
        english = ""
        if edition["english"] != edition["native"]:
            english = '<span class="pq-lang-tile__english">' + html.escape(edition["english"]) + "</span>"
        items.append(
            f'<li><a class="pq-lang-tile" href="{guide}" hreflang="{code}">'
            f'<img class="pq-flag" src="{flag}" alt="" width="24" height="18">'
            f'<span class="pq-lang-tile__names"><span class="pq-lang-tile__native" lang="{code}"{direction}>{native}</span>'
            f"{english}</span></a></li>"
        )
    return '<ul class="pq-langs" aria-label="Field guide languages">' + "".join(items) + "</ul>"


def on_page_content(html_text, page, config, files):
    if LANGUAGES_PLACEHOLDER in html_text:
        html_text = html_text.replace(LANGUAGES_PLACEHOLDER, _language_tiles(page, config, files))
    elif page.file.src_uri == "editions/README.md":
        # Show the flag tiles under the introduction, above the detailed table.
        end = html_text.find("</p>")
        if end != -1:
            end += len("</p>")
            html_text = html_text[:end] + _language_tiles(page, config, files) + html_text[end:]
    return html_text


HELP_SCRIPT = "docs/assets/site.js"


def on_post_build(config):
    """Warn about Quick help links whose page or heading is missing.

    The CI workflow fails on any new warning, so a moved page cannot leave the
    assistant pointing nowhere.
    """
    site = Path(config.site_dir)
    script = (Path(config.docs_dir) / HELP_SCRIPT).read_text("utf-8")
    for target in sorted(set(re.findall(r'link\("([^"]+)"', script))):
        page, _, anchor = target.partition("#")
        path = site / page
        if not path.is_file():
            log.warning("Quick help link '%s' in %s: page not found in the site", target, HELP_SCRIPT)
        elif anchor and f'id="{anchor}"' not in path.read_text("utf-8"):
            log.warning("Quick help link '%s' in %s: heading not found", target, HELP_SCRIPT)
