"""Range expansion utilities for pins and channels.

Supports SCPI-style inclusive ranges (hardware industry standard):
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


def expand_range(spec: str | list | int) -> list[str]:
    """Expand a range specification to a list of string items.

    Handles three input types:
    1. List: Pass through, converting items to strings
    2. String with prefix[range]: Expand prefix to each number (GPIO[0:2] → GPIO0, GPIO1, GPIO2)
    3. String with numeric range: Expand numbers (1:4 → 1, 2, 3, 4)
    4. Single value: Return as single-item list

    Args:
        spec: Range string, list of items, or single value

    Returns:
        List of expanded items as strings

    Examples:
        >>> expand_range("1:4")
        ['1', '2', '3', '4']
        >>> expand_range("GPIO[0:2]")
        ['GPIO0', 'GPIO1', 'GPIO2']
        >>> expand_range("GPIO[0,2,4:6]")
        ['GPIO0', 'GPIO2', 'GPIO4', 'GPIO5', 'GPIO6']
        >>> expand_range(["A", "B"])  # List pass-through
        ['A', 'B']
        >>> expand_range("TP_VOUT")  # Single item
        ['TP_VOUT']
        >>> expand_range(1)  # Single int
        ['1']
    """
    # List: pass through with string conversion
    if isinstance(spec, list):
        return [str(item) for item in spec]

    # Single int/float: convert to string list
    if isinstance(spec, (int, float)):
        return [str(spec)]

    # Must be string from here
    if not isinstance(spec, str):
        return [str(spec)]

    # Check for prefix[range] pattern: GPIO[0:7], CH[1:4], ai[0:15]
    prefix_match = re.match(r"^([A-Za-z_][A-Za-z0-9_.]*)\[(.+)\]$", spec)
    if prefix_match:
        prefix = prefix_match.group(1)
        range_part = prefix_match.group(2)
        numbers = _expand_int_range(range_part)
        return [f"{prefix}{n}" for n in numbers]

    # Pure numeric range with optional step: 1:4 or 1:10:2 or 1,3:5
    # Must start with digit or negative sign
    if re.match(r"^-?[\d]", spec) and ":" in spec:
        # Check if this looks like a numeric range (no letters except 'e' for scientific notation)
        if re.match(r"^[\d,:\s.\-eE]+$", spec):
            numbers = _expand_int_range(spec)
            return [str(n) for n in numbers]

    # Comma-separated without colons: 1,3,5
    if "," in spec and ":" not in spec and re.match(r"^[\d,\s.\-]+$", spec):
        numbers = _expand_int_range(spec)
        return [str(n) for n in numbers]

    # Single item (no range pattern detected)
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
