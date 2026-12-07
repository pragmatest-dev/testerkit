"""The instrument pages have no editor until the editor release (Y218 (93), (105))."""

from __future__ import annotations

import inspect
import re

from testerkit.ui.pages.instruments import detail, new
from testerkit.ui.pages.instruments import list as list_page


def test_there_is_no_instrument_edit_route() -> None:
    routes = re.findall(
        r'@ui\.page\("([^"]+)"', "".join(inspect.getsource(m) for m in (detail, list_page, new))
    )
    assert routes  # the library, a detail page and the creator remain
    assert not [r for r in routes if r.endswith("/edit")]


def test_the_detail_page_has_no_edit_button() -> None:
    assert "/edit" not in inspect.getsource(detail)


def test_a_created_instrument_lands_on_its_detail_page() -> None:
    assert 'ui.navigate.to(f"/instruments/{result.type}")' in inspect.getsource(new)
