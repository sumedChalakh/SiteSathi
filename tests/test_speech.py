"""Mocked unit and API tests for Stage 4 Sarvam STT/TTS, retries, and browser fallback."""

import asyncio
import base64
import json
from pathlib import Path

from fastapi.testclient import TestClient
import httpx

from app.config import Settings, get_settings, has_sarvam_api_key
from app.main import create_app
from app.speech import (
    MAX_AUDIO_BYTES,
    SarvamFallbackError,
    normalize_upload_content_type,
    synthesize_with_sarvam,
    transcribe_with_sarvam,
)


def _sarvam_settings(tmp_path: Path, key: str | None = "test-sarvam-key", provider: str = "sarvam") -> Settings:
    return Settings(
        gemini_api_key=None,
        gemini_model="gemini-3.1-flash-lite",
        gemini_timeout_seconds=25.0,
        system_prompt_path=get_settings().system_prompt_path,
        db_path=tmp_path / "speech.db",
        sarvam_api_key=key,
        speech_provider="sarvam" if provider == "sarvam" else "browser",
        sarvam_stt_model="saaras:v4",
        sarvam_tts_model="bulbul:v4-flash",
        sarvam_timeout_seconds=5.0,
        sarvam_max_audio_seconds=28,
    )


def test_speech_config_endpoint_hides_keys(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("SPEECH_PROVIDER", "browser")
    monkeypatch.setenv("SARVAM_API_KEY", "")
    app = create_app(db_path=tmp_path / "cfg.db")
    client = TestClient(app)

    resp = client.get("/api/speech/config")
    assert resp.status_code == 200
    assert resp.json() == {
        "speech_provider": "browser",
        "sarvam_available": False,
        "max_audio_seconds": 28,
    }


def test_speech_config_sarvam_active_missing_key_and_invalid_provider(monkeypatch, tmp_path: Path) -> None:
    # 1) SPEECH_PROVIDER=sarvam with valid configured key
    monkeypatch.setenv("SPEECH_PROVIDER", "sarvam")
    monkeypatch.setenv("SARVAM_API_KEY", "dummy-sarvam-secret")
    assert has_sarvam_api_key() is True

    app = create_app(db_path=tmp_path / "cfg_sarvam.db")
    client = TestClient(app)
    resp = client.get("/api/speech/config")
    assert resp.status_code == 200
    assert resp.json() == {
        "speech_provider": "sarvam",
        "sarvam_available": True,
        "max_audio_seconds": 28,
    }
    assert "dummy-sarvam-secret" not in resp.text

    # 2) SPEECH_PROVIDER=sarvam with missing key reports sarvam_available=False
    monkeypatch.setenv("SARVAM_API_KEY", "")
    assert has_sarvam_api_key() is False
    resp_missing = client.get("/api/speech/config")
    assert resp_missing.status_code == 200
    assert resp_missing.json() == {
        "speech_provider": "sarvam",
        "sarvam_available": False,
        "max_audio_seconds": 28,
    }

    # 3) Invalid SPEECH_PROVIDER safely falls back to browser
    monkeypatch.setenv("SPEECH_PROVIDER", "unknown_provider")
    monkeypatch.setenv("SARVAM_API_KEY", "dummy-sarvam-secret")
    resp_invalid = client.get("/api/speech/config")
    assert resp_invalid.status_code == 200
    assert resp_invalid.json() == {
        "speech_provider": "browser",
        "sarvam_available": False,
        "max_audio_seconds": 28,
    }


def test_provider_selection_for_stt_and_tts_endpoints(monkeypatch, tmp_path: Path) -> None:
    async def fake_stt(audio_bytes, filename, content_type, language_code, settings):
        return await transcribe_with_sarvam(
            audio_bytes,
            filename,
            content_type,
            language_code,
            settings,
            client=httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda _req: httpx.Response(
                        200,
                        json={"transcript": "80 bags cement", "language_code": language_code},
                    )
                )
            ),
        )

    async def fake_tts(text, language_code, settings):
        encoded = base64.b64encode(b"ID3-mp3").decode("ascii")
        return await synthesize_with_sarvam(
            text,
            language_code,
            settings,
            client=httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda _req: httpx.Response(200, json={"audios": [encoded]})
                )
            ),
        )

    app = create_app(db_path=tmp_path / "provider_select.db", stt_fn=fake_stt, tts_fn=fake_tts)
    client = TestClient(app)

    # Browser mode falls back without calling Sarvam
    monkeypatch.setenv("SPEECH_PROVIDER", "browser")
    monkeypatch.setenv("SARVAM_API_KEY", "dummy-sarvam-secret")
    stt_browser = client.post(
        "/api/stt",
        files={"file": ("clip.webm", b"audio", "audio/webm")},
        data={"language_code": "hi-IN"},
    )
    assert stt_browser.status_code == 200
    assert stt_browser.json()["provider"] == "browser"
    assert stt_browser.json()["fallback_to_browser"] is True

    tts_browser = client.post("/api/tts", json={"text": "Namaste", "language_code": "hi-IN"})
    assert tts_browser.status_code == 503
    assert tts_browser.json()["fallback_to_browser"] is True

    # Sarvam mode with configured key uses Sarvam STT & TTS
    monkeypatch.setenv("SPEECH_PROVIDER", "sarvam")
    stt_sarvam = client.post(
        "/api/stt",
        files={"file": ("clip.webm", b"audio", "audio/webm")},
        data={"language_code": "hi-IN"},
    )
    assert stt_sarvam.status_code == 200
    assert stt_sarvam.json()["provider"] == "sarvam"
    assert stt_sarvam.json()["fallback_to_browser"] is False
    assert stt_sarvam.json()["transcript"] == "80 bags cement"

    tts_sarvam = client.post("/api/tts", json={"text": "Namaste", "language_code": "hi-IN"})
    assert tts_sarvam.status_code == 200
    assert tts_sarvam.headers["content-type"] == "audio/mpeg"
    assert tts_sarvam.content == b"ID3-mp3"


