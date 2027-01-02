"""Names that no longer exist anywhere in TesterKit, shared by the doc/skill/agent drift tests.

Only context-free names go here: a name that has no meaning in the product today, so a hit in
a docs page, a skill or an agent brief is always stale (removed or renamed since v0.6.0, per the
0.6 -> 0.7 handoff and CHANGELOG). A name that a page may legitimately cite while explaining
that it was retired (`part_id` in a fixture, `station_type`) does not belong in this list: the
YAML check rejects those in the context where they would be used.
"""

from __future__ import annotations

import re

# Keys, options and variables that were renamed. tests/test_naming.py looks for these in the code
# and the examples too.
RENAMED_NAMES: dict[str, re.Pattern[str]] = {
    "renamed key 'dimensions' (now 'condition_names')": re.compile(
        r"""`dimensions:?`|^\s*(?:# )?dimensions:|["']dimensions["']""", re.MULTILINE
    ),
    "renamed key 'connector_pin' (now 'connector_pins')": re.compile(r"\bconnector_pin\b"),
    "renamed duration setting (now ends in '_seconds')": re.compile(
        r"\b(?:settling_ms|sink_flush_interval|writer_flush_interval|checkpoint_cadence)\b"
        r"|\bpush_max_wait\b|(?:testerkit_retry\(|retry: \{)[^)}\n]*\bdelay\b"
    ),
    "renamed option or variable of a duration (now ends in seconds)": re.compile(
        r"--(?:live-[a-z-]*(?:-ms|-s)|live-keepalive-after|(?:channel|event)-flush-age)(?![\w-])"
        r"|testerkit (?:forward|connect)\b[^\n`]*--(?:timeout|interval)(?![\w-])"
        r"|\bTESTERKIT_(?:LIVE_[A-Z_]*_(?:MS|S)|FORWARD_[A-Z]*_FLUSH_AGE)(?![A-Z_])"
    ),
    "renamed read of context (now 'inputs' or 'outputs')": re.compile(
        r"\b(?:get_param|get_observation)\b|\b(?:context|ctx)\.(?:params|observations)\b"
    ),
    "renamed serial option (now '-serial-number')": re.compile(
        r"--(?:uut|fixture|station)-serials?(?![\w-])"
    ),
    "renamed station or fixture option (now '-definition')": re.compile(
        r"--(?:station|fixture)(?![\w-])|fixture check[^\n]*--part(?![\w-])"
    ),
    "renamed serial variable (now '_SERIAL_NUMBER')": re.compile(
        r"\bTESTERKIT_(?:UUT|FIXTURE)_SERIAL(?!_NUMBER)"
    ),
    "renamed command 'new-test' (now 'test new')": re.compile(r"(?<![\w-])new-test(?![\w-])"),
    "renamed command 'daemon' (now 'service')": re.compile(
        r"testerkit daemon\b|testerkit\" daemon\b"
    ),
    "renamed variable of the services (now '_SERVICE_')": re.compile(
        r"\bTESTERKIT_DAEMON_[A-Z_]+\b|\bTESTERKIT_RUN_ORPHAN_TIMEOUT(?![A-Z_])"
    ),
    "renamed result of validate (now 'passed' or 'failed')": re.compile(
        r"\.yaml (?:OK|FAIL)\b|Literal\[\"OK\", \"FAIL\"\]"
    ),
    "renamed 'metrics summary' (now 'metrics yield')": re.compile(
        r"\bmetrics[ /_]summary\b|testerkit_metrics\(action=\"summary\""
    ),
    "renamed policy of a phase (now 'require_…')": re.compile(
        r"\b(?:verify_limit_configured|unit_serial_recorded|required_inputs_recorded|files_committed"
        r"|all_steps_selected|fixture_serial_recorded|instruments_in_calibration"
        r"|measurements_linked_to_spec|bands_covered)\b"
    ),
    "removed 'context.get_limit' and as-written limits (now 'context.limits')": re.compile(
        r"\b(?:context|ctx)\.get_limit\b|\blimits\.for_characteristic\b|\bLimitsView\b"
    ),
    "removed command 'service restart' (now 'service stop')": re.compile(
        r"testerkit service restart\b"
    ),
    "renamed filter of events (now 'instrument_role')": re.compile(
        r"testerkit events\b[^\n`]*--role(?![\w-])"
        r"|\b(?:station|store|event_store)\.(?:events|on_event)\([^)]*(?<!\w)role="
    ),
    "renamed field of an instrument's identity (now 'serial_number')": re.compile(
        r"\bInstrumentInfo\([^)]*(?<!\w)serial="
    ),
    "renamed time of a channel (now 'last_updated_at')": re.compile(r"(?<!\w)last_updated\b"),
    "renamed field of the request of connect (now 'testerkit_version')": re.compile(
        r"\btk_version\b"
    ),
}

