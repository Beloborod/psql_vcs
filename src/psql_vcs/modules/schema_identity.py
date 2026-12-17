"""Canonical copies used only for comparing schema snapshots."""

import re
from copy import deepcopy
from operator import itemgetter

# Only accept the relation slot of a PostgreSQL-generated CREATE INDEX.
# In particular, never rewrite literals, expressions or predicates.
_INDEX = re.compile(
    r'^(CREATE (?:UNIQUE )?INDEX (?:"(?:[^"]|"")*"|[\w$]+) ON (?:ONLY )?)'
    r'public\.(?="|[\w$])'
)


def _normalize_schema(schema: dict) -> dict:
    result = deepcopy(schema)
    result["tables"] = dict(sorted(result["tables"].items()))
    for columns in result["tables"].values():
        for column in columns:
            column.pop("position", None)
        columns.sort(key=itemgetter("name"))
    for index in result["indexes"]:
        if index["table"].startswith("public."):
            index["definition"] = _INDEX.sub(r"\1", index["definition"])
    result["indexes"].sort(key=itemgetter("table", "name"))
    result["foreign_keys"].sort(key=itemgetter("constraint_name"))
    return result


def needs_replay(expected: dict, actual: dict) -> bool:
    """Detect lossy older snapshots, never infer pairs from sorted sets."""
    if expected["tables"] != actual["tables"]:
        return False
    for fk in expected["foreign_keys"]:
        columns = fk["columns"]
        if len(columns) != len(set(columns)):
            return True
    # Older versions collapsed whitespace and stripped public. even in
    # literals. Reproduce that transformation only to trigger verification.
    if expected["indexes"] != actual["indexes"]:
        legacy = deepcopy(actual["indexes"])
        for index in legacy:
            index["definition"] = " ".join(
                index["definition"].split()
            ).replace("public.", "")
        return legacy == expected["indexes"]
    return False