def test_stt_rejects_empty_overduration_and_oversized_audio(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "val.db")
    client = TestClient(app)

    empty_resp = client.post(
        "/api/stt",
        files={"file": ("empty.webm", b"", "audio/webm")},
        data={"language_code": "hi-IN"},
    )
    assert empty_resp.status_code == 400

    over_duration = client.post(
        "/api/stt",
        files={"file": ("long.webm", b"abc", "audio/webm")},
        data={"language_code": "hi-IN", "duration_seconds": "29.5"},
    )
    assert over_duration.status_code == 400

    oversized = client.post(
        "/api/stt",
        files={"file": ("huge.webm", b"x" * (MAX_AUDIO_BYTES + 1), "audio/webm")},
        data={"language_code": "hi-IN"},
    )
    assert oversized.status_code == 413


def test_stt_missing_key_falls_back_without_network_call(tmp_path: Path) -> None:
    called = {"count": 0}

    def handler(_request: httpx.Request) -> httpx.Response:
        called["count"] += 1
        return httpx.Response(200, json={"transcript": "should not happen"})

    settings = _sarvam_settings(tmp_path, key=None, provider="sarvam")
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    result = asyncio.run(
        transcribe_with_sarvam(b"audio", "clip.webm", "audio/webm", "hi-IN", settings, client=client)
    )
    asyncio.run(client.aclose())

    assert called["count"] == 0
    assert result.fallback_to_browser is True
    assert result.provider == "browser"
    assert result.transcript is None


def test_stt_success_sends_saaras_v4_codemix_and_keyterms(tmp_path: Path) -> None:
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["key"] = request.headers.get("api-subscription-key")
        captured["body"] = request.content.decode("utf-8", errors="ignore")
        return httpx.Response(
            200,
            json={"transcript": "Aaj 80 bags cement use hua", "language_code": "hi-IN"},
        )

    settings = _sarvam_settings(tmp_path)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    result = asyncio.run(
        transcribe_with_sarvam(b"fake-webm", "clip.webm", "audio/webm", "hi-IN", settings, client=client)
    )
    asyncio.run(client.aclose())

    assert captured["url"] == "https://api.sarvam.ai/speech-to-text"
    assert captured["key"] == "test-sarvam-key"
    assert "saaras:v4" in captured["body"]
    assert "codemix" in captured["body"]
    assert "shuttering" in captured["body"]
    assert result.fallback_to_browser is False
    assert result.provider == "sarvam"
    assert result.transcript == "Aaj 80 bags cement use hua"


