"""The editors' icons, drawn on a 16 by 16 grid."""

_PATHS = {
    "menu": '<path d="M2 4h12M2 8h12M2 12h12"/>',
    "x": '<path d="M3 3l10 10M13 3L3 13"/>',
    "down": '<path d="M4 6l4 4 4-4"/>',
    "up": '<path d="M4 10l4-4 4 4"/>',
    "grip": '<path d="M6 4h.01M10 4h.01M6 8h.01M10 8h.01M6 12h.01M10 12h.01"/>',
    "undo": '<path d="M3 6h7a3.5 3.5 0 0 1 0 7H6M3 6l3-3M3 6l3 3"/>',
    "redo": '<path d="M13 6H6a3.5 3.5 0 0 0 0 7h4M13 6l-3-3M13 6l-3 3"/>',
    "del": '<path d="M3 4h10M6 4V2.5h4V4M4.5 4l.5 9.5h6l.5-9.5"/>',
    "settings": '<path d="M2 4h6M12 4h2M2 12h2M8 12h6"/>'
    '<circle cx="10" cy="4" r="2"/><circle cx="6" cy="12" r="2"/>',
    "part": '<rect x="4" y="4" width="8" height="8" rx="1"/><path d="M6 4V2M10 4V2M6 14v-2'
    'M10 14v-2M4 6H2M4 10H2M14 6h-2M14 10h-2"/>',
    "fixture": '<circle cx="3" cy="4" r="1.4"/><circle cx="3" cy="12" r="1.4"/>'
    '<circle cx="13" cy="4" r="1.4"/><circle cx="13" cy="12" r="1.4"/>'
    '<path d="M4.4 4C9 4 7 12 11.6 12M4.4 12C9 12 7 4 11.6 4"/>',
    "station": '<path d="M2 13h12M3 13V8h4v5M9 13V4h4v9M4.5 10h1M10.5 6.5h1"/>',
    "instrument": '<path d="M2.5 2v11.5H14"/><path d="M2.5 5H8c3 0 3 3 3 8.5"/>',
    "asset": '<path d="M2 4h12v10H2zM2 7h12M5 2v3M11 2v3"/>',
    "sequence": '<path d="M2 3.5h7M5 8h9M5 12.5h9M2.5 3.5v9H5"/>',
    "test": '<path d="M2 3h12M2 13h12"/><path d="M2 9.5l3-2 2.5 2.2 3-4L14 8"/>',
    "action": '<path d="M9 2 4 9h3.6L7 14l5-7H8.4z"/>',
    "call": '<path d="M2 3.5h7M5 8h9M5 12.5h9M2.5 3.5v9H5"/>',
    "prompt": '<path d="M2 3h12v8H8.5L5 14v-3H2z"/>',
}


def icon_svg(name: str, size: int = 16) -> str:
    """The SVG of one icon. It is decoration: the button around it carries the name."""
    return (
        f'<svg class="tk-ic" width="{size}" height="{size}" viewBox="0 0 16 16" fill="none" '
        'stroke="currentColor" stroke-width="1.5" stroke-linecap="round" '
        f'stroke-linejoin="round" aria-hidden="true">{_PATHS[name]}</svg>'
    )
