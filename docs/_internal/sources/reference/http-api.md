# reference/http-api
Checked: 41a08a06
Code:
- scripts/generate_reference_docs.py
- src/testerkit/api/app.py
- src/testerkit/api/models.py
- src/testerkit/api/responses.py
- src/testerkit/api/prompts/routes.py
- src/testerkit/models/config_problem.py
Claims:
- whole numbers outside 64 bits sent as text: src/testerkit/data/_json_numbers.py, spell_non_finite; scripts/generate_reference_docs.py, _HTTP_CONVENTIONS; Y342
