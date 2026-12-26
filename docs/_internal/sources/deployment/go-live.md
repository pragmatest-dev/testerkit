# deployment/go-live
Checked: f1fa48c8
Pages: a checklist; each line is proved on the page it links to
Claims:
- the rehearsal after the bench: profiles/rehearsals.md, "powers the real instruments and the real unit"
- "Without `data_dir`, it belongs to the user account": src/testerkit/data/data_dir.py, resolve_data_dir
- "doesn't check the format": src/testerkit/execution/identity.py, resolve_serial
Runs:
- testerkit runs --uut-serial-number: lists the unit's run
