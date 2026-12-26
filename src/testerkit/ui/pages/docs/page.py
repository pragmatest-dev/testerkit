"""Generic documentation page renderer."""

import re
from pathlib import Path

from nicegui import ui
from starlette.responses import RedirectResponse

from testerkit.docs_tree import OLD_SECTIONS, docs_dir, load_redirects, load_sidebar
from testerkit.ui.pages.docs.heading_ids import render_docs_html
from testerkit.ui.pages.docs.sidebar import render_sidebar, topic_of, written_sidebar

DOCS_DIR = docs_dir()

# The sections of the old structure, which keep their own sidebar.
KNOWN_SECTIONS = set(OLD_SECTIONS)


def _listed_address(address: str) -> bool:
    """Whether *address* is a written page of the sidebar."""
    return address in load_sidebar().addresses() and (DOCS_DIR / f"{address}.md").is_file()


def _get_section_title(section: str) -> str:
    """Get display title for a section."""
    titles = {
        "tutorial": "Tutorial",
        "integration": "Integration",
        "concepts": "Concepts",
        "how-to": "How-To Guides",
        "reference": "Reference",
    }
    return titles.get(section, section.replace("-", " ").title())


def _get_section_icon(section: str) -> str:
    """Get icon for a section."""
    icons = {
        "tutorial": "school",
        "integration": "sync_alt",
        "concepts": "lightbulb",
        "how-to": "integration_instructions",
        "reference": "api",
    }
    return icons.get(section, "article")


def _extract_title_from_markdown(content: str) -> str:
    """Extract the first heading from markdown content."""
    for line in content.split("\n"):
        line = line.strip()
        if line.startswith("# "):
            return line[2:].strip()
    return "Untitled"


def _find_page_section(page_name: str) -> str | None:
    """Find which section contains a given page."""
    for section in KNOWN_SECTIONS:
        section_dir = DOCS_DIR / section
        if section_dir.exists():
            page_path = section_dir / f"{page_name}.md"
            if page_path.exists():
                return section
    return None


def _moved(address: str) -> RedirectResponse | None:
    """The way to the new page, for an old address whose file is gone."""
    new = load_redirects().get(address)
    if new and not (DOCS_DIR / f"{address}.md").is_file() and (DOCS_DIR / f"{new}.md").is_file():
        return RedirectResponse(f"/docs/{new}")
    return None


