"""Command line: `animstudio serve` (web app) and `animstudio check` (installation check).
Messages are in French."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

from animstudio.core.config import env_file_path, load_config, secret


def check() -> int:
    ok = True
    try:
        cfg = load_config()
    except Exception as e:  # shown as is: the user fixes config.yaml
        print(f"✗ config.yaml illisible : {e}")
        return 1
    print(f"✓ config.yaml chargé ({cfg.root})")
    print(f"• mode mock : {'activé (aucun appel payant)' if cfg.mock else 'désactivé (appels payants possibles)'}")
    env = env_file_path(cfg)
    if env and env.is_file():
        print(f"✓ fichier env : {env}")
    else:
        print(f"✗ fichier env introuvable : {env}")
        ok = False
    for name in ("ANTHROPIC_API_KEY", "RUNPOD_API_KEY"):
        present = bool(secret(cfg, name))
        print(f"{'✓' if present else '✗'} {name} {'présente' if present else 'absente'}")
        ok &= present or cfg.mock
    for exe in ("ffmpeg", "ffprobe"):
        path = shutil.which(exe)
        if path:
            first = subprocess.run([path, "-version"], capture_output=True, text=True).stdout.splitlines()[:1]
            print(f"✓ {exe} : {first[0] if first else path}")
        else:
            print(f"✗ {exe} introuvable dans le PATH")
            ok = False
    print(f"• modèle LLM : {cfg.llm.model} (effort {cfg.llm.effort})")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    # Windows consoles default to cp1252, which cannot print the check marks.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="animstudio", description="AnimStudio, générateur de dessins animés")
    sub = parser.add_subparsers(dest="cmd", required=True)
    serve = sub.add_parser("serve", help="lancer l'application web")
    serve.add_argument("--port", type=int, default=None)
    serve.add_argument("--no-reload", action="store_true",
                       help="ne pas recharger le serveur quand le code change (rechargement actif par défaut)")
    sub.add_parser("check", help="vérifier l'installation")
    args = parser.parse_args(argv)

    if args.cmd == "check":
        return check()
    import uvicorn

    cfg = load_config()
    port = args.port or cfg.server.port
    print(f"AnimStudio sur http://{cfg.server.host}:{port}  (mock : {'oui' if cfg.mock else 'non'})")
    backend = str(Path(__file__).resolve().parent)
    # Reload on code changes by default, watching only the backend (not storage/ or output/).
    uvicorn.run("animstudio.main:create_app", factory=True, host=cfg.server.host, port=port,
                reload=not args.no_reload, reload_dirs=[backend] if not args.no_reload else None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
