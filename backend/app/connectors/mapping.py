"""Mapping file: translates the CLIENT's sample schema into canonical fields.

This is the only place that mentions client table/column names, and it lives in
a YAML file (not in code). Identifiers are validated against a strict pattern and
later checked against the real schema, so a typo cannot become SQL injection.
"""
import re
from typing import Dict, List, Optional

import yaml
from pydantic import BaseModel, field_validator

from app.core.errors import MappingError

_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")


def _check_ident(v: str) -> str:
    if not isinstance(v, str) or not _IDENT.match(v):
        raise ValueError(f"invalid SQL identifier: {v!r}")
    return v


class EmployeeColumns(BaseModel):
    employee_id: str
    name: Optional[str] = None
    department: Optional[str] = None
    active: Optional[str] = None

    @field_validator("*")
    @classmethod
    def _v(cls, v):
        return _check_ident(v) if v is not None else v


class DepartmentLookup(BaseModel):
    table: str
    schema_name: Optional[str] = None  # YAML key: `schema` (owner/schema that holds the table, e.g. an ERP's HR schema)
    key_column: str
    name_column: str
    employee_fk_column: str

    @field_validator("*")
    @classmethod
    def _v(cls, v):
        return _check_ident(v) if v is not None else v


class EmployeeMapping(BaseModel):
    table: str
    schema_name: Optional[str] = None
    columns: EmployeeColumns
    active_values: List[str] = ["1", "true", "active", "y", "yes"]
    department_lookup: Optional[DepartmentLookup] = None

    @field_validator("table", "schema_name")
    @classmethod
    def _t(cls, v):
        return _check_ident(v) if v is not None else v


class AttendanceColumns(BaseModel):
    employee_id: str
    date: str
    check_in: Optional[str] = None
    check_out: Optional[str] = None
    status: Optional[str] = None

    @field_validator("*")
    @classmethod
    def _v(cls, v):
        return _check_ident(v) if v is not None else v


class AttendanceMapping(BaseModel):
    table: str
    schema_name: Optional[str] = None
    columns: AttendanceColumns
    status_map: Dict[str, str] = {}
    max_rows: int = 500_000

    @field_validator("table", "schema_name")
    @classmethod
    def _t(cls, v):
        return _check_ident(v) if v is not None else v


class SampleMapping(BaseModel):
    employees: EmployeeMapping
    attendance: AttendanceMapping


def _rename_schema_keys(data):
    """YAML uses the natural key `schema`; pydantic BaseModel reserves that name, so it is stored as schema_name."""
    for block in (data.get("employees"), data.get("attendance"), (data.get("employees") or {}).get("department_lookup")):
        if isinstance(block, dict) and "schema" in block:
            block["schema_name"] = block.pop("schema")
    return data


def load_mapping(path: str) -> SampleMapping:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = _rename_schema_keys(yaml.safe_load(fh))
        return SampleMapping.model_validate(data)
    except FileNotFoundError as exc:
        raise MappingError(f"Mapping file not found: {path}") from exc
    except Exception as exc:  # pydantic / yaml errors
        raise MappingError(f"Invalid mapping file {path}: {exc}") from exc