def _create_docs_layout(section: str | None = None, page: str | None = None):
    """Create docs layout with breadcrumb in header."""
    address = f"{section}/{page}"
    sidebar = written_sidebar(DOCS_DIR)
    topic = topic_of(sidebar, address)
    from testerkit.ui.shared.layout import create_sidebar

    # Cache-bust the stylesheet by mtime so end users always see CSS
    # updates without a hard refresh. Same pattern as shared/layout.py.
    css_path = Path(__file__).parent.parent.parent / "static" / "global.css"
    try:
        css_version = int(css_path.stat().st_mtime)
    except OSError:
        css_version = 0
    ui.add_head_html(f'<link rel="stylesheet" href="/static/global.css?v={css_version}">')

    # Right-side TOC styles + populator script.
    # Styles live in <head>; script in <body> (after DOM exists).
    # NiceGUI's bundled Tailwind subset doesn't include `lg:block`,
    # so we use an explicit media query for the show/hide breakpoint.
    ui.add_head_html("""
        <style>
          .docs-toc { display: none; }
          @media (min-width: 1024px) {
            .docs-toc { display: block; }
          }
          .docs-toc {
            position: sticky; top: 16px; align-self: flex-start;
            max-height: calc(100vh - 32px); overflow-y: auto;
          }
          #docs-toc-list a {
            display: block; padding: 2px 0;
            color: #475569; text-decoration: none;
          }
          #docs-toc-list a:hover { color: #1e293b; }
          #docs-toc-list a.toc-active { color: #1d4ed8; font-weight: 500; }
          #docs-toc-list li.toc-h3 { padding-left: 0.75rem; font-size: 0.75rem; }
        </style>
    """)
    ui.add_body_html("""
        <script>
          (function() {
            function build() {
              const aside = document.getElementById('docs-toc-aside');
              const list = document.getElementById('docs-toc-list');
              if (!aside || !list) return;
              const prose = document.querySelector('.prose');
              if (!prose) return;
              const headings = Array.from(prose.querySelectorAll('h2[id], h3[id]'));
              if (headings.length < 3) {
                aside.style.display = 'none';
                return;
              }
              list.innerHTML = '';
              headings.forEach(h => {
                const li = document.createElement('li');
                if (h.tagName === 'H3') li.className = 'toc-h3';
                const a = document.createElement('a');
                a.href = '#' + h.id;
                a.textContent = h.textContent;
                li.appendChild(a);
                list.appendChild(li);
              });
              const observer = new IntersectionObserver(entries => {
                const visible = entries.filter(e => e.isIntersecting);
                if (visible.length === 0) return;
                visible.sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
                const activeId = visible[0].target.id;
                list.querySelectorAll('a').forEach(a => {
                  a.classList.toggle('toc-active', a.getAttribute('href') === '#' + activeId);
                });
              }, { rootMargin: '-80px 0px -75% 0px', threshold: 0 });
              headings.forEach(h => observer.observe(h));
            }
            // Prose arrives over WebSocket after DOMContentLoaded —
            // observe insertions until it appears, then build.
            if (document.querySelector('.prose')) {
              build();
            } else {
              const mo = new MutationObserver(() => {
                if (document.querySelector('.prose')) {
                  mo.disconnect();
                  build();
                }
              });
              mo.observe(document.body, { childList: true, subtree: true });
            }
          })();
        </script>
    """)
    # Mermaid diagram rendering. NiceGUI strips the ``class="language-X"``
    # attribute on ``<code>`` elements, so we can't select by language hint.
    # Instead we sniff fenced code blocks by their content: the first non-
    # whitespace line of a mermaid block starts with one of the diagram-
    # type keywords (``flowchart``, ``erDiagram``, ``sequenceDiagram``,
    # ``stateDiagram``, ``classDiagram``, ``gantt``, ``pie``, ``journey``,
    # ``gitGraph``, ``mindmap``, ``timeline``).
    #
    # NiceGUI also injects content over WebSocket after ``DOMContentLoaded``,
    # so use a ``MutationObserver`` to catch blocks whenever they appear.
    # A ``WeakSet`` of processed blocks makes the operation idempotent.
    ui.add_head_html("""
        <style>
            div.mermaid {
                cursor: zoom-in; position: relative;
                padding: 12px; margin: 16px 0;
                background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px;
                text-align: center;
            }
            div.mermaid > svg {
                max-width: 100% !important;
                height: auto !important;
                display: inline-block;
            }
            div.mermaid:hover::after {
                content: "click to expand";
                position: absolute; top: 6px; right: 10px;
                font-size: 11px; color: #475569;
                background: rgba(255, 255, 255, 0.9);
                border: 1px solid #cbd5e1;
                padding: 2px 8px; border-radius: 4px;
                pointer-events: none;
            }
            .mermaid-overlay {
                position: fixed; inset: 0;
                background: rgba(15, 23, 42, 0.88);
                z-index: 9999; cursor: zoom-out;
                display: flex; align-items: center; justify-content: center;
                padding: 24px;
                overflow: auto;
            }
            .mermaid-overlay > svg {
                background: white; border-radius: 8px; padding: 24px;
                box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.5);
            }
            .mermaid-overlay-hint {
                position: fixed; bottom: 16px; left: 50%;
                transform: translateX(-50%);
                color: #cbd5e1; font-size: 12px;
                background: rgba(0,0,0,0.4); padding: 4px 10px; border-radius: 4px;
            }
        </style>
        <script type="module">
            import mermaid from 'https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs';
            mermaid.initialize({ startOnLoad: false, theme: 'neutral' });
            window.mermaid = mermaid;

            const MERMAID_KEYWORDS = new RegExp(
                '^\\\\s*(?:%%[\\\\s\\\\S]*?%%\\\\s*)*' +
                '(flowchart|graph|erDiagram|sequenceDiagram|stateDiagram(-v2)?|' +
                'classDiagram|gantt|pie|journey|gitGraph|mindmap|timeline|' +
                'requirementDiagram|C4Context|C4Container|quadrantChart|' +
                'xychart-beta|sankey-beta|block-beta)\\\\b'
            );
            const seen = new WeakSet();

            function attachZoom(container) {
                container.addEventListener('click', () => {
                    const svg = container.querySelector('svg');
                    if (!svg) return;
                    const overlay = document.createElement('div');
                    overlay.className = 'mermaid-overlay';
                    const clone = svg.cloneNode(true);
                    // Strip mermaid's intrinsic width/height + its inline
                    // max-width cap so CSS can fully upscale via viewBox.
                    // preserveAspectRatio defaults to "xMidYMid meet" so
                    // contents fit without distortion.
                    clone.removeAttribute('width');
                    clone.removeAttribute('height');
                    clone.style.maxWidth = 'none';
                    clone.style.maxHeight = 'none';
                    clone.style.width = '92vw';
                    clone.style.height = '88vh';
                    overlay.appendChild(clone);
                    const hint = document.createElement('div');
                    hint.className = 'mermaid-overlay-hint';
                    hint.textContent = 'click anywhere to close • Esc';
                    overlay.appendChild(hint);
                    const close = () => {
                        overlay.remove();
                        document.removeEventListener('keydown', onKey);
                    };
                    const onKey = (e) => { if (e.key === 'Escape') close(); };
                    overlay.addEventListener('click', close);
                    document.addEventListener('keydown', onKey);
                    document.body.appendChild(overlay);
                });
            }

            function processMermaidBlocks(root) {
                const blocks = (root || document).querySelectorAll('pre > code');
                const newContainers = [];
                blocks.forEach((block) => {
                    if (seen.has(block)) return;
                    const text = block.textContent || '';
                    if (!MERMAID_KEYWORDS.test(text)) return;
                    seen.add(block);
                    const pre = block.parentElement;
                    const container = document.createElement('div');
                    container.className = 'mermaid';
                    container.textContent = text;
                    pre.replaceWith(container);
                    newContainers.push(container);
                });
                if (newContainers.length > 0) {
                    mermaid.run({ querySelector: 'div.mermaid:not([data-processed="true"])' })
                        .then(() => newContainers.forEach(attachZoom))
                        .catch((err) => console.warn('mermaid render failed', err));
                }
            }

            const observer = new MutationObserver((mutations) => {
                for (const m of mutations) {
                    for (const node of m.addedNodes) {
                        if (node.nodeType === 1) processMermaidBlocks(node);
                    }
                }
            });

            const start = () => {
                processMermaidBlocks(document);
                observer.observe(document.body, { childList: true, subtree: true });
            };

            if (document.readyState === 'loading') {
                document.addEventListener('DOMContentLoaded', start);
            } else {
                start();
            }
        </script>
    """)
    ui.query("body").classes("bg-slate-50")

    create_sidebar()

    # Header with breadcrumb
    with ui.header().classes("bg-white border-b border-slate-200 shadow-sm"):
        with ui.row().classes("gap-2 text-sm items-center"):
            ui.link("Docs", "/docs").classes("text-slate-500 hover:text-blue-600")
            if topic:
                entries = [e for e in topic.walk() if e.address]
                ui.icon("chevron_right").classes("text-xs text-slate-400")
                ui.link(topic.title, f"/docs/{entries[0].address}").classes(
                    "text-slate-500 hover:text-blue-600"
                )
                ui.icon("chevron_right").classes("text-xs text-slate-400")
                title = next(e.title for e in entries if e.address == address)
                ui.label(title).classes("text-slate-800 font-medium")
            elif section:
                ui.icon("chevron_right").classes("text-xs text-slate-400")
                if page:
                    ui.link(_get_section_title(section), f"/docs/{section}").classes(
                        "text-slate-500 hover:text-blue-600"
                    )
                    ui.icon("chevron_right").classes("text-xs text-slate-400")
                    ui.label(page.replace("-", " ").title()).classes("text-slate-800 font-medium")
                else:
                    ui.label(_get_section_title(section)).classes("text-slate-800 font-medium")


