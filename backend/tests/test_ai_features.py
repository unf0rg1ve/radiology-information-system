from cryptography.fernet import Fernet

from app.api.ai import _minimize_clinical_text
from app.core.config import get_settings
from app.models.ai_provider import AIRequestLog
from app.services.ai_service import _decrypt_api_key, encrypt_api_key


def test_minimizer_removes_direct_identifiers_but_keeps_clinical_text():
    text = "Плевральный выпот справа. ИИН: 123456789012\nТелефон: +7 701 123 45 67\nEmail: patient@example.org"
    minimized = _minimize_clinical_text(text)

    assert "Плевральный выпот справа" in minimized
    assert "123456789012" not in minimized
    assert "+7 701" not in minimized
    assert "patient@example.org" not in minimized


def test_provider_api_key_is_encrypted(monkeypatch):
    monkeypatch.setattr(get_settings(), "AI_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
    encrypted = encrypt_api_key("unit-test-key")

    assert encrypted != "unit-test-key"
    assert _decrypt_api_key(encrypted) == "unit-test-key"


def test_ai_request_log_has_no_prompt_or_response_columns():
    columns = set(AIRequestLog.__table__.columns.keys())

    assert {"user_id", "module", "input_hash", "success", "created_at"}.issubset(columns)
    assert not {"prompt", "input_text", "response", "output_text"}.intersection(columns)
