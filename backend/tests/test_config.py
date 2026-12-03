import importlib

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import settings
from app.main import app


@pytest.mark.asyncio
async def test_config_endpoint():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/config")
    assert response.status_code == 200
    data = response.json()
    assert "whisper_models" in data
    assert "asr_backend" in data


@pytest.mark.asyncio
async def test_config_exposes_retention_hours():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        data = (await client.get("/api/config")).json()
    assert data["default_expiry_hours"] == settings.DEFAULT_EXPIRY_HOURS
    assert data["archive_expiry_hours"] == settings.ARCHIVE_EXPIRY_HOURS


@pytest.mark.asyncio
async def test_metrics_endpoint():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/metrics")
    assert response.status_code == 200
    assert "transcription_app_info" in response.text


def test_api_token_settings_defaults(monkeypatch):
    # Neutralize the repo .env so reload() sees only the shell environment,
    # otherwise a local developer .env with ENABLE_API_TOKENS=true leaks in.
    import dotenv

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **kw: None)
    from app import config as config_module

    for var in ("ENABLE_API_TOKENS", "API_TOKEN_MAX_PER_USER", "API_TOKEN_DEFAULT_EXPIRY_DAYS"):
        monkeypatch.delenv(var, raising=False)
    importlib.reload(config_module)
    assert config_module.settings.ENABLE_API_TOKENS is False
    assert config_module.settings.API_TOKEN_MAX_PER_USER == 10
    assert config_module.settings.API_TOKEN_DEFAULT_EXPIRY_DAYS == 90


def test_api_token_settings_from_env(monkeypatch):
    import dotenv

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **kw: None)
    from app import config as config_module

    monkeypatch.setenv("ENABLE_API_TOKENS", "true")
    monkeypatch.setenv("API_TOKEN_MAX_PER_USER", "5")
    monkeypatch.setenv("API_TOKEN_DEFAULT_EXPIRY_DAYS", "30")
    importlib.reload(config_module)
    assert config_module.settings.ENABLE_API_TOKENS is True
    assert config_module.settings.API_TOKEN_MAX_PER_USER == 5
    assert config_module.settings.API_TOKEN_DEFAULT_EXPIRY_DAYS == 30


@pytest.mark.parametrize("value", ["0", "-5", "366"])
def test_api_token_default_expiry_out_of_range_refuses_start(monkeypatch, value):
    import dotenv

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **kw: None)
    from app import config as config_module

    monkeypatch.setenv("API_TOKEN_DEFAULT_EXPIRY_DAYS", value)
    with pytest.raises(ValueError, match="API_TOKEN_DEFAULT_EXPIRY_DAYS must be between 1 and 365"):
        importlib.reload(config_module)
    monkeypatch.delenv("API_TOKEN_DEFAULT_EXPIRY_DAYS")
    importlib.reload(config_module)


@pytest.mark.parametrize("value", ["1", "365"])
def test_api_token_default_expiry_bounds_accepted(monkeypatch, value):
    import dotenv

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **kw: None)
    from app import config as config_module

    monkeypatch.setenv("API_TOKEN_DEFAULT_EXPIRY_DAYS", value)
    importlib.reload(config_module)
    assert config_module.settings.API_TOKEN_DEFAULT_EXPIRY_DAYS == int(value)
    monkeypatch.delenv("API_TOKEN_DEFAULT_EXPIRY_DAYS")
    importlib.reload(config_module)


def test_invitation_config_defaults(monkeypatch):
    import dotenv

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **kw: None)
    from app import config as config_module

    # Ensure env is clean, then reload settings
    for key in [
        "INVITATION_MODE",
        "ADMIN_EMAILS",
        "KEYCLOAK_ADMIN_URL",
        "KEYCLOAK_ADMIN_REALM",
        "KEYCLOAK_TARGET_REALM",
        "KEYCLOAK_ADMIN_CLIENT_ID",
        "KEYCLOAK_ADMIN_CLIENT_SECRET",
        "SMTP_HOST",
        "SMTP_PORT",
        "SMTP_USER",
        "SMTP_PASSWORD",
        "SMTP_FROM",
        "SMTP_STARTTLS",
        "APP_PUBLIC_URL",
        "INVITATION_EXPIRY_DAYS",
    ]:
        monkeypatch.delenv(key, raising=False)
    importlib.reload(config_module)
    s = config_module.settings
    assert s.INVITATION_MODE is False
    assert s.ADMIN_EMAILS == []
    assert s.KEYCLOAK_ADMIN_URL == ""
    assert s.KEYCLOAK_ADMIN_REALM == "master"
    assert s.KEYCLOAK_TARGET_REALM == ""
    assert s.KEYCLOAK_ADMIN_CLIENT_ID == "admin-cli"
    assert s.KEYCLOAK_ADMIN_CLIENT_SECRET == ""
    assert s.SMTP_HOST == ""
    assert s.SMTP_USER == ""
    assert s.SMTP_PASSWORD == ""
    assert s.SMTP_PORT == 587
    assert s.SMTP_FROM == ""
    assert s.SMTP_STARTTLS is True
    assert s.APP_PUBLIC_URL == ""
    assert s.INVITATION_EXPIRY_DAYS == 7


