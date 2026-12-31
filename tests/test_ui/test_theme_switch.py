"""The Device / Light / Dark switch, the last line of the sidebar (Y406).

The choice is read and applied by a script in the browser, which the suite does not run: these
read what the script says.
"""

from __future__ import annotations

import pytest
from nicegui import app, ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.ui.shared import layout, theme


@pytest.mark.asyncio
async def test_the_switch_is_the_last_line_of_the_sidebar() -> None:
    async with user_simulation(root=lambda: None) as user:
        ui.page("/own")(lambda: layout.create_layout("Bring-up"))
        html = (await user.http_client.get("/own")).text
        await user.open("/own")
        await user.open("/own")  # a second page adds nothing twice
        drawer = next(iter(user.find(kind=ui.left_drawer).elements))
        last = drawer.default_slot.children[-1]
        assert "testerkit-theme" in last.classes
        buttons = [e for e in last.descendants() if isinstance(e, ui.button)]
        assert [b.props["aria-label"] for b in buttons] == ["Device", "Light", "Dark"]
        assert [b.props["data-choice"] for b in buttons] == ["device", "light", "dark"]
        assert "localStorage" in html
        assert app.config.vue_config_script.count("window.tkTheme?.apply()") == 1


def test_the_page_starts_light_and_a_damaged_value_counts_as_none() -> None:
    script = theme._chosen_script()
    assert """if (["device", "light", "dark"].includes(saved)) chosen = saved;""" in script
    assert "let chosen = null;" in script
    assert "if (chosen) Quasar.Dark.set(" in script  # nothing saved: the page is left as it is
    assert "chosen || 'light'" in script


def test_the_choice_is_remembered_in_the_browser() -> None:
    script = theme._chosen_script()
    assert "const key = 'testerkit-theme';" in script
    assert "localStorage.getItem(key)" in script and "localStorage.setItem(key, choice)" in script


def test_a_saved_dark_is_on_the_body_before_the_page_is_drawn() -> None:
    script = theme._chosen_script()
    assert "new MutationObserver" in script and "classList.add('body--dark')" in script
    assert theme._APPLY.strip() == "window.tkTheme?.apply();"  # after NiceGUI's own setting


def test_device_follows_the_system() -> None:
    script = theme._chosen_script()
    assert "(prefers-color-scheme: dark)" in script
    assert "chosen === 'device' ? 'auto'" in script  # Quasar's, which follows later changes


def test_the_chosen_button_is_marked() -> None:
    css = (theme._STATIC / "global.css").read_text(encoding="utf-8")
    for choice in ("device", "light", "dark"):
        assert f'[data-tk-theme="{choice}"] .testerkit-theme > [data-choice="{choice}"]' in css