def _parse_section_outline(section: str) -> list[tuple[str | None, list[tuple[str, str]]]]:
    """Parse ``<section>/index.md`` into an ordered tree of groups.

    Each group is ``(group_label, [(page_title, page_slug), ...])``. Group
    label is the H2 heading text under which the page links appear; ``None``
    means "links appear before any H2 in index.md."

    Pages that exist in the section but aren't referenced by index.md are
    appended at the end under an ``"Other"`` group so nothing is hidden.

    With no ``index.md`` present, returns a single unnamed group containing
    every page in alphabetical order (legacy behavior).
    """
    section_dir = DOCS_DIR / section
    # rglob discovers pages in subdirectories too (e.g.
    # ``reference/operator-ui/dashboard.md``). Slugs are stored as
    # forward-slash paths relative to the section dir, without the
    # ``.md`` extension — the same shape used in URLs and in the
    # link-href captures from index.md.
    all_pages = sorted(
        str(p.relative_to(section_dir).with_suffix("")).replace("\\", "/")
        for p in section_dir.rglob("*.md")
        if p.stem != "index"
    )
    if not all_pages:
        return []

    index_path = section_dir / "index.md"
    if not index_path.exists():
        items = [(_page_title(section_dir / f"{slug}.md", slug), slug) for slug in all_pages]
        return [(None, items)]

    text = index_path.read_text()
    groups: list[tuple[str | None, list[tuple[str, str]]]] = []
    current_label: str | None = None
    current_items: list[tuple[str, str]] = []
    referenced: set[str] = set()

    link_re = re.compile(r"\[([^\]]+)\]\(([^)#?\s]+?)\.md\)")
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("## "):
            if current_items or current_label is not None:
                groups.append((current_label, current_items))
            current_label = stripped[3:].strip()
            current_items = []
            continue
        for match in link_re.finditer(line):
            title, target = match.group(1), match.group(2)
            # Index links may be ``operator-ui/dashboard.md`` (nested)
            # or ``cli.md`` (flat). Drop the ``.md`` and match against
            # the same shape ``all_pages`` carries.
            slug = target.removeprefix("./")
            if slug in all_pages and slug not in referenced:
                current_items.append((title, slug))
                referenced.add(slug)

    if current_items or current_label is not None:
        groups.append((current_label, current_items))

    leftovers = [slug for slug in all_pages if slug not in referenced]
    if leftovers:
        items = [(_page_title(section_dir / f"{slug}.md", slug), slug) for slug in leftovers]
        groups.append(("Other", items))

    return [g for g in groups if g[1]]


