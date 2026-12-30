"""Fixed local inventory and playbooks. No commands, hosts or URLs from API inputs."""

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PLAYBOOKS = {
    "reset": "reset_fault.yml",
    "restart": "restart_service.yml",
    "scale": "scale_deployment.yml",
}


def allowed(action, fault_id):
    mode = os.getenv("REMEDIATION_MODE", "local")
    if action == "reset":
        return bool(mode == "local" and re.fullmatch("[0-9a-f]{32}", fault_id or ""))
    if mode != "k3s":
        return False
    return action == "restart" or (
        action == "scale"
        and os.getenv("ALLOW_SCALE") == "true"
        and os.getenv("WORKLOAD_DB") == "postgresql"
    )


def run(action, fault_id):
    if not allowed(action, fault_id):
        return "blocked"
    env = {
        name: os.environ[name]
        for name in (
            "PATH",
            "HOME",
            "APP_URL",
            "RECOVERY_TOKEN",
            "ALLOW_SCALE",
            "WORKLOAD_DB",
            "PYTHONPATH",
            "ANSIBLE_HOME",
        )
        if name in os.environ
    }
    env["ANSIBLE_NOCOLOR"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    command = [
        sys.executable,
        "-m",
        "ansible.cli.playbook",
        "-i",
        "inventory.ini",
        PLAYBOOKS[action],
        "-e",
        json.dumps(
            {"fault_id": fault_id, "ansible_python_interpreter": sys.executable}
        ),
    ]
    try:
        with tempfile.TemporaryDirectory(prefix="cloudline-") as directory:
            env["ANSIBLE_REMOTE_TEMP"] = directory
            env["ANSIBLE_HOME"] = directory
            result = subprocess.run(
                command,
                cwd=ROOT,
                env=env,
                timeout=30,
                check=False,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
    except (OSError, subprocess.TimeoutExpired):
        return "failed"
    return "succeeded" if result.returncode == 0 else "failed"