def test_stt_retries_once_on_timeout_429_and_5xx_then_falls_back(tmp_path: Path) -> None:
    # 1) Timeout retries once and succeeds on retry
    timeout_calls = {"count": 0}

    def timeout_then_ok(request: httpx.Request) -> httpx.Response:
        timeout_calls["count"] += 1
        if timeout_calls["count"] == 1:
            raise httpx.ReadTimeout("timed out", request=request)
        return httpx.Response(200, json={"transcript": "4 mason the", "language_code": "hi-IN"})

    settings = _sarvam_settings(tmp_path)
    c1 = httpx.AsyncClient(transport=httpx.MockTransport(timeout_then_ok))
    res1 = asyncio.run(transcribe_with_sarvam(b"audio", "a.webm", "audio/webm", "hi-IN", settings, client=c1))
    asyncio.run(c1.aclose())
    assert timeout_calls["count"] == 2
    assert res1.transcript == "4 mason the"

    # 2) 429 retries once then falls back
    calls_429 = {"count": 0}

    def always_429(_request: httpx.Request) -> httpx.Response:
        calls_429["count"] += 1
        return httpx.Response(429, json={"error": "rate limit"})

    c2 = httpx.AsyncClient(transport=httpx.MockTransport(always_429))
    res2 = asyncio.run(transcribe_with_sarvam(b"audio", "a.webm", "audio/webm", "hi-IN", settings, client=c2))
    asyncio.run(c2.aclose())
    assert calls_429["count"] == 2
    assert res2.fallback_to_browser is True

    # 3) 503 retries once then falls back
    calls_503 = {"count": 0}

    def always_503(_request: httpx.Request) -> httpx.Response:
        calls_503["count"] += 1
        return httpx.Response(503, json={"error": "unavailable"})

    c3 = httpx.AsyncClient(transport=httpx.MockTransport(always_503))
    res3 = asyncio.run(transcribe_with_sarvam(b"audio", "a.webm", "audio/webm", "hi-IN", settings, client=c3))
    asyncio.run(c3.aclose())
    assert calls_503["count"] == 2
    assert res3.fallback_to_browser is True


def test_stt_never_retries_invalid_auth_or_insufficient_credits(tmp_path: Path) -> None:
    for status in (401, 402, 403, 400):
        calls = {"count": 0}

        def non_retryable(_request: httpx.Request, code=status) -> httpx.Response:
            calls["count"] += 1
            return httpx.Response(code, json={"error": "non-retryable"})

        settings = _sarvam_settings(tmp_path)
        client = httpx.AsyncClient(transport=httpx.MockTransport(non_retryable))
        res = asyncio.run(
            transcribe_with_sarvam(b"audio", "a.webm", "audio/webm", "hi-IN", settings, client=client)
        )
        asyncio.run(client.aclose())
        assert calls["count"] == 1
        assert res.fallback_to_browser is True


def test_tts_success_decodes_mp3_and_uses_language_code_and_speakers(tmp_path: Path) -> None:
    captured_payloads = []
    sample_mp3 = b"ID3-fake-mp3-bytes"
    encoded = base64.b64encode(sample_mp3).decode("ascii")

    def handler(request: httpx.Request) -> httpx.Response:
        captured_payloads.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json={"audios": [encoded]})

    settings = _sarvam_settings(tmp_path)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    audio_hi = asyncio.run(synthesize_with_sarvam("Aaj kya kaam hua?", "hi-IN", settings, client=client))
    audio_en = asyncio.run(synthesize_with_sarvam("What work was done?", "en-IN", settings, client=client))
    asyncio.run(client.aclose())

    assert audio_hi == sample_mp3
    assert audio_en == sample_mp3
    assert captured_payloads[0]["model"] == "bulbul:v4-flash"
    assert captured_payloads[0]["language_code"] == "hi-IN"
    assert "target_language_code" not in captured_payloads[0]
    assert captured_payloads[0]["speaker"] == "kavya_hi_conversational"
    assert captured_payloads[0]["output_audio_codec"] == "mp3"
    assert captured_payloads[1]["language_code"] == "en-IN"
    assert captured_payloads[1]["speaker"] == "simran_en_customer"


def test_tts_api_endpoint_fallback_and_char_limit(tmp_path: Path) -> None:
    async def failing_tts(_text: str, _lang: str, _settings: Settings) -> bytes:
        raise SarvamFallbackError("Sarvam TTS timed out")

    app = create_app(db_path=tmp_path / "tts.db", tts_fn=failing_tts)
    client = TestClient(app)

    fallback_resp = client.post("/api/tts", json={"text": "Namaste", "language_code": "hi-IN"})
    assert fallback_resp.status_code == 503
    assert fallback_resp.json()["fallback_to_browser"] is True

    too_long = client.post("/api/tts", json={"text": "a" * 2501, "language_code": "hi-IN"})
    assert too_long.status_code == 422


