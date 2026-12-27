"""The README demo promises a throwaway store, so no setting of the caller may point it at a real one."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

DEMO = Path(__file__).resolve().parents[1] / "examples" / "quickstart" / "changed_decision.py"


def test_demo_leaves_the_configured_store_alone(tmp_path: Path) -> None:
    real_home = tmp_path / "real"
    from_env = tmp_path / "from-env.db"
    from_config = tmp_path / "from-config.db"
    config = tmp_path / "config.toml"
    config.write_text(f"[bridge]\ndb_path = '{from_config.as_posix()}'\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("AGENT_MEMORY_BRIDGE_")}
    env |= {"AGENT_MEMORY_BRIDGE_HOME": str(real_home), "AGENT_MEMORY_BRIDGE_CONFIG": str(config)}

    for settings in ({"AGENT_MEMORY_BRIDGE_DB_PATH": str(from_env)}, {}):
        result = subprocess.run(
            [sys.executable, str(DEMO)],
            env={**env, **settings, "PYTHONIOENCODING": "utf-8"},
            capture_output=True,
            encoding="utf-8",
            timeout=120,
        )
        assert result.returncode == 0, result.stderr
        assert "Old rule returned: no" in result.stdout
        assert "## How it got here" in result.stdout

    assert not from_env.exists()
    assert not from_config.exists()
    assert not real_home.exists()