def _page_title(path: Path, fallback_slug: str) -> str:
    try:
        return _extract_title_from_markdown(path.read_text())
    except OSError:
        return fallback_slug.replace("-", " ").title()


def _numeric_prefix(slug: str) -> str | None:
    """Return the leading numeric prefix of a doc slug, e.g. `01-first-test` → `01`."""
    m = re.match(r"^(\d+)-", slug)
    return m.group(1) if m else None


def _render_sidebar_nav(section: str, current_page: str | None = None):
    """Render the section sidebar as a tree driven by ``index.md``."""
    outline = _parse_section_outline(section)
    if not outline:
        return

    # Sidebar background matches the page body (slate-50) so the prose
    # column (rendered on bg-white below) reads as the focal surface and
    # the sidebar reads as ambient chrome. The earlier bg-white sidebar
    # created a visible vertical seam between the dark NiceGUI app
    # sidebar and the white docs panel — slate-50 here keeps the docs
    # area visually unified.
    with ui.column().classes("w-56 p-4 border-r border-slate-200 docs-sidebar bg-slate-50"):
        ui.label(_get_section_title(section).upper()).classes(
            "text-xs text-slate-500 font-medium mb-2"
        )

        def _render_link(title: str, slug: str, group_label: str | None) -> None:
            is_current = slug == current_page
            prefix = _numeric_prefix(slug)
            base_pl = "pl-3" if group_label is not None else "pl-2"
            if is_current:
                link_classes = (
                    f"text-sm py-1 {base_pl} pr-2 block border-l-2 border-blue-600 "
                    "bg-blue-50 text-blue-900 font-medium rounded-r no-underline"
                )
                badge_color = "text-blue-700"
            else:
                link_classes = (
                    f"text-sm py-1 {base_pl} pr-2 block border-l-2 border-transparent "
                    "text-slate-700 hover:border-slate-300 hover:bg-white "
                    "hover:text-blue-600 rounded-r no-underline"
                )
                badge_color = "text-slate-400"
            with ui.link(target=f"/docs/{section}/{slug}").classes(link_classes):
                with ui.row().classes("items-baseline gap-2 flex-nowrap"):
                    if prefix is not None:
                        ui.label(prefix).classes(f"text-xs font-mono {badge_color} shrink-0")
                    ui.label(title).classes("text-sm truncate")

        for group_label, items in outline:
            if group_label is None:
                # No group label — render items inline (tutorial sequence,
                # legacy ungrouped sections).
                for title, slug in items:
                    _render_link(title, slug, None)
                continue

            # Accordion: the group containing the current page expands;
            # all other groups collapse. Each group is its own expansion
            # so clicking another group's header opens just that one
            # (Quasar default — no exclusivity needed). Text styling
            # lives on Quasar's header-class so it doesn't cascade into
            # the child items.
            #
            # Visual hierarchy: group headers are larger + darker + bolder
            # than child items so the section break is the dominant cue;
            # children sit under it as a list. (Earlier pass had this
            # inverted — text-xs slate-500 headers above text-sm slate-700
            # children — which made children out-shout their parents.)
            group_has_current = any(slug == current_page for _, slug in items)
            header_classes = "text-sm text-slate-900 font-semibold"
            with (
                ui.expansion(group_label, value=group_has_current)
                .classes("w-full mt-2")
                .props(f"dense header-class='{header_classes}'")
            ):
                for title, slug in items:
                    _render_link(title, slug, group_label)