def test_stt_rejects_unsupported_file_types_and_handles_silent_transcript(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "unsupported_audio.db")
    client = TestClient(app)

    bad_mime = client.post(
        "/api/stt",
        files={"file": ("notes.txt", b"hello world", "text/plain")},
        data={"language_code": "hi-IN"},
    )
    assert bad_mime.status_code == 415

    bad_ext = client.post(
        "/api/stt",
        files={"file": ("report.pdf", b"%PDF-1.4", "application/octet-stream")},
        data={"language_code": "hi-IN"},
    )
    assert bad_ext.status_code == 415

    def silent_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"transcript": "   ", "language_code": "hi-IN"})

    settings = _sarvam_settings(tmp_path)
    hc = httpx.AsyncClient(transport=httpx.MockTransport(silent_handler))
    res = asyncio.run(transcribe_with_sarvam(b"silence", "silent.webm", "audio/webm", "hi-IN", settings, client=hc))
    asyncio.run(hc.aclose())
    assert res.transcript == ""
    assert res.fallback_to_browser is False
    assert "Empty transcript" in (res.reason or "")


def test_tts_retry_policy_matches_429_timeout_vs_401_402(tmp_path: Path) -> None:
    import pytest

    calls_429 = {"count": 0}

    def handler_429(_request: httpx.Request) -> httpx.Response:
        calls_429["count"] += 1
        return httpx.Response(429, json={"error": "rate limited"})

    settings = _sarvam_settings(tmp_path)
    c1 = httpx.AsyncClient(transport=httpx.MockTransport(handler_429))
    with pytest.raises(SarvamFallbackError):
        asyncio.run(synthesize_with_sarvam("Namaste", "hi-IN", settings, client=c1))
    asyncio.run(c1.aclose())
    assert calls_429["count"] == 2

    for code in (401, 402):
        calls = {"count": 0}

        def non_retry(_request: httpx.Request, status=code) -> httpx.Response:
            calls["count"] += 1
            return httpx.Response(status, json={"error": "no retry"})

        c2 = httpx.AsyncClient(transport=httpx.MockTransport(non_retry))
        with pytest.raises(SarvamFallbackError):
            asyncio.run(synthesize_with_sarvam("Namaste", "hi-IN", settings, client=c2))
        asyncio.run(c2.aclose())
        assert calls["count"] == 1


def test_stt_strips_codecs_parameter_from_mediarecorder_mime_type(tmp_path: Path) -> None:
    assert normalize_upload_content_type("audio/webm;codecs=opus") == "audio/webm"
    assert normalize_upload_content_type("audio/m4a") == "audio/x-m4a"
    assert normalize_upload_content_type("application/ogg") == "audio/ogg"

    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = request.content.decode("utf-8", errors="ignore")
        return httpx.Response(200, json={"transcript": "Slab casting hua", "language_code": "hi-IN"})

    settings = _sarvam_settings(tmp_path)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    res = asyncio.run(
        transcribe_with_sarvam(
            b"webm-bytes",
            "recording.webm",
            "audio/webm;codecs=opus",
            "hi-IN",
            settings,
            client=client,
        )
    )
    asyncio.run(client.aclose())

    assert res.fallback_to_browser is False
    assert res.transcript == "Slab casting hua"
    assert "audio/webm;codecs=opus" not in captured["body"]
    assert "Content-Type: audio/webm" in captured["body"]


def test_stt_error_categories_and_key_sanitization(tmp_path: Path) -> None:
    expected_snippets = {
        401: "authentication failed (HTTP 401)",
        402: "insufficient credits (HTTP 402)",
        403: "permission denied (HTTP 403)",
        400: "invalid request (HTTP 400)",
        404: "not found (HTTP 404)",
        415: "unsupported audio format (HTTP 415)",
        429: "rate limit exceeded (HTTP 429)",
        503: "upstream server error (HTTP 503)",
    }

    settings = _sarvam_settings(tmp_path, key="secret-sarvam-xyz")
    for status, expected in expected_snippets.items():
        def handler(_req: httpx.Request, code=status) -> httpx.Response:
            return httpx.Response(
                code,
                json={"error": {"message": f"Upstream failed with key secret-sarvam-xyz on {code}"}},
            )

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        res = asyncio.run(
            transcribe_with_sarvam(b"audio", "a.webm", "audio/webm", "hi-IN", settings, client=client)
        )
        asyncio.run(client.aclose())

        assert res.fallback_to_browser is True
        assert expected in (res.reason or "")
        assert "secret-sarvam-xyz" not in (res.reason or "")


def test_hinglish_test_set_has_15_construction_sentences() -> None:
    cases_path = Path("tests/hinglish_stt_cases.json")
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    assert len(cases) == 15
    joined = " ".join(c["text"].lower() for c in cases)
    for term in ("slab", "shuttering", "cement", "bags", "mason"):
        assert term in joined
