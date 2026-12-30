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

import re


def expand_range(spec: str) -> list[str]:
    """The names that a text such as ``CH[1:4]`` stands for, for the message that refuses it.

    A file lists its pins and channels one by one; this only works out the list to write.

    Examples:
        >>> expand_range("1:4")
        ['1', '2', '3', '4']
        >>> expand_range("GPIO[0,2,4:6]")
        ['GPIO0', 'GPIO2', 'GPIO4', 'GPIO5', 'GPIO6']
        >>> expand_range("D[0]")  # A name stands for itself
        ['D[0]']
    """
    # prefix[range]: GPIO[0:7], CH[1:4], Dev1/ai[0:3]. One number in brackets is part of a
    # name, such as D[0] or DATA[12]: only ':' or ',' make a range.
    prefix_match = re.match(r"^([A-Za-z_][A-Za-z0-9_./]*)\[([^\[\]]*[:,][^\[\]]*)\]$", spec)
    if prefix_match:
        prefix = prefix_match.group(1)
        return [f"{prefix}{n}" for n in _expand_int_range(prefix_match.group(2))]

    # Numbers only: 1:4 or 1,3:5
    if re.match(r"^-?\d", spec) and ":" in spec and re.match(r"^[\d,:\s.\-eE]+$", spec):
        return [str(n) for n in _expand_int_range(spec)]

    return [spec]


def _expand_int_range(spec: str) -> list[int]:
    """Expand comma-separated ranges of integers.

    Uses inclusive ranges (SCPI-style):
    - "1:4" → [1, 2, 3, 4]
    - "1,3,5" → [1, 3, 5]
    - "1:3,5,7:9" → [1, 2, 3, 5, 7, 8, 9]

    Args:
        spec: Range specification string

    Returns:
        List of integers
    """
    result = []
    for part in spec.split(","):
        part = part.strip()
        if ":" in part:
            bounds = part.split(":")
            if len(bounds) == 2:
                # Simple range: 1:4 → 1, 2, 3, 4
                start, end = int(bounds[0]), int(bounds[1])
                step = 1 if start <= end else -1
                result.extend(range(start, end + step, step))
        else:
            result.append(int(part))
    return result
