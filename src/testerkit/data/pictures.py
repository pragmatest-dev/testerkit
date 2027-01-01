"""The pictures TesterKit shows: their types, told by their first bytes and never by a name.

A picture kept once per project takes its ending from its content, one ending for a type, so
that the ending is enough to serve it.
"""

from __future__ import annotations

from testerkit.api._mime import sniff_mime
from testerkit.data._catalog_keys import CONTENT_FOLDER

PICTURE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}
_ENDINGS = {mime: ending for ending, mime in PICTURE_TYPES.items()}

PICTURE_NAMES = "PNG, JPEG, GIF or WebP"


_PNG_START = 8  # the signature before the first chunk
_JPEG_SCAN, _JPEG_END = 0xDA, b"\xff\xd9"


def picture_ending(data: bytes) -> str | None:
    """The ending of the picture that *data* holds; ``None`` when it holds none of them, or
    one that is cut off."""
    return None if picture_is_cut_off(data) else _ENDINGS.get(sniff_mime(data[:64]))


def picture_is_cut_off(data: bytes) -> bool:
    """Whether *data* starts a PNG or JPEG picture and lacks its end."""
    ending = _ENDINGS.get(sniff_mime(data[:64]))
    if ending == ".png":
        return not _png_is_whole(data)
    return ending == ".jpg" and not _jpeg_is_whole(data)


def _png_is_whole(data: bytes) -> bool:
    """Whether the PNG *data* has its end chunk; a program's leftover bytes may follow it."""
    at = _PNG_START
    while at + 12 <= len(data):  # a chunk: its length, its name, its data, its checksum
        if data[at + 4 : at + 8] == b"IEND":
            return True
        at += 12 + int.from_bytes(data[at : at + 4], "big")
    return False


def _jpeg_is_whole(data: bytes) -> bool:
    """Whether the JPEG *data* has its end marker; a camera's own bytes may follow it.

    Looked for after the start of the picture's scan: a header before it can hold a small
    picture with an end marker of its own.
    """
    at = 2  # after the start marker
    while at + 4 <= len(data) and data[at] == 0xFF:
        marker = data[at + 1]
        if marker == _JPEG_SCAN:
            return data.find(_JPEG_END, at) >= 0
        if marker == 0xFF:  # a fill byte
            at += 1
        else:  # a segment, which says how long it is
            at += 2 + int.from_bytes(data[at + 2 : at + 4], "big")
    return False


def is_content_key(key: str) -> bool:
    """Whether the files store key *key* names a file kept once per project."""
    return key.startswith(f"{CONTENT_FOLDER}/")


def content_response(key: str) -> tuple[str, dict[str, str]]:
    """The media type and headers that serve the content file *key*.

    Only a picture is shown in the browser, as the type of its ending. Any other file there,
    such as one a newer version keeps, is only downloaded.
    """
    name = key.rsplit("/", 1)[-1]
    media_type = PICTURE_TYPES.get(name[name.rfind(".") :])
    headers = {"X-Content-Type-Options": "nosniff"}
    if media_type is None:
        headers["Content-Disposition"] = "attachment"
        return "application/octet-stream", headers
    return media_type, headers
