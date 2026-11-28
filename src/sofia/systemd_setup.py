from __future__ import annotations

import shlex
import time
from pathlib import Path

from . import console
from .config import DeployConfig
from .system import run
from .templates_util import write_rendered


def _start_exec(cfg: DeployConfig) -> str:
    """Build ExecStart line for systemd (no shell unless needed)."""
    if not cfg.node_bin:
        console.die("node_bin non défini — installation Node incomplète")

    cmd = cfg.start_command.strip()
    if cmd.startswith("node "):
        script = cmd[5:].strip()
        # systemd: ExecStart=/path/node script.js [args...]
        parts = [cfg.node_bin, *shlex.split(script)]
        return " ".join(shlex.quote(p) if " " in p else p for p in parts)
    if cmd in {"npm start", "npm run start"}:
        npm = str(Path(cfg.node_bin).parent / "npm")
        if not Path(npm).exists():
            npm = shutil_which_npm()
        return f"{npm} start"
    # Commandes complexes (pnpm, yarn, &&, etc.)
    return f"/bin/bash -lc {shlex.quote(cmd)}"


def shutil_which_npm() -> str:
    import shutil

    return shutil.which("npm") or "npm"


def install_systemd(cfg: DeployConfig) -> None:
    if cfg.serve_mode != "node":
        console.log("Mode static — pas de service systemd applicatif")
        return

    console.log(f"Installation du service systemd {cfg.service_name}…")
    unit = Path(f"/etc/systemd/system/{cfg.service_name}.service")
    write_rendered(
        "app.service.tpl",
        unit,
        {
            "APP_NAME": cfg.app_name,
            "APP_USER": cfg.app_user,
            "APP_GROUP": cfg.app_group,
            "APP_DIR": str(cfg.app_dir),
            "ENV_FILE": str(cfg.env_system),
            "START_EXEC": _start_exec(cfg),
        },
    )
    run(["systemctl", "daemon-reload"])
    run(["systemctl", "enable", cfg.service_name])
    run(["systemctl", "restart", cfg.service_name])
    time.sleep(1)
    status = run(
        ["systemctl", "--no-pager", "--full", "status", cfg.service_name],
        check=False,
    )
    if status.returncode != 0:
        console.warn(
            f"Service {cfg.service_name} pas encore healthy — "
            f"journalctl -u {cfg.service_name} -n 50"
        )
