from pathlib import Path

import pytest

import agent_mem_bridge.paths as bridge_paths
from agent_mem_bridge.paths import (
    resolve_bridge_db_path,
    resolve_bridge_home,
    resolve_classifier_trusted_shell,
    resolve_config_path,
    resolve_consolidation_allow_reflex_sources,
    resolve_consolidation_enabled,
    resolve_embedding_capability,
    resolve_embedding_command,
    resolve_embedding_dim,
    resolve_embedding_model,
    resolve_embedding_provider,
    resolve_embedding_scheduler_batch_size,
    resolve_embedding_scheduler_enabled,
    resolve_embedding_scheduler_interval_seconds,
    resolve_embedding_scheduler_state_path,
    resolve_embedding_timeout_seconds,
    resolve_embedding_trusted_shell,
    resolve_operating_profile,
    resolve_poll_seconds,
    resolve_profile_namespace,
    resolve_reflex_enabled,
    resolve_require_claim_before_ack,
    resolve_telemetry_log_dir,
    resolve_telemetry_mode,
    resolve_telemetry_service_name,
)


def test_hardened_local_profile_enforces_strict_signal_and_command_boundaries(monkeypatch) -> None:
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_OPERATING_PROFILE", "hardened-local")
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_EMBEDDING_TRUSTED_SHELL", "true")
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_CLASSIFIER_TRUSTED_SHELL", "true")

    assert resolve_operating_profile() == "hardened-local"
    assert resolve_require_claim_before_ack() is True
    with pytest.raises(ValueError, match="embedding_trusted_shell"):
        resolve_embedding_trusted_shell()
    with pytest.raises(ValueError, match="classifier trusted_shell"):
        resolve_classifier_trusted_shell()


def test_invalid_operating_profile_is_rejected(monkeypatch) -> None:
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_OPERATING_PROFILE", "distributed-production")

    with pytest.raises(ValueError, match="operating_profile"):
        resolve_operating_profile()


def test_path_resolvers_read_from_config_file(tmp_path: Path, monkeypatch) -> None:
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        "\n".join(
            [
                "[profile]",
                'namespace = "global"',
                "",
                "[bridge]",
                'home = "./bridge-home"',
                'db_path = "custom.db"',
                "",
                "[telemetry]",
                'mode = "jsonl"',
                'log_dir = "telemetry-spans"',
                'service_name = "amb-local"',
                "",
                "[retrieval]",
                'embedding_provider = "command"',
                'embedding_capability = "semantic"',
                'embedding_command = "python fake_embedding.py"',
                'embedding_model = "fixture-embedding-v1"',
                "embedding_dim = 4",
                "embedding_timeout_seconds = 3.5",
                "",
                "[embedding_scheduler]",
                "enabled = true",
                'state_path = "embedding-sidecar-state.json"',
                "interval_seconds = 42.5",
                "batch_size = 7",
                "",
                "[consolidation]",
                "enabled = true",
                "allow_reflex_sources = true",
                "",
                "[service]",
                "poll_seconds = 12.5",
                "",
                "[reflex]",
                "enabled = true",
            ]
        ),
        encoding="utf-8",
    )

    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_CONFIG", str(config_path))
    monkeypatch.delenv("AGENT_MEMORY_BRIDGE_HOME", raising=False)
    monkeypatch.delenv("AGENT_MEMORY_BRIDGE_DB_PATH", raising=False)
    monkeypatch.delenv("AGENT_MEMORY_BRIDGE_POLL_SECONDS", raising=False)

    assert resolve_profile_namespace() == "global"
    assert resolve_bridge_home() == tmp_path / "bridge-home"
    assert resolve_bridge_db_path() == tmp_path / "bridge-home" / "custom.db"
    assert resolve_telemetry_mode() == "jsonl"
    assert resolve_telemetry_log_dir() == tmp_path / "bridge-home" / "telemetry-spans"
    assert resolve_telemetry_service_name() == "amb-local"
    assert resolve_embedding_provider() == "command"
    assert resolve_embedding_capability() == "semantic"
    assert resolve_embedding_command() == "python fake_embedding.py"
    assert resolve_embedding_model() == "fixture-embedding-v1"
    assert resolve_embedding_dim() == 4
    assert resolve_embedding_timeout_seconds() == 3.5
    assert resolve_embedding_scheduler_enabled() is True
    assert resolve_embedding_scheduler_state_path() == tmp_path / "bridge-home" / "embedding-sidecar-state.json"
    assert resolve_embedding_scheduler_interval_seconds() == 42.5
    assert resolve_embedding_scheduler_batch_size() == 7
    assert resolve_consolidation_enabled() is True
    assert resolve_consolidation_allow_reflex_sources() is True
    assert resolve_reflex_enabled() is True
    assert resolve_poll_seconds() == 12.5


