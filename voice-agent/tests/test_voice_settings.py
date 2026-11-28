"""Voice settings: defaults, persistence, validation. No network."""

import json

import pytest

from app import voice


def test_defaults_per_language(tmp_path):
    cfg = voice.load_voice_config(tmp_path / "voice.json")
    assert voice.voice_for("de", cfg) == cfg["voices"]["de"]
    assert set(voice.DEFAULT_VOICES) <= set(cfg["voices"])
    assert voice.voice_for("fr", cfg) == cfg["voices"]["fr"]
    # es / pt fall back to the English voice until a voice id is configured
    assert voice.voice_for("es", cfg) == cfg["voices"]["en"]
    assert voice.voice_for("it", cfg) == cfg["voices"]["en"]


def test_save_and_reload(tmp_path):
    path = tmp_path / "sub" / "voice.json"
    cfg = voice.save_voice_config({"voices": {"de": "SKaMrKh4pNVD5dLg"}, "speed": -1, "temp": 1.0}, path)
    assert cfg["voices"]["de"] == "SKaMrKh4pNVD5dLg"
    assert cfg["speed"] == -1.0 and cfg["temp"] == 1.0
    again = voice.load_voice_config(path)
    assert again == cfg
    # partial update keeps the earlier voice
    cfg2 = voice.save_voice_config({"voices": {"es": "customVoice123"}}, path)
    assert cfg2["voices"]["de"] == "SKaMrKh4pNVD5dLg"
    assert voice.voice_for("es", cfg2) == "customVoice123"
    # empty string resets to default
    cfg3 = voice.save_voice_config({"voices": {"es": ""}}, path)
    assert voice.voice_for("es", cfg3) == cfg3["voices"]["en"]


def test_clamping_and_validation(tmp_path):
    path = tmp_path / "voice.json"
    cfg = voice.save_voice_config({"speed": 99, "temp": -5}, path)
    assert cfg["speed"] == voice.SPEED_RANGE[1]
    assert cfg["temp"] == voice.TEMP_RANGE[0]
    with pytest.raises(ValueError):
        voice.save_voice_config({"voices": {"de": "bad id with spaces!"}}, path)
    with pytest.raises(ValueError):
        voice.save_voice_config({"voices": {"xx": "MxhgvuHuUER7qjmL"}}, path)


def test_corrupt_file_is_ignored(tmp_path):
    path = tmp_path / "voice.json"
    path.write_text("{not json", encoding="utf-8")
    cfg = voice.load_voice_config(path)
    assert cfg["voices"]["en"]


def test_json_config_and_tts_kwargs(tmp_path):
    path = tmp_path / "voice.json"
    path.write_text(json.dumps({"speed": 0.5, "temp": 0.9}), encoding="utf-8")
    cfg = voice.load_voice_config(path)
    assert voice.json_config(cfg) == {"padding_bonus": 0.5, "temp": 0.9}
    kw = voice.tts_settings_kwargs("fr", cfg)
    assert kw["voice"] == cfg["voices"]["fr"]
    assert kw["json_config"]["padding_bonus"] == 0.5