DEAD_NAMES: dict[str, re.Pattern[str]] = {
    **RENAMED_NAMES,
    # A page names the command by its bare word too. The HTTP reference has a key of that name.
    "renamed 'metrics summary' as a bare word (now 'yield')": re.compile(
        r"(?<!an object with )`summary(?: --[\w-]+)*`"
    ),
    "deleted 'testerkit refs' CLI": re.compile(r"testerkit refs\b"),
    "retired 'catalog/' folder (now instruments/)": re.compile(r"(?<![\w/])catalog/"),
    "removed model (fixtures use FixtureDefinition)": re.compile(r"\bFixtureConfig\b"),
    "removed model (now StationDefinition)": re.compile(r"\bStationConfig\b"),
    "removed model (sequences replaced sidecars)": re.compile(r"\bSidecarConfig\b"),
    "removed limit model": re.compile(r"\b(?:LimitLookupConfig|LimitStepConfig)\b"),
    "removed model (now InstrumentDefinition)": re.compile(r"\bInstrumentCatalogEntry\b"),
    "removed model (assets/ files, AssetFile)": re.compile(r"\bInstrumentAssetFile\b"),
    "removed condition-key model (condition names are free text)": re.compile(r"\bConditionKey\b"),
    "removed error (verify without a limit is decided by the phase)": re.compile(
        r"\bMissingLimitError\b"
    ),
    "removed LTTB decimation (now m4_table)": re.compile(r"\b(?:decimate_table|lttb_indices)\b"),
    "removed store function (part manifests are gone)": re.compile(
        r"\b(?:load|save)_manifest\b|\b(?:load|save)_station_type\b"
    ),
    "removed store function (assets are assets/ files)": re.compile(
        r"\b(?:get|list|load|save)_instrument_assets?\b"
    ),
    "renamed measurement field 'characteristic_id' (now 'characteristic')": re.compile(
        r"\bcharacteristic_id\b"
    ),
    "removed recorded field 'instrument_resource'": re.compile(r"\binstrument_resource\b"),
    "renamed key 'specs' (now 'bands')": re.compile(r"\bspecs\["),
    "removed station key 'supported_phases'": re.compile(r"\bsupported_phases\b"),
    "renamed 'testerkit dialogs' (now 'testerkit prompts')": re.compile(
        r"testerkit dialogs\b|\btesterkit_dialogs\b|/api/dialogs\b|"
        r"(?<![\w/])dialogs (?:list|answer)\b"
    ),
    "renamed switch of auto answers (now '--use-auto-answers')": re.compile(
        r"--auto-confirm\b|\bTESTERKIT_AUTO_CONFIRM\b|\bauto_confirm\b|\b[Aa]uto-confirm\b"
    ),
    "ending a run from a prompt is 'stop', not 'cancel'": re.compile(
        r"--cancel\b|\bPromptCancelledError\b|"
        r"\b[Cc]ancel(?:s|ed|led|ing|ling)? (?:a |the )?(?:question|prompt)"
    ),
    "renamed events and fields (now 'prompt.*')": re.compile(
        r"\bdialog\.(?:opened|responded|answer_offered)\b|\bdialog_(?:id|type)\b"
    ),
}


#: The lines of the upgrade guide that may say an old name: a table row, which has the new
#: one beside it, the sample output of ``validate``, and the variable that is no longer read.
_GUIDE_LINES_WITH_OLD_NAMES = ("|", "testerkit.yaml: dimensions:", "`TESTERKIT_AUTO_CONFIRM` is")


def without_guide_lines(text: str) -> str:
    """The upgrade guide with those lines left empty, so that line numbers stay."""
    return "\n".join(
        "" if line.startswith(_GUIDE_LINES_WITH_OLD_NAMES) else line for line in text.split("\n")
    )
