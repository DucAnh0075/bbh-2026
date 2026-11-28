"""Voice settings: defaults, persistence, validation, ElevenLabs calls (mocked). No network."""

import asyncio
import dataclasses
import io
import json
import wave

import httpx
import pytest

from app import voice


def test_defaults_per_language(tmp_path):
    cfg = voice.load_voice_config(tmp_path / "voice.json")
    assert set(voice.DEFAULT_VOICES) <= set(cfg["voices"])
    # one multilingual voice speaks every supported language by default
    for lang in ("de", "en", "fr", "es", "pt"):
        assert voice.voice_for(lang, cfg) == voice.DEFAULT_VOICE
    assert voice.voice_for("it", cfg) == cfg["voices"]["en"]
    assert cfg["speed"] == 1.0 and cfg["stability"] == 0.5


def test_save_and_reload(tmp_path):
    path = tmp_path / "sub" / "voice.json"
    cfg = voice.save_voice_config({"voices": {"de": "JBFqnCBsd6RMkjVDRZzb"}, "speed": 0.9, "stability": 0.3}, path)
    assert cfg["voices"]["de"] == "JBFqnCBsd6RMkjVDRZzb"
    assert cfg["speed"] == 0.9 and cfg["stability"] == 0.3
    again = voice.load_voice_config(path)
    assert again == cfg
    # partial update keeps the earlier voice
    cfg2 = voice.save_voice_config({"voices": {"es": "customVoice123"}}, path)
    assert cfg2["voices"]["de"] == "JBFqnCBsd6RMkjVDRZzb"
    assert voice.voice_for("es", cfg2) == "customVoice123"
    # empty string resets to default
    cfg3 = voice.save_voice_config({"voices": {"es": ""}}, path)
    assert voice.voice_for("es", cfg3) == voice.DEFAULT_VOICE


def test_clamping_and_validation(tmp_path):
    path = tmp_path / "voice.json"
    cfg = voice.save_voice_config({"speed": 99, "stability": -5}, path)
    assert cfg["speed"] == voice.SPEED_RANGE[1]
    assert cfg["stability"] == voice.STABILITY_RANGE[0]
    with pytest.raises(ValueError):
        voice.save_voice_config({"voices": {"de": "bad id with spaces!"}}, path)
    with pytest.raises(ValueError):
        voice.save_voice_config({"voices": {"xx": "JBFqnCBsd6RMkjVDRZzb"}}, path)


def test_corrupt_file_is_ignored(tmp_path):
    path = tmp_path / "voice.json"
    path.write_text("{not json", encoding="utf-8")
    cfg = voice.load_voice_config(path)
    assert cfg["voices"]["en"]


def test_tts_kwargs(tmp_path, monkeypatch):
    monkeypatch.delenv("TTS_MODEL", raising=False)
    path = tmp_path / "voice.json"
    path.write_text(json.dumps({"speed": 1.1, "stability": 0.8, "voices": {"fr": "frVoice1234"}}), encoding="utf-8")
    cfg = voice.load_voice_config(path)
    # default Eleven v4 Turbo: Text-to-Dialogue reads stability only, so no speed
    assert voice.tts_model() == "eleven_v4_turbo" and not voice.speed_supported()
    assert voice.voice_settings(cfg) == {"stability": 0.8}
    kw = voice.tts_settings_kwargs("fr", cfg)
    assert kw == {"voice": "frVoice1234", "model": "eleven_v4_turbo", "language": "fr", "stability": 0.8}
    assert voice.tts_settings_kwargs("it", cfg)["language"] == "en"
    # Flash / Multilingual keep the speed control
    monkeypatch.setenv("TTS_MODEL", "eleven_flash_v2_5")
    assert voice.speed_supported()
    assert voice.tts_settings_kwargs("fr", cfg) == {"voice": "frVoice1234", "model": "eleven_flash_v2_5",
                                                    "language": "fr", "speed": 1.1, "stability": 0.8}
    monkeypatch.setenv("TTS_MODEL", "eleven_multilingual_v2")
    assert voice.tts_settings_kwargs("de", cfg)["model"] == "eleven_multilingual_v2"


def test_dialogue_models():
    assert voice.is_dialogue_model("eleven_v4_turbo") and voice.is_dialogue_model("eleven_v4")
    assert voice.is_dialogue_model("eleven_v3")
    assert not voice.is_dialogue_model("eleven_flash_v2_5")
    assert not voice.is_dialogue_model("eleven_multilingual_v2")


def _mock_httpx(monkeypatch, handler):
    real = httpx.AsyncClient

    def factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", factory)


def test_preview_wav_request(monkeypatch, tmp_path):
    monkeypatch.delenv("TTS_MODEL", raising=False)
    monkeypatch.setattr(voice, "settings", dataclasses.replace(voice.settings, elevenlabs_api_key="xi-test"))
    seen = {}

    def handler(request: httpx.Request):
        seen.update(url=str(request.url), key=request.headers.get("xi-api-key"), body=json.loads(request.content))
        return httpx.Response(200, content=b"\x01\x00" * 240)

    _mock_httpx(monkeypatch, handler)
    cfg = voice.load_voice_config(tmp_path / "voice.json")
    wav = asyncio.run(voice.preview_wav("de", cfg=cfg))
    assert seen["url"].startswith(f"https://api.elevenlabs.io/v1/text-to-speech/{voice.DEFAULT_VOICE}")
    assert "output_format=pcm_24000" in seen["url"] and seen["key"] == "xi-test"
    assert seen["body"]["language_code"] == "de" and seen["body"]["text"].startswith("Hallo")
    assert seen["body"]["model_id"] == "eleven_v4_turbo"
    assert seen["body"]["voice_settings"] == {"stability": 0.5}
    with wave.open(io.BytesIO(wav)) as w:
        assert w.getframerate() == 24000 and w.getnframes() == 240


def test_preview_wav_error_message(monkeypatch, tmp_path):
    monkeypatch.setattr(voice, "settings", dataclasses.replace(voice.settings, elevenlabs_api_key="xi-test"))
    _mock_httpx(monkeypatch, lambda r: httpx.Response(401, json={"detail": {
        "status": "missing_permissions", "message": "missing the permission text_to_speech"}}))
    with pytest.raises(RuntimeError, match="401: missing the permission text_to_speech"):
        asyncio.run(voice.preview_wav("en", cfg=voice.load_voice_config(tmp_path / "v.json")))


def test_account_voices(monkeypatch):
    monkeypatch.setattr(voice, "settings", dataclasses.replace(voice.settings, elevenlabs_api_key="xi-test"))
    _mock_httpx(monkeypatch, lambda r: httpx.Response(200, json={"voices": [
        {"voice_id": "abcd1234", "name": "Hanna", "category": "professional", "labels": {"gender": "female"},
         "verified_languages": [{"language": "de"}, {"language": "en"}]}]}))
    assert asyncio.run(voice.account_voices()) == [
        {"id": "abcd1234", "name": "Hanna", "language": "de,en", "gender": "female", "category": "professional"}]
