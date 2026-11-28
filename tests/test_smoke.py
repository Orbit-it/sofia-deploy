"""Smoke tests — no root / no network required."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from sofia.build import resolve_static_root
from sofia.config import DeployConfig
from sofia.detect import detect_project
from sofia.deploy import _env_line


class DetectTests(unittest.TestCase):
    def _pkg(self, tmp: Path, data: dict, sub: str | None = None) -> Path:
        root = tmp / (sub or ".")
        if sub:
            root.mkdir(parents=True)
        (root if sub else tmp).joinpath("package.json").write_text(json.dumps(data), encoding="utf-8")
        return tmp

    def test_detect_vite(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._pkg(root, {"dependencies": {"vite": "5.0.0"}, "scripts": {"build": "vite build"}})
            h = detect_project(root)
            self.assertEqual(h.framework, "vite")
            self.assertEqual(h.serve_mode, "static")
            self.assertEqual(h.static_root, "dist")

    def test_detect_angular_with_server(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            backend = root / "backend"
            backend.mkdir()
            (backend / "package.json").write_text(
                json.dumps(
                    {
                        "dependencies": {"@angular/core": "18.0.0"},
                        "scripts": {
                            "start": "ng serve",
                            "server": "node server/server.js",
                            "prod": "ng build && node server/server.js",
                        },
                    }
                ),
                encoding="utf-8",
            )
            (backend / "server").mkdir()
            (backend / "server" / "server.js").write_text("//", encoding="utf-8")
            h = detect_project(root)
            self.assertEqual(h.framework, "angular")
            self.assertEqual(h.serve_mode, "node")
            self.assertEqual(h.app_dir, backend)
            self.assertTrue(h.start_command.startswith("node "))
            self.assertNotIn("ng serve", h.start_command)

    def test_detect_react_cra(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._pkg(
                root,
                {"dependencies": {"react": "18.0.0", "react-scripts": "5.0.0"}, "scripts": {"build": "react-scripts build"}},
            )
            h = detect_project(root)
            self.assertEqual(h.framework, "react")
            self.assertEqual(h.serve_mode, "static")
            self.assertEqual(h.static_root, "build")


class BuildHelpersTests(unittest.TestCase):
    def test_resolve_angular_browser(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            app = Path(d)
            browser = app / "dist" / "brainup" / "browser"
            browser.mkdir(parents=True)
            (browser / "index.html").write_text("<html></html>", encoding="utf-8")
            self.assertEqual(resolve_static_root(app, "dist"), "dist/brainup/browser")


class ConfigTests(unittest.TestCase):
    def test_slug_and_www(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "package.json").write_text("{}", encoding="utf-8")
            cfg = DeployConfig(project_root=root, domain="example.com", app_name="My App!", email="a@b.c")
            self.assertEqual(cfg.app_name, "my-app")
            self.assertEqual(cfg.www_domain, "www.example.com")

    def test_env_line_quotes(self) -> None:
        self.assertEqual(_env_line("PORT", "3000"), "PORT=3000")
        self.assertIn('PASSWORD="a b"', _env_line("PASSWORD", "a b"))


if __name__ == "__main__":
    unittest.main()
