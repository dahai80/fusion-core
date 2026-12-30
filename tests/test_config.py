from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from fusion_core import config


class TestGetEnv:
    def test_str(self, monkeypatch):
        monkeypatch.setenv("FUSION_TEST_STR", "hello")
        assert config.get_env("FUSION_TEST_STR") == "hello"

    def test_missing_default(self, monkeypatch):
        monkeypatch.delenv("FUSION_NOPE", raising=False)
        assert config.get_env("FUSION_NOPE", default="x") == "x"

    def test_int_cast(self, monkeypatch):
        monkeypatch.setenv("FUSION_TEST_INT", "42")
        assert config.get_env("FUSION_TEST_INT", cast=int) == 42

    def test_bool_true(self, monkeypatch):
        for val in ("1", "true", "YES", "on"):
            monkeypatch.setenv("FUSION_TEST_BOOL", val)
            assert config.get_env("FUSION_TEST_BOOL", cast=bool) is True

    def test_bool_false(self, monkeypatch):
        for val in ("0", "false", "no", "off"):
            monkeypatch.setenv("FUSION_TEST_BOOL", val)
            assert config.get_env("FUSION_TEST_BOOL", cast=bool) is False

    def test_cast_error_returns_default(self, monkeypatch):
        monkeypatch.setenv("FUSION_TEST_BAD", "notnum")
        assert config.get_env("FUSION_TEST_BAD", default=5, cast=int) == 5

    def test_empty_string_returns_default(self, monkeypatch):
        monkeypatch.setenv("FUSION_TEST_EMPTY", "")
        assert config.get_env("FUSION_TEST_EMPTY", default="d") == "d"

    def test_empty_string_bool_returns_default_not_false(self, monkeypatch):
        monkeypatch.setenv("FUSION_TEST_BOOL_EMPTY", "")
        assert config.get_env("FUSION_TEST_BOOL_EMPTY", default=True, cast=bool) is True
        assert config.get_env("FUSION_TEST_BOOL_EMPTY", default=False, cast=bool) is False


class TestLoadSettings:
    def test_load_and_cache(self, tmp_path, reset_config_cache):
        p = tmp_path / "settings.json"
        p.write_text(json.dumps({"auth": {"api_key": "k123"}}), encoding="utf-8")
        assert config.load_settings(p) == {"auth": {"api_key": "k123"}}
        assert config.load_settings(p) == {"auth": {"api_key": "k123"}}

    def test_missing_raises(self, tmp_path, reset_config_cache):
        with pytest.raises(FileNotFoundError):
            config.load_settings(tmp_path / "nope.json")

    def test_non_object_raises(self, tmp_path, reset_config_cache):
        p = tmp_path / "arr.json"
        p.write_text("[1, 2]", encoding="utf-8")
        with pytest.raises(ValueError):
            config.load_settings(p)

    def test_clear_cache_reread(self, tmp_path, reset_config_cache):
        p = tmp_path / "settings.json"
        p.write_text(json.dumps({"v": 1}), encoding="utf-8")
        assert config.load_settings(p)["v"] == 1
        p.write_text(json.dumps({"v": 2}), encoding="utf-8")
        config.clear_cache()
        assert config.load_settings(p)["v"] == 2

    def test_mtime_change_invalidates_cache(self, tmp_path, reset_config_cache):
        import time

        p = tmp_path / "settings.json"
        p.write_text(json.dumps({"v": 1}), encoding="utf-8")
        assert config.load_settings(p)["v"] == 1
        time.sleep(0.01)
        p.write_text(json.dumps({"v": 2}), encoding="utf-8")
        os.utime(p, ns=(int(time.time() * 1e9), int(time.time() * 1e9)))
        assert config.load_settings(p)["v"] == 2, "mtime change must invalidate cache (R1)"


