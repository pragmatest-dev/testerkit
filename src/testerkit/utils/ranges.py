"""Ranges written as text in pins and channels, which are refused: this works out the list.

SCPI-style inclusive ranges:
- "1:4" → [1, 2, 3, 4] (inclusive, unlike Python)
- "GPIO[0:7]" → ["GPIO0", "GPIO1", ..., "GPIO7"]
- "1,3:5,8" → [1, 3, 4, 5, 8] (non-contiguous)
- "GPIO[0,2,4:6]" → ["GPIO0", "GPIO2", "GPIO4", "GPIO5", "GPIO6"]

Prior Art:
- SCPI (IEEE 488.2): (@1:4) → 1,2,3,4 (inclusive)
- Verilog/VHDL: [7:0] → 8-bit bus (inclusive)
- NI DAQmx: ai0:3 → 4 channels (inclusive)
- Python slice: [0:4] → 0,1,2,3 (exclusive - different!)
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from itertools import islice

# The most names a message lists in full: the eight lines of a digital port.
_LISTED_IN_FULL = 8


@dataclass(frozen=True)
class Names:
    """One name, or numbered names such as CH1 to CH64, which are built only when asked for."""

    prefix: str
    numbers: range | None = None
    width: int = 0

    @property
    def count(self) -> int:
        # len() of a range fails above sys.maxsize.
        return 1 if self.numbers is None else abs(self.numbers[-1] - self.numbers[0]) + 1

    def name(self, index: int) -> str:
        if self.numbers is None:
            return self.prefix
        return f"{self.prefix}{self.numbers[index]:0{self.width}d}"


def written_list(names: list[Names]) -> str:
    """The list to write, as a message shows it. A long one shows its first two names and its
    last, and is never built.
    """
    every = (run.name(i) for run in names for i in range(run.count))
    if sum(run.count for run in names) <= _LISTED_IN_FULL:
        shown = [json.dumps(name) for name in every]
    else:
        first_two = [json.dumps(name) for name in islice(every, 2)]
        shown = [*first_two, "...", json.dumps(names[-1].name(-1))]
    return f"[{', '.join(shown)}]"


def names_in(spec: str) -> list[Names]:
    """The names that a text such as ``CH[1:4]`` stands for, for the message that refuses it.

    A file lists its pins and channels one by one; this only works out the list to write.

    Examples:
        >>> written_list(names_in("GPIO[0,2,4:6]"))
        '["GPIO0", "GPIO2", "GPIO4", "GPIO5", "GPIO6"]'
        >>> written_list(names_in("1:100000"))
        '["1", "2", ..., "100000"]'
        >>> names_in("D[0]") == [Names("D[0]")]  # A name stands for itself
        True
    """
    # prefix[range]: GPIO[0:7], CH[1:4], Dev1/ai[0:3]. One number in brackets is part of a
    # name, such as D[0] or DATA[12]: only ':' or ',' make a range.
    prefix_match = re.match(r"^([A-Za-z_][A-Za-z0-9_./]*)\[([^\[\]]*[:,][^\[\]]*)\]$", spec)
    if prefix_match:
        prefix = prefix_match.group(1)
        return [Names(prefix, numbers) for numbers in _int_ranges(prefix_match.group(2))]

    # Numbers only: 1:4 or 1,3:5
    if re.match(r"^-?\d", spec) and ":" in spec and re.match(r"^[\d,:\s.\-eE]+$", spec):
        return [Names("", numbers) for numbers in _int_ranges(spec)]

    return [Names(spec)]


# The whole text is one range, so an address or a list such as (@101:103,105) is left alone.
# The same letters before both numbers: CH1-CH4, CH1..CH4, CH1:CH4. J1-4 and 1-4 are names.
_BOTH_ENDS = re.compile(r"^((?:[A-Za-z_][A-Za-z0-9_./]*)?[A-Za-z])(\d+)\s*(?:-|\.\.|:)\s*\1(\d+)$")
# A colon between two numbers: CH1:4, Dev1/ai0:3. NI's Dev1/port0/line0:7 can be one name.
_COLON = re.compile(r"^([A-Za-z_](?:[A-Za-z0-9_./-]*[A-Za-z_/-])?)(\d+):(\d+)$")


def names_like_a_range(name: str) -> str | None:
    """The list to write instead of *name*, when it looks like a range but is read as one
    name (Y385); ``None`` for any other name. A long list shows its first two names and its
    last, and is never built.

    Examples:
        >>> names_like_a_range("CH1-CH3")
        '["CH1", "CH2", "CH3"]'
        >>> names_like_a_range("x1:100000")
        '["x1", "x2", ..., "x100000"]'
        >>> names_like_a_range("J1-4") is None
        True
    """
    found = _BOTH_ENDS.match(name) or _COLON.match(name)
    if found is None:
        return None
    prefix, first, last = found.groups()
    width = len(first) if first.startswith("0") else 0
    start, end = int(first), int(last)
    if start == end:
        return None
    step = 1 if end > start else -1
    return written_list([Names(prefix, range(start, end + step, step), width)])


def _int_ranges(spec: str) -> list[range]:
    """The comma-separated numbers and inclusive ranges of *spec*: "1:3,5" is 1 to 3, then 5."""
    result = []
    for part in spec.split(","):
        bounds = part.strip().split(":")
        if len(bounds) > 2:
            continue
        start, end = int(bounds[0]), int(bounds[-1])
        step = 1 if start <= end else -1
        result.append(range(start, end + step, step))
    return result
