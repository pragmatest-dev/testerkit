"""TesterKit ontology — concept graph for models, runtime entities, events.

Lightweight by design: importing this module does not read the YAML.
Call :func:`load_ontology` to parse and validate the bundled file.
"""

from __future__ import annotations

from importlib.resources import as_file, files

from testerkit.ontology.schema import (
    Category,
    Concept,
    IgnoredEntry,
    Ontology,
    Relationship,
    Slice,
    VerbKind,
)
from testerkit.store import read_yaml

__all__ = [
    "Category",
    "Concept",
    "IgnoredEntry",
    "Ontology",
    "Relationship",
    "Slice",
    "VerbKind",
    "load_ontology",
]


def load_ontology() -> Ontology:
    """Load and validate the bundled TesterKit ontology."""
    with as_file(files("testerkit.ontology").joinpath("testerkit.yaml")) as path:
        raw = read_yaml(path)
    return Ontology.model_validate(raw)
