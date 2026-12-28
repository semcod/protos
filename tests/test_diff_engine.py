"""
test_diff_engine.py – tests for the legacy bridge diff engine.
"""

import pytest
from scripts.legacy_bridge.normalizer import NormalizedField, normalize_json_schema, normalize_proto_ast
from scripts.legacy_bridge.diff_engine import diff_fields, DiffKind


def test_identical_schemas():
    legacy = [NormalizedField("id", "string", False, True, "json_schema", "string")]
    proto = [NormalizedField("id", "string", False, True, "proto", "string")]
    
    report = diff_fields(legacy, proto)
    assert report.readiness == 1.0
    assert len(report.entries) == 0


def test_missing_in_proto():
    legacy = [
        NormalizedField("id", "string", False, True, "json_schema", "string"),
        NormalizedField("age", "int", False, False, "json_schema", "integer")
    ]
    proto = [NormalizedField("id", "string", False, True, "proto", "string")]
    
    report = diff_fields(legacy, proto)
    assert report.readiness == 0.5
    assert len(report.entries) == 1
    assert report.entries[0].kind == DiffKind.MISSING_IN_PROTO
    assert report.entries[0].field_name == "age"


def test_type_mismatch():
    legacy = [NormalizedField("id", "string", False, True, "json_schema", "string")]
    proto = [NormalizedField("id", "int", False, True, "proto", "int32")]
    
    report = diff_fields(legacy, proto)
    assert report.readiness == 0.0
    assert len(report.entries) == 1
    assert report.entries[0].kind == DiffKind.TYPE_MISMATCH


def test_repeated_mismatch():
    legacy = [NormalizedField("tags", "string", True, True, "json_schema", "array")]
    proto = [NormalizedField("tags", "string", False, True, "proto", "string")]
    
    report = diff_fields(legacy, proto)
    assert report.readiness == 0.0
    assert len(report.entries) == 1
    assert report.entries[0].kind == DiffKind.REPEATED_MISMATCH


def test_normalize_json_schema():
    schema = {
        "properties": {
            "email": {"type": "string"},
            "age": {"type": "integer"}
        },
        "required": ["email"]
    }
    fields = normalize_json_schema(schema)
    assert len(fields) == 2
    
    email_f = next(f for f in fields if f.name == "email")
    assert email_f.norm_type == "string"
    assert email_f.required is True
    
    age_f = next(f for f in fields if f.name == "age")
    assert age_f.norm_type == "int"
    assert age_f.required is False


def test_unit_mismatch_ms_vs_s():
    legacy = [NormalizedField("timeout", "int", False, True, "json_schema", "integer", unit="ms")]
    proto = [NormalizedField("timeout", "int", False, True, "proto", "int64", unit="s")]

    report = diff_fields(legacy, proto)
    assert report.readiness == 0.0
    assert len(report.entries) == 1
    entry = report.entries[0]
    assert entry.kind == DiffKind.UNIT_MISMATCH
    assert entry.severity == "ERROR"
    assert entry.legacy_unit == "ms"
    assert entry.proto_unit == "s"


def test_unit_mismatch_explicit_vs_missing():
    legacy = [NormalizedField("timeout", "int", False, True, "json_schema", "integer", unit="ms")]
    proto = [NormalizedField("timeout", "int", False, True, "proto", "int64")]

    report = diff_fields(legacy, proto)
    assert report.readiness == 0.0
    assert len(report.entries) == 1
    assert report.entries[0].kind == DiffKind.UNIT_MISMATCH
    assert report.entries[0].legacy_unit == "ms"
    assert report.entries[0].proto_unit is None


def test_unit_match_and_blank_parity():
    legacy = [
        NormalizedField("timeout", "int", False, True, "json_schema", "integer", unit="ms"),
        NormalizedField("label", "string", False, False, "json_schema", "string", unit="   "),
    ]
    proto = [
        NormalizedField("timeout", "int", False, True, "proto", "int64", unit="ms"),
        NormalizedField("label", "string", False, False, "proto", "string", unit=None),
    ]

    report = diff_fields(legacy, proto)
    assert report.readiness == 1.0
    assert report.entries == []


def test_normalize_units_from_json_schema_and_proto_ast():
    legacy = normalize_json_schema({
        "properties": {
            "timeout": {"type": "integer", "unit": "ms"},
            "retry_delay": {"type": "integer", "x-unit": "s"},
            "note": {"type": "string", "unit": "  "},
            "latencies": {"type": "array", "items": {"type": "number", "unit": "ms"}},
        },
        "required": ["timeout"],
    })
    proto = normalize_proto_ast({
        "fields": [
            {"name": "timeout", "type": "int64", "unit": "s"},
            {"name": "retry_delay", "type": "int32", "x-unit": "s"},
            {"name": "note", "type": "string"},
            {"name": "latencies", "type": "double", "repeated": True, "unit": "ms"},
        ]
    })

    by_legacy = {f.name: f.unit for f in legacy}
    assert by_legacy == {"timeout": "ms", "retry_delay": "s", "note": None, "latencies": "ms"}
    by_proto = {f.name: f.unit for f in proto}
    assert by_proto == {"timeout": "s", "retry_delay": "s", "note": None, "latencies": "ms"}

    report = diff_fields(legacy, proto)
    assert [e.field_name for e in report.entries] == ["timeout"]
    assert report.entries[0].kind == DiffKind.UNIT_MISMATCH
    assert report.readiness == 0.75