def test_env_overrides_config_values(tmp_path: Path, monkeypatch) -> None:
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        "\n".join(
            [
                "[bridge]",
                'home = "./bridge-home"',
            ]
        ),
        encoding="utf-8",
    )

    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_CONFIG", str(config_path))
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_HOME", str(tmp_path / "env-home"))
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_TELEMETRY_MODE", "jsonl")
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_TELEMETRY_SERVICE_NAME", "amb-env")
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_EMBEDDING_PROVIDER", "hash")
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_EMBEDDING_CAPABILITY", "hashed-lexical")
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_EMBEDDING_MODEL", "env-embedding")
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_EMBEDDING_DIM", "8")
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_EMBEDDING_SCHEDULER_ENABLED", "yes")
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_EMBEDDING_SCHEDULER_INTERVAL_SECONDS", "25")
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_EMBEDDING_SCHEDULER_BATCH_SIZE", "3")
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_REFLEX_ENABLED", "yes")

    assert resolve_bridge_home() == tmp_path / "env-home"
    assert resolve_telemetry_mode() == "jsonl"
    assert resolve_telemetry_service_name() == "amb-env"
    assert resolve_embedding_provider() == "hash"
    assert resolve_embedding_capability() == "hashed_lexical"
    assert resolve_embedding_model() == "env-embedding"
    assert resolve_embedding_dim() == 8
    assert resolve_embedding_scheduler_enabled() is True
    assert resolve_embedding_scheduler_state_path() == tmp_path / "env-home" / "embedding-sidecar-state.json"
    assert resolve_embedding_scheduler_interval_seconds() == 25
    assert resolve_embedding_scheduler_batch_size() == 3
    assert resolve_reflex_enabled() is True


def test_service_automation_defaults_to_conservative_disabled(tmp_path: Path, monkeypatch) -> None:
    config_path = tmp_path / "config.toml"
    config_path.write_text("[bridge]\nhome = './bridge-home'\n", encoding="utf-8")

    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_CONFIG", str(config_path))
    monkeypatch.delenv("AGENT_MEMORY_BRIDGE_REFLEX_ENABLED", raising=False)

    assert resolve_reflex_enabled() is False


def test_defaults_ignore_codex_home_and_legacy_bridge_directory(tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "home"
    legacy = home / ".codex" / "mem-bridge"
    (legacy / "profile-source").mkdir(parents=True)
    (legacy / "config.toml").write_text("[bridge]\nhome = './should-not-load'\n", encoding="utf-8")
    monkeypatch.setattr(bridge_paths.Path, "home", lambda: home)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("CODEX_HOME", str(home / ".codex"))
    for name in (
        "AGENT_MEMORY_BRIDGE_HOME",
        "AGENT_MEMORY_BRIDGE_CONFIG",
    ):
        monkeypatch.delenv(name, raising=False)

    assert resolve_bridge_home() == home / ".local" / "share" / "agent-memory-bridge"
    assert resolve_config_path() == home / ".config" / "agent-memory-bridge" / "config.toml"
    assert not hasattr(bridge_paths, "resolve_codex_home")
