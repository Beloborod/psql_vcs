from copy import deepcopy

import pytest


def normalize(schema):
    from psql_vcs.modules.schema_identity import _normalize_schema

    return _normalize_schema(schema)


@pytest.fixture
def snapshot():
    return {
        "tables": {
            "public.t": [
                {"name": "b", "position": 1},
                {
                    "name": "a",
                    "position": 2,
                    "type": "integer",
                    "nullable": False,
                    "default": "1",
                },
            ]
        },
        "indexes": [
            {
                "name": "pk",
                "table": "public.t",
                "definition": "CREATE UNIQUE INDEX pk ON public.t "
                "USING btree (b, a)",
            },
            {
                "name": "i",
                "table": "public.t",
                "definition": "CREATE INDEX i ON public.t USING btree "
                "(a, b) WHERE s = 'public.  x'",
            },
        ],
        "foreign_keys": [
            {
                "constraint_name": "public.t.z",
                "columns": ["b", "a"],
                "ref_columns": ["x", "y"],
            },
            {"constraint_name": "public.t.f", "columns": ["a"]},
        ],
    }


def test_order(snapshot):
    original = deepcopy(snapshot)
    canonical = normalize(snapshot)
    assert original == snapshot
    assert canonical == normalize(canonical)
    for items in (
        snapshot["tables"]["public.t"],
        snapshot["indexes"],
        snapshot["foreign_keys"],
    ):
        items.reverse()
    snapshot["tables"]["public.t"][0]["position"] = 99
    snapshot["indexes"][0]["definition"] = snapshot["indexes"][0][
        "definition"
    ].replace("ON public.t", "ON t")
    assert canonical == normalize(snapshot)
    assert "public.  x" in canonical["indexes"][0]["definition"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("type", "bigint"),
        ("nullable", True),
        ("default", "2"),
    ],
)
def test_column_change(snapshot, field, value):
    before = normalize(snapshot)
    snapshot["tables"]["public.t"][1][field] = value
    assert before != normalize(snapshot)


def test_key_order(snapshot):
    before = normalize(snapshot)
    for key in ("columns", "ref_columns"):
        changed = deepcopy(snapshot)
        changed["foreign_keys"][0][key].reverse()
        assert before != normalize(changed)
    for i, pair in enumerate(("b, a", "a, b")):
        changed = deepcopy(snapshot)
        index = changed["indexes"][i]
        index["definition"] = index["definition"].replace(pair, pair[::-1])
        assert before != normalize(changed)


def test_diff_by_name(snapshot):
    from psql_vcs.modules.schema_identity import schema_diff

    actual = deepcopy(snapshot)
    actual["tables"]["public.t"].insert(0, {"name": "aa"})
    actual["tables"]["public.t"][2]["nullable"] = True
    diff = schema_diff(normalize(snapshot), normalize(actual))
    assert len(diff) == 2
    assert any("public.t.a.nullable" in line for line in diff)
    assert any("public.t.aa" in line for line in diff)