def test_required_mismatch_true_vs_false():
    legacy = [NormalizedField("email", "string", False, True, "json_schema", "string")]
    proto = [NormalizedField("email", "string", False, False, "proto", "string")]

    report = diff_fields(legacy, proto)
    assert report.readiness == 0.0
    assert len(report.entries) == 1
    entry = report.entries[0]
    assert entry.kind == DiffKind.REQUIRED_MISMATCH
    assert entry.severity == "ERROR"
    assert entry.legacy_required is True
    assert entry.proto_required is False


def test_required_mismatch_false_vs_true():
    legacy = [NormalizedField("nickname", "string", False, False, "json_schema", "string")]
    proto = [NormalizedField("nickname", "string", False, True, "proto", "string")]

    report = diff_fields(legacy, proto)
    assert report.readiness == 0.0
    assert len(report.entries) == 1
    entry = report.entries[0]
    assert entry.kind == DiffKind.REQUIRED_MISMATCH
    assert entry.severity == "ERROR"
    assert entry.legacy_required is False
    assert entry.proto_required is True


def test_required_match_true_and_false():
    legacy = [
        NormalizedField("id", "string", False, True, "json_schema", "string"),
        NormalizedField("nickname", "string", False, False, "json_schema", "string"),
    ]
    proto = [
        NormalizedField("id", "string", False, True, "proto", "string"),
        NormalizedField("nickname", "string", False, False, "proto", "string"),
    ]

    report = diff_fields(legacy, proto)
    assert report.readiness == 1.0
    assert report.entries == []


def test_normalize_proto_ast_required_semantics_and_proto3_presence():
    legacy = normalize_json_schema({
        "properties": {
            "id": {"type": "string"},
            "email": {"type": "string"},
            "nickname": {"type": "string"},
            "note": {"type": "string"},
        },
        "required": ["id", "email"],
    })
    proto = normalize_proto_ast({
        "fields": [
            {"name": "id", "type": "string", "required": True},
            {"name": "email", "type": "string", "optional": True},
            {"name": "nickname", "type": "string", "required": False},
            {"name": "note", "type": "string"},
        ]
    })
    by_proto = {f.name: f.required for f in proto}
    assert by_proto == {"id": True, "email": False, "nickname": False, "note": None}

    default_report = diff_fields(legacy, proto)
    assert [e.field_name for e in default_report.entries] == ["email"]
    assert default_report.entries[0].kind == DiffKind.REQUIRED_MISMATCH
    assert default_report.entries[0].severity == "ERROR"
    assert default_report.readiness == 0.75

    # Make note required in legacy to test implicit proto3 presence warning
    legacy_with_req_note = normalize_json_schema({
        "properties": {
            "id": {"type": "string"},
            "note": {"type": "string"},
        },
        "required": ["id", "note"],
    })
    proto_subset = normalize_proto_ast({
        "fields": [
            {"name": "id", "type": "string", "required": True},
            {"name": "note", "type": "string"},
        ]
    })
    assert diff_fields(legacy_with_req_note, proto_subset).entries == []
    strict = diff_fields(legacy_with_req_note, proto_subset, check_proto3_presence=True)
    assert len(strict.entries) == 1
    assert strict.entries[0].kind == DiffKind.REQUIRED_MISMATCH
    assert strict.entries[0].field_name == "note"
    assert strict.entries[0].severity == "WARNING"
    assert strict.entries[0].legacy_required is True
    assert strict.entries[0].proto_required is None


def test_parse_proto_optional_label_flows_to_required_mismatch(tmp_path):
    from scripts.parse_proto import parse_proto

    proto_file = tmp_path / "user.proto"
    proto_file.write_text(
        'syntax = "proto3";\n'
        "message User {\n"
        "  optional string email = 1;\n"
        "  string id = 2;\n"
        "}\n",
        encoding="utf-8",
    )
    ast = parse_proto(str(proto_file))
    proto_fields = normalize_proto_ast(ast["messages"][0])
    by_name = {f.name: f.required for f in proto_fields}
    assert by_name == {"email": False, "id": None}

    legacy_fields = normalize_json_schema({
        "properties": {
            "email": {"type": "string"},
            "id": {"type": "string"},
        },
        "required": ["email", "id"],
    })
    report = diff_fields(legacy_fields, proto_fields)
    assert [e.field_name for e in report.entries] == ["email"]
    assert report.entries[0].kind == DiffKind.REQUIRED_MISMATCH
    assert report.entries[0].severity == "ERROR"
    assert report.readiness == 0.5