class _DocsMarkdown(ui.markdown):
    """``ui.markdown`` whose headings get GitHub-style ids (the ids the site and GitHub use).

    The ids power anchor links and the right-side TOC.
    """

    def _handle_content_change(self, content: str) -> None:
        html = render_docs_html(content)
        if self._props.get("innerHTML") != html:
            self._props["innerHTML"] = html


def _render_doc_page_content(section: str, page: str):
    """Render the content of a documentation page (without layout)."""
    md_path = DOCS_DIR / section / f"{page}.md"
    address = f"{section}/{page}"
    listed = _listed_address(address)

    with ui.element("div").classes("docs-layout"):
        # Sidebar navigation (sticky)
        if listed:
            render_sidebar(DOCS_DIR, address)
        else:
            _render_sidebar_nav(section, page)

        # Main content (scrolls with window). Reference pages get a wider
        # container (max-w-5xl) so the heavy field/type/default tables
        # stop squashing. Other sections keep max-w-4xl for comfortable
        # body-text reading.
        content_width = "max-w-5xl" if section == "reference" else "max-w-4xl"
        with ui.column().classes(f"docs-content p-6 {content_width}"):
            if md_path.exists():
                content = md_path.read_text()
                _DocsMarkdown(content).classes("prose prose-slate max-w-none")

                # Edit-on-GitHub footer. Links to the source on main.
                # Source path is relative to the repo root.
                github_url = f"https://github.com/pragmatest-dev/testerkit/blob/main/docs/{section}/{page}.md"
                with ui.row().classes("mt-8 text-sm text-slate-500"):
                    ui.link("Edit this page on GitHub →", target=github_url, new_tab=True).classes(
                        "text-slate-500 hover:text-slate-800 hover:underline no-underline"
                    )

                # Next/prev navigation — prominent button cards so the next step is
                # the obvious continuation, not a footnote.
                # Previous and next stay inside the topic, or inside the old section.
                if listed:
                    topic = topic_of(written_sidebar(DOCS_DIR), address)
                    assert topic is not None  # a listed page is in one
                    items = [(e.title, e.address) for e in topic.walk() if e.address]
                    group_title, here = topic.title, address
                    base = "/docs"
                else:
                    items = [i for _, group in _parse_section_outline(section) for i in group]
                    group_title, here = _get_section_title(section), page
                    base = f"/docs/{section}"
                ordered = [slug for _, slug in items]
                if here in ordered:
                    idx = ordered.index(here)
                    title_for = {slug: title for title, slug in items}
                    prev_slug = ordered[idx - 1] if idx > 0 else None
                    next_slug = ordered[idx + 1] if idx < len(ordered) - 1 else None

                    # Show "Step N of M" position for tutorial pages (they
                    # read sequentially). Other sections aren't a path.
                    if section == "tutorial" and not listed:
                        ui.label(f"{group_title} · Step {idx + 1} of {len(ordered)}").classes(
                            "mt-4 text-center text-xs text-slate-500"
                        )

                    btn_base = (
                        "block flex-1 p-4 border rounded-lg "
                        "bg-white border-slate-200 hover:border-blue-500 hover:shadow-md "
                        "transition no-underline"
                    )
                    with ui.row().classes("mt-8 pt-8 border-t border-slate-200 gap-4 w-full"):
                        if prev_slug:
                            with ui.link(target=f"{base}/{prev_slug}").classes(
                                btn_base + " text-left"
                            ):
                                ui.label(f"← Previous · {group_title}").classes(
                                    "text-xs uppercase tracking-wide text-slate-500"
                                )
                                ui.label(title_for[prev_slug]).classes(
                                    "text-lg font-semibold text-blue-700"
                                )
                        else:
                            ui.element("div").classes("flex-1")
                        if next_slug:
                            with ui.link(target=f"{base}/{next_slug}").classes(
                                btn_base + " text-right"
                            ):
                                ui.label(f"Next · {group_title} →").classes(
                                    "text-xs uppercase tracking-wide text-slate-500"
                                )
                                ui.label(title_for[next_slug]).classes(
                                    "text-lg font-semibold text-blue-700"
                                )
                        else:
                            ui.element("div").classes("flex-1")
            else:
                with ui.column().classes("gap-4"):
                    ui.icon("warning").classes("text-amber-500 text-4xl")
                    ui.label(f"Page not found: {section}/{page}").classes("text-lg text-slate-700")
                    ui.link(f"Back to {_get_section_title(section)}", f"/docs/{section}").classes(
                        "text-blue-600 hover:underline"
                    )

        # Right-side TOC. The aside itself is mounted here as a flex
        # sibling of the content column; the script that populates it
        # from prose headings lives in <body> via _toc_script_html().
        # Self-hides if <3 H2s. Hidden below lg breakpoint.
        ui.html(
            sanitize=False,
            content=(
                '<aside class="docs-toc w-56 shrink-0 px-4 py-6" id="docs-toc-aside">'
                '<p class="text-xs font-semibold uppercase tracking-wide '
                'text-slate-500 mb-3">On this page</p>'
                '<nav><ol id="docs-toc-list" class="space-y-1 text-sm"></ol></nav>'
                "</aside>"
            ),
        )