def test_admin_emails_lowercased_and_trimmed(monkeypatch):
    import dotenv

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **kw: None)
    from app import config as config_module

    monkeypatch.delenv("ADMIN_EMAILS", raising=False)
    monkeypatch.setenv("ADMIN_EMAILS", "Alice@Example.com, bob@example.com ")
    importlib.reload(config_module)
    s = config_module.settings
    assert s.ADMIN_EMAILS == ["alice@example.com", "bob@example.com"]


def _reload_with(monkeypatch, **env):
    import dotenv

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **kw: None)
    from app import config as config_module

    for var in ("ENABLE_SEAFILE", "SEAFILE_URL", "SEAFILE_NAME", "SEAFILE_TOKEN_KEY", "DEV_MODE"):
        monkeypatch.delenv(var, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    importlib.reload(config_module)
    return config_module


@pytest.fixture
def restore_config():
    yield
    import os

    from app import config as config_module

    for var in ("ENABLE_SEAFILE", "SEAFILE_URL", "SEAFILE_TOKEN_KEY"):
        os.environ.pop(var, None)

    importlib.reload(config_module)


def test_seafile_disabled_by_default(monkeypatch, restore_config):
    config_module = _reload_with(monkeypatch)
    assert config_module.settings.ENABLE_SEAFILE is False


def test_seafile_valid_settings(monkeypatch, restore_config):
    from cryptography.fernet import Fernet

    config_module = _reload_with(
        monkeypatch,
        ENABLE_SEAFILE="true",
        SEAFILE_URL="https://x.example/",
        SEAFILE_TOKEN_KEY=Fernet.generate_key().decode(),
        DEV_MODE="false",
    )
    assert config_module.settings.SEAFILE_URL == "https://x.example"


def test_seafile_http_url_refused_outside_dev_mode(monkeypatch, restore_config):
    from cryptography.fernet import Fernet

    env = {
        "ENABLE_SEAFILE": "true",
        "SEAFILE_URL": "http://x.example",
        "SEAFILE_TOKEN_KEY": Fernet.generate_key().decode(),
    }
    with pytest.raises(ValueError, match="SEAFILE_URL"):
        _reload_with(monkeypatch, DEV_MODE="false", **env)
    config_module = _reload_with(monkeypatch, DEV_MODE="true", **env)
    assert config_module.settings.SEAFILE_URL == "http://x.example"


@pytest.mark.parametrize("key", [None, "", "not-a-fernet-key"])
def test_seafile_bad_key_refuses_start(monkeypatch, restore_config, key):
    env = {"ENABLE_SEAFILE": "true", "SEAFILE_URL": "https://x.example", "DEV_MODE": "false"}
    if key is not None:
        env["SEAFILE_TOKEN_KEY"] = key
    with pytest.raises(ValueError, match="SEAFILE_TOKEN_KEY"):
        _reload_with(monkeypatch, **env)


@pytest.mark.parametrize("url", ["https://", "https:///seafile", "https://:443", "https://?x", "https://@"])
def test_seafile_url_without_host_refuses_start(monkeypatch, restore_config, url):
    from cryptography.fernet import Fernet

    env = {"ENABLE_SEAFILE": "true", "SEAFILE_URL": url, "SEAFILE_TOKEN_KEY": Fernet.generate_key().decode()}
    with pytest.raises(ValueError, match="SEAFILE_URL"):
        _reload_with(monkeypatch, DEV_MODE="true", **env)
