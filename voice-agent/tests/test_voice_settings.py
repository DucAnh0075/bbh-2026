"""Voice settings: defaults, persistence, validation, Gradium helpers (mocked). No network."""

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
    for lang in ("de", "en", "fr", "es", "pt"):
        assert voice.voice_for(lang, cfg) == voice.DEFAULT_VOICES[lang]
    assert voice.voice_for("it", cfg) == cfg["voices"]["en"]
    assert cfg["speed"] == 0.0 and cfg["temp"] == 0.7


def test_save_and_reload(tmp_path):
    path = tmp_path / "sub" / "voice.json"
    cfg = voice.save_voice_config({"voices": {"de": "2A2fFf8SkDEJ8nzx"}, "speed": -0.5, "temp": 0.9}, path)
    assert cfg["voices"]["de"] == "2A2fFf8SkDEJ8nzx"
    assert cfg["speed"] == -0.5 and cfg["temp"] == 0.9
    again = voice.load_voice_config(path)
    assert again == cfg
    # partial update keeps the earlier voice
    cfg2 = voice.save_voice_config({"voices": {"es": "customVoice123"}}, path)
    assert cfg2["voices"]["de"] == "2A2fFf8SkDEJ8nzx"
    assert voice.voice_for("es", cfg2) == "customVoice123"
    # empty string resets to default
    cfg3 = voice.save_voice_config({"voices": {"es": ""}}, path)
    assert voice.voice_for("es", cfg3) == voice.DEFAULT_VOICES["es"]


def test_clamping_and_validation(tmp_path):
    path = tmp_path / "voice.json"
    cfg = voice.save_voice_config({"speed": 99, "temp": -5}, path)
    assert cfg["speed"] == voice.SPEED_RANGE[1]
    assert cfg["temp"] == voice.TEMP_RANGE[0]
    with pytest.raises(ValueError):
        voice.save_voice_config({"voices": {"de": "bad id with spaces!"}}, path)
    with pytest.raises(ValueError):
        voice.save_voice_config({"voices": {"xx": "POGjiVFGry6yTV2R"}}, path)


def test_corrupt_file_is_ignored(tmp_path):
    path = tmp_path / "voice.json"
    path.write_text("{not json", encoding="utf-8")
    cfg = voice.load_voice_config(path)
    assert cfg["voices"]["en"]


def test_json_config_and_tts_kwargs(tmp_path):
    path = tmp_path / "voice.json"
    path.write_text(json.dumps({"speed": 0.5, "temp": 0.9, "voices": {"fr": "m8gFF1h4OyN25fRO"}}), encoding="utf-8")
    cfg = voice.load_voice_config(path)
    assert voice.json_config(cfg) == {"padding_bonus": 0.5, "temp": 0.9}
    kw = voice.tts_settings_kwargs("fr", cfg)
    assert kw == {"voice": "m8gFF1h4OyN25fRO", "json_config": {"padding_bonus": 0.5, "temp": 0.9}}
    assert voice.stt_language("it") == "en" and voice.stt_language("de") == "de"


def test_pcm16_to_wav():
    wav = voice.pcm16_to_wav(b"\x01\x00" * 480)
    with wave.open(io.BytesIO(wav)) as w:
        assert w.getframerate() == voice.GRADIUM_PCM_RATE and w.getnframes() == 480


def _mock_httpx(monkeypatch, handler):
    real = httpx.AsyncClient

    def factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", factory)


def test_account_voices(monkeypatch):
    monkeypatch.setattr(voice, "settings", dataclasses.replace(voice.settings, gradium_api_key="gsk-test"))
    _mock_httpx(monkeypatch, lambda r: httpx.Response(200, json=[
        {"uid": "abcd1234", "name": "Hanna", "language": "de", "gender": "female"}]))
    assert asyncio.run(voice.account_voices()) == [
        {"id": "abcd1234", "name": "Hanna", "language": "de", "gender": "female", "category": "custom"}]
