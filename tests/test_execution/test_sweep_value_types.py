"""A swept value of another type than the param's default is refused like a param's value."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.config_errors import ConfigError
from testerkit.execution.sequence import check_calls, sequence_loop
from testerkit.store import load_sequence

_CALLED = "params: {vin: 12.0, mode: fast}\nsteps: [{name: ask, prompt: {message: hi}}]\n"
_SAID = "`vin` is 'abc' (text), but the interface default 12.0 makes it a number"


def _sequence(root: Path, text: str):
    folder = root / "sequences"
    folder.mkdir()
    (folder / "called.yaml").write_text(_CALLED)
    (folder / "seq.yaml").write_text(text)
    return load_sequence(folder / "seq.yaml"), folder / "seq.yaml"


def test_the_sequence_loop(tmp_path: Path) -> None:
    sequence, file = _sequence(
        tmp_path, "params: {vin: 12.0}\nsweeps: [{vin: [5, abc]}]\n" + _CALLED.split("\n")[1]
    )
    with pytest.raises(ConfigError) as refused:
        sequence_loop(sequence, file)
    assert (refused.value.field, refused.value.problem) == ("sweeps.vin", _SAID)


def test_the_sweeps_of_a_call(tmp_path: Path) -> None:
    sequence, file = _sequence(
        tmp_path, "steps: [{name: one, sequence: called, sweeps: [{vin: [abc]}]}]\n"
    )
    with pytest.raises(ConfigError) as refused:
        check_calls(sequence, file)
    assert refused.value.problem == f"step 'one': {_SAID}"


def test_numbers_and_ranges_pass(tmp_path: Path) -> None:
    sequence, file = _sequence(
        tmp_path,
        "params: {vin: 12.0}\nsweeps: [{vin: {linear: {start: 1, stop: 3, count: 3}}}]\n"
        "steps: [{name: one, sequence: called, sweeps: [{vin: [5, {param: vin}]}]}]\n",
    )
    check_calls(sequence, file)
    assert sequence_loop(sequence, file)
