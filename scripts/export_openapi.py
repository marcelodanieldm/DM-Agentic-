"""Regenera `openapi.json` en la raíz del repositorio.

Uso: python -m scripts.export_openapi
"""

from __future__ import annotations

import asyncio
import json
import tempfile
from pathlib import Path

from src.config import PROJECT_ROOT, Settings
from src.gateway import create_app


def main() -> None:
    with tempfile.TemporaryDirectory() as workdir:
        app = create_app(Settings(_env_file=None, database_path=str(Path(workdir) / "openapi.db")))
        schema = app.openapi()
        asyncio.run(app.state.http_client.aclose())
    target = PROJECT_ROOT / "openapi.json"
    target.write_text(json.dumps(schema, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"openapi.json actualizado: {len(schema['paths'])} rutas")


if __name__ == "__main__":
    main()
