from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_MLX_PORT = 11434
DEFAULT_GATEWAY_PORT = 11432

_SETTINGS_CACHE: dict[str, tuple[dict, float]] = {}
_MLX_URL_WARNED = False

_BOOL_TRUE = {"1", "true", "yes", "on", "y", "t"}
_BOOL_FALSE = {"0", "false", "no", "off", "n", "f"}


def default_mlx_base_url() -> str:
    # Issue #80: the gateway (:11432) is the declared single inference entry
    # point (routing, admission, auth, telemetry). Defaulting to fusion-mlx
    # :11434 let consumers bypass it on localhost. FUSION_MLX_URL stays
    # honored as the explicit direct-connect escape hatch (warn-once).
    global _MLX_URL_WARNED
    url = os.environ.get("FUSION_MLX_URL", "")
    if url:
        if not _MLX_URL_WARNED:
            logger.warning(
                "FUSION_MLX_URL=%s overrides the gateway-default MLX base URL (direct-connect mode); "
                "prefer FUSION_GATEWAY_BASE_URL and let fusion-gateway route inference (issue #80)",
                url,
            )
            _MLX_URL_WARNED = True
        return url
    return f"{gateway_base_url()}/v1"


def default_gateway_base_url() -> str:
    return os.environ.get("FUSION_GATEWAY_URL", f"http://localhost:{DEFAULT_GATEWAY_PORT}")


DEFAULT_GUARD_SOCK = "/tmp/fusion-guard.sock"


def default_guard_sock() -> str:
    return os.environ.get("FUSION_GUARD_SOCK", DEFAULT_GUARD_SOCK)


def get_env(key: str, default: Any = None, *, cast: type = str) -> Any:
    raw = os.environ.get(key)
    if raw is None or raw == "":
        return default
    if cast is bool:
        return raw.strip().lower() in _BOOL_TRUE
    try:
        return cast(raw)
    except (TypeError, ValueError) as exc:
        logger.warning("get_env cast %s for %s failed: %s", cast.__name__, key, exc)
        return default


def load_settings(path: str | Path | None = None) -> dict:
    if path is None:
        path = Path.home() / ".fusion-mlx" / "settings.json"
    key = str(path)
    p = Path(path)
    try:
        mtime = p.stat().st_mtime
    except FileNotFoundError:
        raise FileNotFoundError(f"settings file not found: {key}") from None
    cached = _SETTINGS_CACHE.get(key)
    if cached is not None:
        data, cached_mtime = cached
        if cached_mtime == mtime:
            return data
        logger.info("load_settings cache invalidated (mtime changed) for %s", key)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        logger.warning("load_settings malformed json %s: %s", key, exc)
        raise
    except OSError as exc:
        logger.warning("load_settings read %s failed: %s", key, exc)
        raise
    if not isinstance(data, dict):
        raise ValueError(f"settings file {key} is not a json object")
    _SETTINGS_CACHE[key] = (data, mtime)
    return data


def resolve_api_key(
    explicit: str | None = None,
    *,
    env_var: str = "FUSION_MLX_API_KEY",
    settings_path: str | Path | None = None,
) -> str:
    if explicit:
        return explicit
    key = os.environ.get(env_var, "")
    if key:
        return key
    try:
        cfg = load_settings(settings_path)
    except FileNotFoundError:
        logger.debug("resolve_api_key: settings.json absent, no api_key resolved")
        return ""
    auth = cfg.get("auth", {})
    if not isinstance(auth, dict):
        logger.warning(
            "resolve_api_key: auth is not a dict in settings, got %s; cannot read api_key",
            type(auth).__name__,
        )
        return ""
    raw = auth.get("api_key", "")
    if raw is None:
        logger.warning("resolve_api_key: auth.api_key is null in settings.json")
        return ""
    if not isinstance(raw, str):
        logger.warning("resolve_api_key: auth.api_key not a string, got %s", type(raw).__name__)
        return ""
    return raw


def load_api_key(name: str = "fusion-mlx") -> str:
    short = name.removeprefix("fusion-")
    env_var = f"FUSION_{short.upper().replace('-', '_')}_API_KEY"
    key = resolve_api_key(env_var=env_var)
    if not key:
        raise KeyError(f"api key not found for {name}: set env {env_var} or auth.api_key in settings.json")
    return key


def clear_cache() -> None:
    _SETTINGS_CACHE.clear()
    logger.debug("config cache cleared")


# --- dotenv env-file loading (issue #47, config-conventions §1) ---


def _parse_dotenv_line(line: str) -> tuple[str, str] | None:
    stripped = line.strip()
    if not stripped or stripped.startswith("#"):
        return None
    if stripped.startswith("export "):
        stripped = stripped[len("export ") :].lstrip()
    key, sep, value = stripped.partition("=")
    if not sep or not key.strip() or not key.strip().replace("_", "a").replace("-", "a").isalnum():
        logger.debug("load_dotenv: skipping malformed line: %s", line.strip()[:60])
        return None
    key = key.strip()
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        value = value[1:-1]
    else:
        # strip trailing inline comment on unquoted values
        if " #" in value:
            value = value.split(" #", 1)[0].rstrip()
    return key, value


