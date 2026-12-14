"""`schema:` in the mapping (ERP tables usually live under an owner schema)."""
import pytest
import yaml

from app.connectors.mapping import load_mapping
from app.connectors.sample_sql import SampleSqlConnector, make_readonly_engine
from app.core.errors import MappingError


def _mapping_with_schema(tmp_path, schema):
    data = yaml.safe_load(open("mapping/sample_mapping.yaml"))
    data["employees"]["schema"] = schema
    data["attendance"]["schema"] = schema
    p = tmp_path / "m.yaml"
    p.write_text(yaml.safe_dump(data))
    return str(p)


def test_schema_qualified_tables_work(tmp_path, sqlite_dump_path):
    m = load_mapping(_mapping_with_schema(tmp_path, "main"))  # sqlite's default schema is "main"
    assert m.employees.schema_name == "main"
    conn = SampleSqlConnector(make_readonly_engine(f"sqlite:///{sqlite_dump_path}"), m)
    assert conn.health().status == "ok"
    assert len(conn.list_employees()) == 3


def test_wrong_schema_reports_unavailable_not_crash(tmp_path, sqlite_dump_path):
    m = load_mapping(_mapping_with_schema(tmp_path, "nope"))
    conn = SampleSqlConnector(make_readonly_engine(f"sqlite:///{sqlite_dump_path}"), m)
    assert conn.health().status == "error"


def test_schema_is_validated_as_identifier(tmp_path):
    with pytest.raises(MappingError):
        load_mapping(_mapping_with_schema(tmp_path, "hr; DROP TABLE x"))
