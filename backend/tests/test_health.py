"""Tests for FastAPI health endpoint and settings configuration."""

from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import SIMULATION_NOTICE, create_app


def test_health_reports_simulation_notice_and_defaults(monkeypatch) -> None:
    """Health endpoint returns ok and does not claim placeholder keys are configured."""
    get_settings.cache_clear()
    monkeypatch.setenv("HINDSIGHT_API_KEY", "your_hindsight_api_key_here")
    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-120b")

    app = create_app()
    client = TestClient(app)
    response = client.get("/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "disputeiq-backend"
    assert payload["groq_model"] == "openai/gpt-oss-120b"
    assert payload["hindsight_configured"] is False
    assert payload["groq_configured"] is False
    assert payload["simulation_notice"] == SIMULATION_NOTICE

    eval_resp = client.get("/api/evaluation")
    assert eval_resp.status_code == 200
    assert "available" in eval_resp.json()


def test_settings_cors_parsing() -> None:
    """Comma-separated CORS origins are parsed into a clean list."""
    settings = Settings(cors_origins="https://demo.vercel.app, http://localhost:5173 ")
    assert settings.cors_origin_list == [
        "https://demo.vercel.app",
        "http://localhost:5173",
    ]
