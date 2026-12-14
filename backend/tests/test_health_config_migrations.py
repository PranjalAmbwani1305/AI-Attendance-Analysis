import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect

from app.connectors.registry import build_data_source
from app.core.config import Settings
from app.db.models import Base
from app.main import create_app
from tests.conftest import make_settings


# ---- health -------------------------------------------------------------
def test_live_and_ready(client):
    assert client.get("/health/live").json() == {"status": "ok"}
    r = client.get("/health/ready")
    assert r.status_code == 200 and r.json()["checks"] == {"app_database": "ok", "data_source": "ok"}


def test_ready_ok_when_source_not_configured_but_503_when_source_errors(client, app):
    app.state.data_source = build_data_source(make_settings(sample_db_url=None))
    assert client.get("/health/ready").json()["checks"]["data_source"] == "not_configured"
    assert client.get("/health/ready").status_code == 200
    from app.connectors.sample_sql import SampleSqlConnector, make_readonly_engine
    from app.connectors.mapping import load_mapping
    app.state.data_source = SampleSqlConnector(make_readonly_engine("mysql+pymysql://u:p@127.0.0.1:1/x"),
                                               load_mapping("mapping/sample_mapping.yaml"))
    r = client.get("/health/ready")
    assert r.status_code == 503 and "127.0.0.1" not in r.text


def test_app_boots_without_any_data_source_configured():
    app = create_app(make_settings(sample_db_url=None))
    c = TestClient(app)
    assert c.get("/health/ready").status_code == 200
    from tests.conftest import seed_users
    seed_users(app)
    tok = c.post("/api/v1/auth/login", json={"username": "hr", "password": "Correct-Horse-9"}).json()["access_token"]
    r = c.get("/api/v1/attendance/overview", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "data_source_unavailable"


def test_live_mode_fails_safely_until_authorised():
    app = create_app(make_settings(data_source="live"))
    assert TestClient(app).get("/health/ready").json()["checks"]["data_source"] == "not_configured"


# ---- config -------------------------------------------------------------
GOOD_PROD = dict(app_env="production", secret_key="k" * 40, app_database_url="postgresql+psycopg2://u:p@h/db",
                 cors_origins=["https://app.example"], allowed_hosts=["api.example"])


def test_production_accepts_safe_config():
    assert Settings(**GOOD_PROD).is_production


@pytest.mark.parametrize("override", [
    {"secret_key": ""}, {"secret_key": "short"}, {"secret_key": "changeme"},
    {"cors_origins": ["*"]}, {"allowed_hosts": ["*"]}, {"app_database_url": "sqlite:///x.db"},
])
def test_production_rejects_unsafe_config(override):
    with pytest.raises(ValueError):
        Settings(**{**GOOD_PROD, **override})


def test_csv_env_lists_are_parsed(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "https://a.example, https://b.example")
    assert Settings(app_env="test").cors_origins == ["https://a.example", "https://b.example"]


# ---- migrations ----------------------------------------------------------
def _cfg(url):
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def test_migration_up_down_and_matches_models(tmp_path):
    url = f"sqlite:///{tmp_path/'m.db'}"
    command.upgrade(_cfg(url), "head")
    eng = create_engine(url)
    assert {"users", "audit_logs", "alembic_version"} <= set(inspect(eng).get_table_names())
    with eng.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": False}), Base.metadata)
    assert diff == [], f"models and migrations have drifted: {diff}"
    command.downgrade(_cfg(url), "base")
    assert {"users", "audit_logs"}.isdisjoint(inspect(create_engine(url)).get_table_names())


def test_create_admin_cli(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path/'c.db'}"
    command.upgrade(_cfg(url), "head")
    monkeypatch.setenv("APP_DATABASE_URL", url)
    monkeypatch.setenv("PULSE_ADMIN_PASSWORD", "Cli-Admin-Pass-1")
    from app.core.config import get_settings
    get_settings.cache_clear()
    from app import cli
    assert cli.main(["create-admin", "--username", "root_admin"]) == 0
    assert cli.main(["create-admin", "--username", "root_admin"]) == 1  # no duplicates
    monkeypatch.setenv("PULSE_ADMIN_PASSWORD", "weak")
    from app.core.errors import ValidationFailed
    with pytest.raises(ValidationFailed):
        cli.main(["create-admin", "--username", "other"])
    get_settings.cache_clear()
