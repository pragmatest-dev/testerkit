# reference/python-types
Checked: 644d438b
Code:
- src/testerkit/__init__.py
- src/testerkit/models/test_config.py
- src/testerkit/data/models.py
- src/testerkit/instruments/mocks.py
- src/testerkit/expand.py
- src/testerkit/utils/generators.py
Claims:
- "A low above high is accepted": src/testerkit/models/test_config.py, Limit (seen in a run)
- "For anything that is not a number, and for NaN, it is False": src/testerkit/models/test_config.py, Limit.__contains__
- "Lists of different lengths are not refused": src/testerkit/data/models.py, XYData (seen in a run)
- Mock replies: src/testerkit/instruments/mocks.py, Mock, _make_mock_method
- generator rules: src/testerkit/utils/generators.py, linear, logarithmic, repeat
