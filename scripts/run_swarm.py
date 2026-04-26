"""Launch the full sub-agent swarm in parallel as subprocesses.

Spawns 10 children:
  - 7 cluster agents (one per archetype, picked by CLUSTER env var)
  - graphrag_agent
  - env_config_agent
  - report_agent

The orchestrator is NOT launched here — start it separately AFTER addresses
are filled into .env, since it needs to know where to route requests.
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from policy_simulator.clusters.definitions import cluster_names  # noqa: E402

PYTHON = sys.executable
POLICY_SIM = REPO / "policy_simulator"


def _stream(proc: subprocess.Popen, prefix: str) -> None:
    assert proc.stdout is not None
    for line in proc.stdout:
        sys.stdout.write(f"[{prefix}] {line}")
        sys.stdout.flush()


def _spawn(prefix: str, script: Path, extra_env: dict[str, str] | None = None) -> subprocess.Popen:
    env = os.environ.copy()
    if extra_env:
        env.update(extra_env)
    p = subprocess.Popen(
        [PYTHON, str(script)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    threading.Thread(target=_stream, args=(p, prefix), daemon=True).start()
    print(f"started {prefix} pid={p.pid}", flush=True)
    return p


def main() -> None:
    procs: list[tuple[str, subprocess.Popen]] = []

    # Cluster agents — one per demographic archetype
    for name in cluster_names():
        p = _spawn(name, POLICY_SIM / "cluster_agent.py", extra_env={"CLUSTER": name})
        procs.append((name, p))

    # Pipeline agents
    for prefix, script in [
        ("graphrag", POLICY_SIM / "graphrag_agent.py"),
        ("env_config", POLICY_SIM / "env_config_agent.py"),
        ("report", POLICY_SIM / "report_agent.py"),
        ("map", POLICY_SIM / "map_agent.py"),
        ("social_media", POLICY_SIM / "social_media_agent.py"),
        ("comparison", POLICY_SIM / "comparison_agent.py"),
    ]:
        procs.append((prefix, _spawn(prefix, script)))

    def _shutdown(*_):
        for name, p in procs:
            if p.poll() is None:
                print(f"stopping {name}", flush=True)
                p.terminate()
        sys.exit(0)

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    for _, p in procs:
        p.wait()


if __name__ == "__main__":
    main()
