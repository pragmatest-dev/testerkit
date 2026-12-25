"""Windows refuses to replace or open a file while the other side has it: tried again there."""

import os
import sys

import pytest

from testerkit import _swap


def _refusing(times: int, then):
    left = [times]

    def call(*args):
        if left[0]:
            left[0] -= 1
            raise PermissionError(5, "Access is denied")
        return then(*args)

    return call


def test_on_windows_a_refused_replace_and_read_are_tried_again(tmp_path, monkeypatch):
    source, target = tmp_path / "new", tmp_path / "state.json"
    source.write_text("new")
    target.write_text("old")
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(os, "replace", _refusing(3, os.replace))
    _swap.replace_file(source, target)
    monkeypatch.setattr(type(target), "read_text", _refusing(3, type(target).read_text))
    assert _swap.read_swapped_text(target) == "new"


@pytest.mark.parametrize("platform", ["win32", "linux"])
def test_a_file_that_stays_refused_is_an_error(tmp_path, monkeypatch, platform):
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(_swap, "_GIVE_UP_AFTER", 0.0)
    monkeypatch.setattr(os, "replace", _refusing(1, os.replace))
    with pytest.raises(PermissionError):
        _swap.replace_file(tmp_path / "new", tmp_path / "old")