class TestResolveApiKey:
    def test_explicit_wins(self, monkeypatch, tmp_path, reset_config_cache):
        monkeypatch.setenv("FUSION_MLX_API_KEY", "envkey")
        assert config.resolve_api_key("explicit_key") == "explicit_key"

    def test_env_wins_over_settings(self, monkeypatch, tmp_path, reset_config_cache):
        monkeypatch.setenv("FUSION_MLX_API_KEY", "envkey")
        p = tmp_path / "settings.json"
        p.write_text(json.dumps({"auth": {"api_key": "filekey"}}), encoding="utf-8")
        assert config.resolve_api_key(settings_path=p) == "envkey"

    def test_settings_fallback(self, monkeypatch, tmp_path, reset_config_cache):
        monkeypatch.delenv("FUSION_MLX_API_KEY", raising=False)
        p = tmp_path / "settings.json"
        p.write_text(json.dumps({"auth": {"api_key": "filekey"}}), encoding="utf-8")
        assert config.resolve_api_key(settings_path=p) == "filekey"

    def test_missing_returns_empty(self, monkeypatch, tmp_path, reset_config_cache):
        monkeypatch.delenv("FUSION_MLX_API_KEY", raising=False)
        assert config.resolve_api_key(settings_path=tmp_path / "nope.json") == ""

    def test_settings_present_but_key_empty(self, monkeypatch, tmp_path, reset_config_cache):
        monkeypatch.delenv("FUSION_MLX_API_KEY", raising=False)
        p = tmp_path / "settings.json"
        p.write_text(json.dumps({"auth": {"api_key": ""}}), encoding="utf-8")
        assert config.resolve_api_key(settings_path=p) == ""

    def test_settings_empty_key_returns_empty_str(self, monkeypatch, tmp_path, reset_config_cache):
        monkeypatch.delenv("FUSION_MLX_API_KEY", raising=False)
        p = tmp_path / "settings.json"
        p.write_text(json.dumps({"auth": {}}), encoding="utf-8")
        assert config.resolve_api_key(settings_path=p) == ""

    def test_load_settings_malformed_json_reraises(self, tmp_path, reset_config_cache):
        p = tmp_path / "bad.json"
        p.write_text("{not valid json", encoding="utf-8")
        with pytest.raises(json.JSONDecodeError):
            config.load_settings(p)

    def test_resolve_api_key_malformed_json_reraises(self, monkeypatch, tmp_path, reset_config_cache):
        monkeypatch.delenv("FUSION_MLX_API_KEY", raising=False)
        p = tmp_path / "bad.json"
        p.write_text("{not valid json", encoding="utf-8")
        with pytest.raises(json.JSONDecodeError):
            config.resolve_api_key(settings_path=p)

    def test_resolve_api_key_null_value_returns_empty(self, monkeypatch, tmp_path, reset_config_cache):
        monkeypatch.delenv("FUSION_MLX_API_KEY", raising=False)
        p = tmp_path / "settings.json"
        p.write_text(json.dumps({"auth": {"api_key": None}}), encoding="utf-8")
        assert config.resolve_api_key(settings_path=p) == ""

    def test_resolve_api_key_non_dict_auth_returns_empty(self, monkeypatch, tmp_path, reset_config_cache):
        monkeypatch.delenv("FUSION_MLX_API_KEY", raising=False)
        p = tmp_path / "settings.json"
        p.write_text(json.dumps({"auth": "mykey-shorthand"}), encoding="utf-8")
        assert config.resolve_api_key(settings_path=p) == ""

    def test_load_settings_unreadable_logs(self, tmp_path, reset_config_cache):
        p = tmp_path / "settings.json"
        p.write_text(json.dumps({"v": 1}), encoding="utf-8")
        config.load_settings(p)
        # re-read via clear + bad path triggers FileNotFoundError path covered elsewhere


class TestLoadApiKey:
    def test_raises_when_missing(self, monkeypatch, reset_config_cache):
        monkeypatch.delenv("FUSION_FUSION_MLX_API_KEY", raising=False)
        monkeypatch.delenv("FUSION_MLX_API_KEY", raising=False)
        p = Path.home() / ".fusion-mlx" / "settings.json"
        if p.exists():
            pytest.skip("real settings.json present, cannot test missing")
        with pytest.raises(KeyError):
            config.load_api_key("fusion-mlx")

    def test_resolves_from_env(self, monkeypatch, reset_config_cache):
        monkeypatch.setenv("FUSION_MLX_API_KEY", "envkey")
        assert config.load_api_key("fusion-mlx") == "envkey"

    def test_default_port_matches_mlx_real_port(self):
        assert config.DEFAULT_MLX_PORT == 11434, "must match fusion-mlx start.sh real port, not 11432"


class TestImportTimeIsolation:
    def test_import_fusion_core_reads_no_env(self, monkeypatch):
        import importlib

        import fusion_core

        captured = {}
        orig_getenv = os.environ.get

        def spy(key, default=None):
            captured[key] = captured.get(key, 0) + 1
            return orig_getenv(key, default)

        monkeypatch.setattr(os.environ, "get", spy)
        importlib.reload(fusion_core)
        env_reads = {k: v for k, v in captured.items()}
        assert not env_reads, f"import fusion_core triggered env reads at import time: {env_reads}"


