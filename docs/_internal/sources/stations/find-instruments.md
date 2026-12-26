# stations/find-instruments
Checked: daebbc7a
Code:
- src/testerkit/cli/discover_cmd.py
- src/testerkit/cli/_common.py
- src/testerkit/instruments/discovery
- pyproject.toml
Decisions: Y59
Claims:
- "The scan doesn't say which": src/testerkit/instruments/discovery/_base.py, discover, discover_and_identify
- backends and packages: src/testerkit/instruments/discovery, discover_visa, discover_serial, discover_ni, discover_lxi
- the 2 seconds and *IDN?: src/testerkit/instruments/discovery/visa.py, get_info_visa
- the USB adapter's identity: src/testerkit/instruments/discovery/serial.py, get_info_serial
- "A test run never scans": no import of discover or discover_and_identify outside the CLI and MCP tools
Runs:
- discover, --visa, --no-identify against instruments simulated by pyvisa-sim, also outside a project
- no VISA library: "No instruments found", and PyVISA's message on the page
- LXI:: address: rejected by pyvisa.rname
