"""Generic documentation page renderer."""

from pathlib import Path

from nicegui import ui
from starlette.responses import RedirectResponse

from testerkit.docs_tree import docs_dir, load_sidebar, moved_to
from testerkit.ui.pages.docs.heading_ids import render_docs_html
from testerkit.ui.pages.docs.sidebar import render_sidebar, topic_of, written_sidebar

DOCS_DIR = docs_dir()


def _listed_address(address: str) -> bool:
    """Whether *address* is a written page of the sidebar."""
    return address in load_sidebar().addresses() and (DOCS_DIR / f"{address}.md").is_file()


def _moved(address: str) -> RedirectResponse | None:
    """The way to the new page, for an old address whose file is gone."""
    new = moved_to(address)
    if not new or not (DOCS_DIR / f"{new}.md").is_file():
        return None
    if any((DOCS_DIR / f"{old}.md").is_file() for old in (address, f"{address}/index")):
        return None
    return RedirectResponse(f"/docs/{new}")


def _create_docs_layout(address: str):
    """Create docs layout with breadcrumb in header."""
    sidebar = written_sidebar(DOCS_DIR)
    topic = topic_of(sidebar, address)
    from testerkit.ui.shared.layout import create_sidebar, sidebar_button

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

    drawer = create_sidebar()

    # Header with breadcrumb
    with ui.header().classes("bg-white border-b border-slate-200 shadow-sm"):
        with ui.row().classes("gap-2 text-sm items-center"):
            sidebar_button(drawer)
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


class _DocsMarkdown(ui.markdown):
    """``ui.markdown`` whose headings get GitHub-style ids (the ids the site and GitHub use).

    The ids power anchor links and the right-side TOC.
    """

    def _handle_content_change(self, content: str) -> None:
        html = render_docs_html(content)
        if self._props.get("innerHTML") != html:
            self._props["innerHTML"] = html


def _render_doc_page_content(address: str):
    """Render the content of a documentation page (without layout)."""

    with ui.element("div").classes("docs-layout"):
        # Sidebar navigation (sticky)
        render_sidebar(DOCS_DIR, address)

        # Main content (scrolls with window). Reference pages get a wider
        # container (max-w-5xl) so the heavy field/type/default tables
        # stop squashing. Other sections keep max-w-4xl for comfortable
        # body-text reading.
        content_width = "max-w-5xl" if address.startswith("reference/") else "max-w-4xl"
        with ui.column().classes(f"docs-content p-6 {content_width}"):
            if _listed_address(address):
                content = (DOCS_DIR / f"{address}.md").read_text()
                _DocsMarkdown(content).classes("prose prose-slate max-w-none")

                # Edit-on-GitHub footer. Links to the source on main.
                # Source path is relative to the repo root.
                github_url = (
                    f"https://github.com/pragmatest-dev/testerkit/blob/main/docs/{address}.md"
                )
                with ui.row().classes("mt-8 text-sm text-slate-500"):
                    ui.link("Edit this page on GitHub →", target=github_url, new_tab=True).classes(
                        "text-slate-500 hover:text-slate-800 hover:underline no-underline"
                    )

                # Next/prev navigation — prominent button cards so the next step is
                # the obvious continuation, not a footnote.
                # Previous and next stay inside the topic.
                topic = topic_of(written_sidebar(DOCS_DIR), address)
                assert topic is not None  # a listed page is in one
                title_for = {e.address: e.title for e in topic.walk() if e.address}
                ordered = list(title_for)
                idx = ordered.index(address)
                prev_slug = ordered[idx - 1] if idx > 0 else None
                next_slug = ordered[idx + 1] if idx < len(ordered) - 1 else None

                btn_base = (
                    "block flex-1 p-4 border rounded-lg "
                    "bg-white border-slate-200 hover:border-blue-500 hover:shadow-md "
                    "transition no-underline"
                )
                with ui.row().classes("mt-8 pt-8 border-t border-slate-200 gap-4 w-full"):
                    if prev_slug:
                        with ui.link(target=f"/docs/{prev_slug}").classes(btn_base + " text-left"):
                            ui.label(f"← Previous · {topic.title}").classes(
                                "text-xs uppercase tracking-wide text-slate-500"
                            )
                            ui.label(title_for[prev_slug]).classes(
                                "text-lg font-semibold text-blue-700"
                            )
                    else:
                        ui.element("div").classes("flex-1")
                    if next_slug:
                        with ui.link(target=f"/docs/{next_slug}").classes(btn_base + " text-right"):
                            ui.label(f"Next · {topic.title} →").classes(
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
                    ui.label(f"Page not found: {address}").classes("text-lg text-slate-700")
                    ui.link("Back to the overview", "/docs").classes(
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


@ui.page("/docs")
def docs_index():
    """``/docs`` leads to the overview, the first page of the sidebar."""
    return RedirectResponse(f"/docs/{load_sidebar().addresses()[0]}")


@ui.page("/docs/{section}")
def section_index(section: str):
    """A topic folder's own address leads to its first page, so relative links resolve."""
    section = section.removesuffix(".md")
    if moved := _moved(section):
        return moved
    for address in load_sidebar().addresses():
        if address.startswith(f"{section}/") and _listed_address(address):
            return RedirectResponse(f"/docs/{address}")
    _create_docs_layout(section)
    _render_doc_page_content(section)


@ui.page("/docs/{section}/{page:path}")
def doc_page(section: str, page: str):
    """Render a documentation page.

    ``page`` is declared with the ``:path`` converter so nested
    URLs like ``/docs/get-started/tutorial/part`` resolve.
    """
    # Strip .md extension if present (from markdown links)
    address = f"{section}/{page}".removesuffix(".md")

    if moved := _moved(address):
        return moved

    if _listed_address(f"{address}/index"):
        return RedirectResponse(f"/docs/{address}/index")

    _create_docs_layout(address)
    _render_doc_page_content(address)