def _render_section_index_content(section: str):
    """Render the content of a section index page with the same sidebar as inner pages."""
    section_dir = DOCS_DIR / section

    with ui.element("div").classes("docs-layout"):
        # Same tree sidebar that inner pages get — keeps the section's nav chrome
        # consistent regardless of whether the reader is on the landing or a child page.
        _render_sidebar_nav(section, current_page=None)

        with ui.column().classes("docs-content p-6 max-w-4xl"):
            index_path = section_dir / "index.md"
            if index_path.exists():
                content = index_path.read_text()
                ui.markdown(
                    content,
                    extras=["fenced-code-blocks", "tables", "strike", "task_list"],
                ).classes("prose prose-slate max-w-none")
                return
            # Generate a section listing
            with ui.row().classes("items-center gap-3 mb-6"):
                ui.icon(_get_section_icon(section)).classes("text-blue-500 text-3xl")
                ui.label(_get_section_title(section)).classes("text-2xl font-bold text-slate-800")

            # List pages in section
            if section_dir.exists():
                pages = sorted(section_dir.glob("*.md"))
                for page_path in pages:
                    page_name = page_path.stem
                    if page_name == "index":
                        continue

                    try:
                        content = page_path.read_text()
                        title = _extract_title_from_markdown(content)
                        # Get first paragraph as description
                        lines = content.split("\n")
                        desc_lines = []
                        in_content = False
                        for line in lines:
                            if line.startswith("# "):
                                in_content = True
                                continue
                            if in_content and line.strip():
                                if line.startswith("#"):
                                    break
                                desc_lines.append(line.strip())
                                if len(desc_lines) >= 2:
                                    break
                        description = " ".join(desc_lines)[:200]
                    except OSError:
                        title = page_name.replace("-", " ").title()
                        description = ""

                    with (
                        ui.card()
                        .classes("w-full mb-3 cursor-pointer hover:shadow transition-shadow")
                        .on(
                            "click", lambda p=page_name, s=section: ui.navigate.to(f"/docs/{s}/{p}")
                        )
                    ):
                        with ui.card_section():
                            ui.label(title).classes("font-medium text-slate-800")
                            if description:
                                ui.label(description).classes(
                                    "text-sm text-slate-500 mt-1 line-clamp-2"
                                )
            else:
                ui.label(f"Section '{section}' not found.").classes("text-amber-600")


