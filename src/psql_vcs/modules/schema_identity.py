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
