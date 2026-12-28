"""What a value looks like when it is saved."""

from __future__ import annotations

import sys

import pytest

from testerkit.data._json_safe import json_safe


def test_a_numpy_scalar_is_saved_as_the_number_it_stands_for():
    np = pytest.importorskip("numpy")
    saved = json_safe(list(np.arange(5, 14, 7)))
    assert saved == [5, 12]
    assert [type(v) for v in saved] == [int, int]
    assert json_safe(np.bool_(True)) is True
    assert json_safe({"a": np.float32(0.5), "b": np.uint8(3)}) == {"a": 0.5, "b": 3}


def test_a_numpy_value_without_a_plain_form_stays_text():
    np = pytest.importorskip("numpy")
    for value in (np.complex64(1j), np.timedelta64(5, "ns"), np.datetime64(5, "ps")):
        assert json_safe(value) == repr(value)


def test_saving_a_value_does_not_import_numpy(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delitem(sys.modules, "numpy", raising=False)
    json_safe(object())
    assert "numpy" not in sys.modules
