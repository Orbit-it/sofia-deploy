from __future__ import annotations

import os
import shlex
import shutil
import stat
from pathlib import Path

from . import console
from .config import DeployConfig
from .system import run


def _chown_tree(path: Path, user: str, group: str) -> None:
    try:
        import grp
        import pwd

        uid = pwd.getpwnam(user).pw_uid
        gid = grp.getgrnam(group).gr_gid
    except KeyError:
        return
    for root, dirs, files in os.walk(path):
        try:
            os.chown(root, uid, gid)
        except FileNotFoundError:
            continue
        for name in dirs + files:
            try:
                os.chown(os.path.join(root, name), uid, gid)
            except FileNotFoundError:
                continue


def resolve_static_root(app_dir: Path, preferred: str = "") -> str:
    """Après build Angular/Vite/React, trouver le dossier qui contient index.html."""
    candidates: list[Path] = []
    if preferred:
        candidates.append(app_dir / preferred)
    candidates.extend(
        [
            app_dir / "dist",
            *sorted(app_dir.glob("dist/*/browser")),
            *sorted(app_dir.glob("dist/*")),
            app_dir / "build",
            app_dir / "out",
        ]
    )
    seen: set[Path] = set()
    for cand in candidates:
        try:
            cand = cand.resolve()
        except OSError:
            continue
        if cand in seen or not cand.is_dir():
            continue
        seen.add(cand)
        if (cand / "index.html").exists():
            return str(cand.relative_to(app_dir)) if cand.is_relative_to(app_dir) else str(cand)
    return preferred or "dist"


def publish_static_to_www(cfg: DeployConfig) -> Path:
    """
    Copie les fichiers statiques vers /var/www/<app>.
    Évite les 403 nginx quand le build est sous /home/<user> (souvent 700).
    """
    assert cfg.app_dir is not None
    src = cfg.static_path
    if not (src / "index.html").exists():
        console.die(f"index.html introuvable dans {src}")

    dest = Path(f"/var/www/{cfg.app_name}")
    console.log(f"Publication statique {src} → {dest}")
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(src, dest)

    # Droits lisibles par nginx (user nginx/www-data)
    for root, dirs, files in os.walk(dest):
        os.chmod(root, 0o755)
        for name in files:
            os.chmod(Path(root) / name, 0o644)
    return dest


def build_app(cfg: DeployConfig) -> None:
    app = cfg.app_dir
    assert app is not None
    console.log(f"Build dans {app}…")
    _chown_tree(app, cfg.app_user, cfg.app_group)

    if cfg.skip_build:
        console.warn("skip_build — build ignoré")
    else:
        user = cfg.app_user if cfg.app_user != "root" else None
        quoted = shlex.quote(str(app))
        run(
            ["bash", "-lc", f"cd {quoted} && ({cfg.build_command})"],
            user=user,
        )

    if cfg.serve_mode == "static":
        # Re-détecter le vrai dossier (ex: dist/brainup/browser après ng build)
        cfg.static_root = resolve_static_root(app, cfg.static_root)
        index = cfg.static_path / "index.html"
        if not index.exists():
            console.die(
                f"Build incomplet : {index} manquant. "
                "Vérifiez static_root / build_command."
            )
        console.log(f"Static root OK : {cfg.static_path}")
        # Publier hors de /home pour que nginx puisse lire
        cfg.nginx_root = publish_static_to_www(cfg)
    else:
        # Mode node : vérifier un build Angular typique si présent
        browser = list(app.glob("dist/*/browser/index.html"))
        if browser:
            console.log(f"Build Angular détecté : {browser[0].parent}")
        elif (app / "dist").is_dir():
            console.log(f"Dossier dist présent : {app / 'dist'}")
