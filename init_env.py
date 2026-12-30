"""Create a private, local Compose environment without overwriting an existing one."""

import os
from pathlib import Path
import secrets

ROOT = Path(__file__).resolve().parent
SECRET_KEYS = {
    "FAULT_TOKEN",
    "CONTROL_TOKEN",
    "RECOVERY_TOKEN",
    "GRAFANA_ADMIN_PASSWORD",
}


def initialize(root: Path) -> None:
    lines = (root / ".env.example").read_text(encoding="utf-8").splitlines()
    pending = SECRET_KEYS.copy()
    for index, line in enumerate(lines):
        key, separator, value = line.partition("=")
        if key in SECRET_KEYS:
            if key not in pending or not separator or value:
                raise ValueError(f"Expected one empty assignment for {key}")
            lines[index] = f"{key}={secrets.token_hex(32)}"
            pending.remove(key)
    if pending:
        raise ValueError(f"Missing template fields: {', '.join(sorted(pending))}")

    # Exclusive creation also protects an existing symlink. POSIX permissions apply at open.
    fd = os.open(root / ".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as output:
        output.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    try:
        initialize(ROOT)
    except FileExistsError:
        raise SystemExit("Existing .env left unchanged. Review it before rotating credentials.")
    except (ValueError, OSError) as error:
        raise SystemExit(f"Could not initialize .env: {error}")
    print("Created .env with private local credentials. Keep this file out of Git.")
