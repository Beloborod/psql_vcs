"""Canonical copies used only for comparing schema snapshots."""

import re
from copy import deepcopy
from json import dumps
from operator import itemgetter
from pathlib import Path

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


def needs_replay(stored: dict, expected: dict, actual: dict) -> bool:
    """Detect lossy older snapshots, never infer pairs from sorted sets."""
    if expected["tables"] != actual["tables"]:
        return False
    if expected == actual:
        # Old snapshots stripped every "public.", even inside literals.
        # A changed literal can therefore match the damaged text exactly.
        for index in stored["indexes"]:
            definition = index["definition"]
            if "public." not in definition and "'" in definition:
                return True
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


def _redact(value):
    if isinstance(value, str) and re.search(
        r"(?i)://|password\s*=|passwd\s*=", value
    ):
        return "<redacted>"
    if isinstance(value, list):
        return [_redact(item) for item in value]
    if isinstance(value, dict):
        result = {key: _redact(item) for key, item in value.items()}
        if "default" in result and re.search(
            r"password|passwd|secret|token", value.get("name", ""), re.I
        ):
            result["default"] = "<redacted>"
        return result
    return value


def _objects(schema: dict) -> dict:
    objects = {}
    for table, columns in schema["tables"].items():
        for column in columns:
            objects["column", table, column["name"]] = column
    for index in schema["indexes"]:
        objects["index", index["table"], index["name"]] = index
    for fk in schema["foreign_keys"]:
        objects["fk", fk["constraint_name"]] = fk
    return objects


def schema_diff(expected: dict, actual: dict) -> list[str]:
    left, right = _objects(expected), _objects(actual)
    differences = []
    for key in sorted(left.keys() | right.keys()):
        path = key[0] + " " + ".".join(key[1:])
        if key not in left:
            differences.append(f"Unexpected {path}")
        elif key not in right:
            differences.append(f"Missing {path}")
        else:
            old, new = left[key], right[key]
            for field in sorted(old.keys() | new.keys()):
                if old.get(field, object()) != new.get(field, object()):
                    a = _redact(old).get(field, "<missing>")
                    b = _redact(new).get(field, "<missing>")
                    differences.append(
                        f"{path}.{field}: expected {a!r}, actual {b!r}"
                    )
    return differences


def mismatch(actual: dict, rows: list[dict], directory: Path | None) -> str:
    expected = None
    differences = []
    closest = "No saved migrations"
    for row in rows:
        candidate = row["schema"]
        diff = schema_diff(candidate, actual)
        if expected is None or len(diff) < len(differences):
            expected, differences = candidate, diff
            closest = f"Closest migration: step {row['step']} ({row['id']})"
    if directory is not None:
        try:
            directory.mkdir(parents=True, exist_ok=True)
            for key, data in (
                ("actual", actual),
                ("expected", expected),
                ("diff", differences),
            ):
                (directory / f"schema_{key}.json").write_text(
                    dumps(_redact(data), ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
        except OSError:
            closest += "\nUnable to write schema diagnostics"
    return "\n".join([closest, *differences])