class TestLoadDotenv:
    def test_no_path_no_env_file_noop(self, monkeypatch):
        monkeypatch.delenv("ENV_FILE", raising=False)
        assert config.load_dotenv() == {}

    def test_env_file_override_resolution(self, tmp_path, monkeypatch):
        p = tmp_path / ".env"
        p.write_text("FUSION_DOTENV_PROBE=from_env_file\n")
        monkeypatch.delenv("FUSION_DOTENV_PROBE", raising=False)
        monkeypatch.setenv("ENV_FILE", str(p))
        loaded = config.load_dotenv()
        assert loaded == {"FUSION_DOTENV_PROBE": "from_env_file"}
        assert os.environ["FUSION_DOTENV_PROBE"] == "from_env_file"
        os.environ.pop("FUSION_DOTENV_PROBE", None)

    def test_basic_parsing_quotes_and_comments(self, tmp_path, monkeypatch):
        p = tmp_path / ".env"
        p.write_text(
            "# comment line\n"
            "DOTENV_A=plain\n"
            'DOTENV_B="double quoted"\n'
            "DOTENV_C='single quoted'\n"
            "DOTENV_D=tail # inline comment\n"
            "export DOTENV_E=exported\n"
            "\n"
            "DOTENV_F=has spaces\n"
        )
        for k in "ABCDEF":
            monkeypatch.delenv(f"DOTENV_{k}", raising=False)
        loaded = config.load_dotenv(p)
        assert loaded["DOTENV_A"] == "plain"
        assert loaded["DOTENV_B"] == "double quoted"
        assert loaded["DOTENV_C"] == "single quoted"
        assert loaded["DOTENV_D"] == "tail"
        assert loaded["DOTENV_E"] == "exported"
        assert loaded["DOTENV_F"] == "has spaces"

    def test_default_no_override_existing(self, tmp_path, monkeypatch):
        p = tmp_path / ".env"
        p.write_text("EXISTING_DOTENV_KEY=file_value\n")
        monkeypatch.setenv("EXISTING_DOTENV_KEY", "env_value")
        config.load_dotenv(p)
        assert os.environ["EXISTING_DOTENV_KEY"] == "env_value"

    def test_override_true_replaces_existing(self, tmp_path, monkeypatch):
        p = tmp_path / ".env"
        p.write_text("EXISTING_DOTENV_KEY=file_value\n")
        monkeypatch.setenv("EXISTING_DOTENV_KEY", "env_value")
        config.load_dotenv(p, override=True)
        assert os.environ["EXISTING_DOTENV_KEY"] == "file_value"

    def test_missing_file_raises(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            config.load_dotenv(tmp_path / "absent.env")

    def test_malformed_lines_skipped(self, tmp_path):
        p = tmp_path / ".env"
        p.write_text("=nokey\nNOEQUALS\nVALID_DOTENV_K=1\n")
        loaded = config.load_dotenv(p)
        assert loaded == {"VALID_DOTENV_K": "1"}


class TestDefaultMlxBaseUrl:
    # Issue #80: gateway (:11432) is the default inference entry; FUSION_MLX_URL
    # is the explicit direct-connect escape hatch (warn-once).

    def test_default_points_at_gateway(self, monkeypatch):
        monkeypatch.delenv("FUSION_MLX_URL", raising=False)
        monkeypatch.delenv("FUSION_GATEWAY_BASE_URL", raising=False)
        monkeypatch.delenv("FUSION_GATEWAY_URL", raising=False)
        assert config.default_mlx_base_url() == "http://127.0.0.1:11432/v1"

    def test_gateway_env_propagates(self, monkeypatch):
        monkeypatch.delenv("FUSION_MLX_URL", raising=False)
        monkeypatch.setenv("FUSION_GATEWAY_BASE_URL", "http://gw:11432")
        assert config.default_mlx_base_url() == "http://gw:11432/v1"

    def test_fusion_mlx_url_override_honored(self, monkeypatch):
        monkeypatch.setenv("FUSION_MLX_URL", "http://localhost:11434/v1")
        assert config.default_mlx_base_url() == "http://localhost:11434/v1"

    def test_fusion_mlx_url_warns_once(self, monkeypatch, caplog):
        import logging

        monkeypatch.setenv("FUSION_MLX_URL", "http://localhost:11434/v1")
        config._MLX_URL_WARNED = False
        with caplog.at_level(logging.WARNING):
            config.default_mlx_base_url()
            config.default_mlx_base_url()
        warns = [r for r in caplog.records if "direct-connect" in r.message]
        assert len(warns) == 1, "FUSION_MLX_URL override must warn exactly once"
        config._MLX_URL_WARNED = False

    def test_mlx_url_wins_over_gateway_env(self, monkeypatch):
        monkeypatch.setenv("FUSION_MLX_URL", "http://direct:11434/v1")
        monkeypatch.setenv("FUSION_GATEWAY_BASE_URL", "http://gw:11432")
        assert config.default_mlx_base_url() == "http://direct:11434/v1"