@ui.page("/docs/{section}")
def section_index(section: str):
    """Render a section index page."""
    # Strip .md extension if present (from markdown links)
    if section.endswith(".md"):
        section = section[:-3]

    # ``/docs/tutorial`` is the address of that section's index page.
    if moved := _moved(section) or _moved(f"{section}/index"):
        return moved

    # A topic folder's own address leads to its first page, so relative links resolve.
    if section not in KNOWN_SECTIONS and _listed_address(f"{section}/index"):
        return RedirectResponse(f"/docs/{section}/index")

    # If this isn't a known section, it might be a page name from a relative link
    # (e.g., clicked "01-first-test.md" from /docs/tutorial → /docs/01-first-test.md)
    # Try to find which section contains this page and render it
    if section not in KNOWN_SECTIONS:
        found_section = _find_page_section(section)
        if found_section:
            # Render the page content with proper layout
            _create_docs_layout(found_section, section)
            _render_doc_page_content(found_section, section)
            return

    _create_docs_layout(section)
    _render_section_index_content(section)


@ui.page("/docs/{section}/{page:path}")
def doc_page(section: str, page: str):
    """Render a documentation page.

    ``page`` is declared with the ``:path`` converter so nested
    URLs like ``/docs/reference/operator-ui/dashboard`` resolve.
    The slug ``operator-ui/dashboard`` then maps to
    ``<DOCS_DIR>/reference/operator-ui/dashboard.md``.
    """
    # Strip .md extension if present (from markdown links)
    if page.endswith(".md"):
        page = page[:-3]

    if moved := _moved(f"{section}/{page}"):
        return moved

    if _listed_address(f"{section}/{page}/index"):
        return RedirectResponse(f"/docs/{section}/{page}/index")

    _create_docs_layout(section, page)
    _render_doc_page_content(section, page)