def load_dotenv(path: str | Path | None = None, *, override: bool = False) -> dict[str, str]:
    # Load KEY=VALUE pairs from a dotenv file into os.environ.
    # Resolution: explicit path arg -> ENV_FILE env var -> no-op (empty dict).
    # Default does NOT overwrite variables already set in the environment
    # (standard dotenv semantics); override=True forces them.
    if path is None:
        env_file = os.environ.get("ENV_FILE", "")
        if not env_file:
            logger.debug("load_dotenv: no path arg and ENV_FILE unset, no-op")
            return {}
        path = env_file
    p = Path(path)
    try:
        text = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        logger.warning("load_dotenv: env file not found: %s", p)
        raise
    loaded: dict[str, str] = {}
    for line in text.splitlines():
        parsed = _parse_dotenv_line(line)
        if parsed is None:
            continue
        key, value = parsed
        if not override and os.environ.get(key, "") != "":
            logger.debug("load_dotenv: %s already set, keeping existing value", key)
            continue
        os.environ[key] = value
        loaded[key] = value
    logger.info("load_dotenv: %d vars loaded from %s (override=%s)", len(loaded), p, override)
    return loaded


# --- config-conventions single-point resolution (config-conventions.md §1/§3) ---

_DEFAULT_GATEWAY_BASE_URL = "http://127.0.0.1:11432"
_ANON_WARNED: set[str] = set()


def profile() -> str:
    return os.environ.get("FUSION_PROFILE", "dev")


def _resolve_secret(env: str, *, hint: str) -> str:
    key = os.environ.get(env, "")
    if key:
        return key
    if profile() == "prod":
        raise RuntimeError(f"{env} not set — {hint}, see architecture/config-conventions.md")
    if env not in _ANON_WARNED:
        _ANON_WARNED.add(env)
        logger.warning("anonymous dev mode: %s not set (%s)", env, hint)
    return ""


def client_key() -> str:
    for env in ("FUSION_CLIENT_KEY", "FUSION_MLX_API_KEY", "MLX_API_KEY"):
        key = os.environ.get(env, "")
        if key:
            if env != "FUSION_CLIENT_KEY":
                logger.warning("%s is deprecated, set FUSION_CLIENT_KEY instead (config-conventions §6)", env)
            return key
    if profile() == "prod":
        raise RuntimeError(
            "FUSION_CLIENT_KEY not set — obtain from gateway admin API, see architecture/config-conventions.md"
        )
    if "FUSION_CLIENT_KEY" not in _ANON_WARNED:
        _ANON_WARNED.add("FUSION_CLIENT_KEY")
        logger.warning("anonymous dev mode: FUSION_CLIENT_KEY not set (obtain from gateway admin API)")
    return ""


def admin_key() -> str:
    return _resolve_secret("FUSION_ADMIN_KEY", hint="obtain from gateway admin API")


def gateway_base_url() -> str:
    url = os.environ.get("FUSION_GATEWAY_BASE_URL", "")
    if url:
        return url
    legacy = os.environ.get("FUSION_GATEWAY_URL", "")
    if legacy:
        logger.warning("FUSION_GATEWAY_URL is deprecated, set FUSION_GATEWAY_BASE_URL instead (config-conventions §6)")
        return legacy
    return _DEFAULT_GATEWAY_BASE_URL


def service_port(app: str, default: int | None = None) -> int:
    if not app:
        raise ValueError("service_port: app name required")
    short = app.removeprefix("fusion-")
    env = f"FUSION_{short.upper().replace('-', '_')}_PORT"
    raw = os.environ.get(env, "")
    if raw:
        try:
            return int(raw)
        except ValueError as exc:
            raise ValueError(f"{env} is not an integer: {raw!r}") from exc
    if default is not None:
        return default
    raise ValueError(
        f"{env} not set and no default given — "
        "register the port in architecture/port-registry.yaml and set the env or pass default="
    )


def service_data_dir(app: str, default: str | Path | None = None) -> Path:
    if not app:
        raise ValueError("service_data_dir: app name required")
    short = app.removeprefix("fusion-")
    raw = os.environ.get(f"FUSION_{short.upper().replace('-', '_')}_DATA_DIR", "")
    if raw:
        return Path(raw)
    if default is not None:
        return Path(default)
    return Path.home() / f".{short}"


def gateway_admin_key(settings_path: str | Path | None = None) -> str:
    key = os.environ.get("FUSION_GATEWAY_API_KEY", "")
    if key:
        return key
    cfg: dict = {}
    try:
        cfg = load_settings(settings_path)
    except (FileNotFoundError, OSError, ValueError) as exc:
        logger.debug("gateway_admin_key: settings unavailable: %s", exc)
    shell = cfg.get("shell", {})
    if isinstance(shell, dict):
        raw = shell.get("gateway_admin_key", "")
        if raw is None:
            logger.warning("gateway_admin_key: shell.gateway_admin_key is null in settings.json")
        elif not isinstance(raw, str):
            logger.warning("gateway_admin_key: shell.gateway_admin_key not a string, got %s", type(raw).__name__)
        elif raw:
            return raw
    if profile() == "prod":
        raise RuntimeError(
            "FUSION_GATEWAY_API_KEY not set and shell.gateway_admin_key absent — "
            "obtain from gateway admin API, see architecture/config-conventions.md"
        )
    if "FUSION_GATEWAY_API_KEY" not in _ANON_WARNED:
        _ANON_WARNED.add("FUSION_GATEWAY_API_KEY")
        logger.warning("anonymous dev mode: FUSION_GATEWAY_API_KEY not set (obtain from gateway admin API)")
    return ""
