# Data

Not carried over from the old log yet: search it for older `data` decisions.

**Y263 – Each run saves the configuration it used as one `run_config.yaml` in the files store:**
a flat map of project path to that file's text, exactly as written, holding only the files the run
used. No top-level key, no redaction, saved whatever the git state; the existing loaders read it back,
and the run's `config_hash` is computed from it. *Why (owner):* it may be the only record of what an
agent's or an unpushed run used, and "it should be the same as our config objects everywhere", with no
second format. Not built yet: #196.
