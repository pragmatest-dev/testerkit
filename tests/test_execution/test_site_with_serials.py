"""``--site`` never reads ``--uut-serial-numbers``, so giving both is refused."""

from __future__ import annotations

from typing import Any

import pytest

from testerkit.pytest_plugin.hooks import _refuse_site_with_serials


class _Config:
    def __init__(self, args: list[str], serial: str | None) -> None:
        self.invocation_params = type("Params", (), {"args": args})()
        self._options = {"--uut-serial-numbers": "SN1,SN2", "--uut-serial-number": serial}

    def getoption(self, name: str) -> Any:
        return self._options[name]


@pytest.mark.parametrize(
    ("args", "serial"),
    [
        (["--site=0", "--uut-serial-numbers", "SN1,SN2"], "UUT001"),
        (["--site=0", "--uut-serial-numbers=SN1,SN2"], "SN9"),
        (["--site=0"], None),  # from addopts, with no serial for this unit
        (["--site=0"], "  "),
    ],
)
def test_refused(args: list[str], serial: str | None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TESTERKIT_UUT_SERIAL_NUMBER", raising=False)
    with pytest.raises(pytest.UsageError, match="--uut-serial-number\\."):
        _refuse_site_with_serials(_Config(args, serial))


def test_addopts_serials_give_way_to_this_units_serial() -> None:
    _refuse_site_with_serials(_Config(["--site=0", "--uut-serial-number=SN1"], "SN1"))
