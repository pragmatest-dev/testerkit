# API

**Y279 – TesterKit's own names follow one page of rules, `docs/_internal/naming.md`,** and tests fail when
a name breaks them. It has the rule for each kind of name, the word list with the words no longer used,
and the exceptions with their reasons. Whoever needs a new name reads it first; a new kind of name needs
a new rule from the owner. Names that users give their phases, steps or parts are never checked.
*Why (owner):* "naming and consistency is so important to a good framework". Not built yet: #238.

**Y278 – Python uses the names of the saved data,** in queries and when it saves a run:
`list_recent(uut_serial_number="SN001")`, not `serial=`. The same holds for part, lot, station, profile,
sequence and `test_phase` (Y35). An old name is an error that gives the new one. Options of `pytest`
may stay shorter (Y36). *Why:* the name you see in a result is the name you filter by. Not built yet:
#229, #230, #236.
