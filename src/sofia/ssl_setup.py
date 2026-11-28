from __future__ import annotations

import shutil
from pathlib import Path

from . import console
from .config import DeployConfig
from .nginx_setup import install_nginx_ssl
from .system import run


def _certbot_domains(cfg: DeployConfig) -> list[str]:
    domains = [cfg.domain]
    if cfg.www_domain and cfg.www_domain != cfg.domain:
        domains.append(cfg.www_domain)
    return domains


def _run_certbot(cfg: DeployConfig, args_prefix: list[str], domains: list[str]) -> int:
    cmd = [
        "certbot",
        "certonly",
        *args_prefix,
        *sum([["-d", d] for d in domains], []),
        "--email",
        cfg.email,
        "--agree-tos",
        "--non-interactive",
        "--keep-until-expiring",
    ]
    return run(cmd, check=False).returncode


def obtain_ssl(cfg: DeployConfig) -> None:
    if not cfg.enable_ssl:
        console.warn("SSL désactivé — HTTP seulement")
        return

    live = Path(f"/etc/letsencrypt/live/{cfg.domain}/fullchain.pem")
    if live.exists():
        console.log(f"Certificat déjà présent pour {cfg.domain}")
    else:
        if not shutil.which("certbot"):
            console.die("certbot introuvable")

        domains = _certbot_domains(cfg)
        console.log(f"Let's Encrypt : {' + '.join(domains)}")

        rc = _run_certbot(cfg, ["--webroot", "-w", "/var/www/certbot"], domains)
        if rc != 0 and len(domains) > 1:
            console.warn("Échec avec www — nouvelle tentative sur le domaine apex seul…")
            rc = _run_certbot(cfg, ["--webroot", "-w", "/var/www/certbot"], [cfg.domain])

        if rc != 0:
            console.warn("Webroot échoué — tentative standalone…")
            run(["systemctl", "stop", "nginx"], check=False)
            try:
                rc = _run_certbot(
                    cfg,
                    ["--standalone", "--preferred-challenges", "http"],
                    domains,
                )
                if rc != 0 and len(domains) > 1:
                    console.warn("Standalone www échoué — apex seul…")
                    rc = _run_certbot(
                        cfg,
                        ["--standalone", "--preferred-challenges", "http"],
                        [cfg.domain],
                    )
            finally:
                run(["systemctl", "start", "nginx"], check=False)

        if rc != 0 or not live.exists():
            console.die(
                "Certificat SSL introuvable. Vérifiez DNS A/AAAA + ports 80/443, puis relancez."
            )

    # Renouvellement
    units = run(["systemctl", "list-unit-files"], capture=True, check=False)
    if units.returncode == 0 and "certbot.timer" in (units.stdout or ""):
        run(["systemctl", "enable", "--now", "certbot.timer"], check=False)
    else:
        cron = run(["crontab", "-l"], capture=True, check=False)
        existing = cron.stdout if cron.returncode == 0 else ""
        if "certbot renew" not in existing:
            run(
                "(crontab -l 2>/dev/null; echo \"0 3 * * * certbot renew --quiet --deploy-hook 'systemctl reload nginx'\") | crontab -",
                check=False,
            )

    if not live.exists():
        console.die("Certificat SSL introuvable après certbot.")
    install_nginx_ssl(cfg)
