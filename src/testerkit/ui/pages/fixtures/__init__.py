"""Fixtures UI pages."""

from testerkit.ui.pages.fixtures import editor  # noqa: F401
from testerkit.ui.pages.fixtures.detail import fixture_detail_page
from testerkit.ui.pages.fixtures.list import fixtures_page

__all__ = ["fixtures_page", "fixture_detail_page"]
