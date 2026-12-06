"""The label of one channel stream: its name, then its wiring (Y218 (55)(3))."""

from __future__ import annotations

from testerkit.ui.shared.components import channel_stream_label


def test_a_pin_names_the_stream() -> None:
    assert channel_stream_label("v_sense", "dmm", "ch1", "TP1") == "v_sense · TP1"


def test_no_pin_names_the_instrument_channel() -> None:
    assert channel_stream_label("v_sense", "dmm", "ch1", None) == "v_sense · dmm:ch1"


def test_a_role_alone_names_the_role() -> None:
    assert channel_stream_label("v_sense", "dmm", None, None) == "v_sense · dmm"


def test_no_wiring_is_the_bare_name() -> None:
    assert channel_stream_label("v_sense", "", None, None) == "v_sense"
