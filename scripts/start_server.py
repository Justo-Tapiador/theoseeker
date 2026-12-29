#!/usr/bin/env python3
"""Start the TheoSeeker workbench (local web UI).

Binds to 127.0.0.1 by default — this is a single-user local application.
The API is available under /api/docs (OpenAPI).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Allow running from a source checkout without installing.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import uvicorn  # noqa: E402

from theoseeker.core.config import get_settings  # noqa: E402
from theoseeker.web.app import create_app  # noqa: E402


def main() -> None:
    settings = get_settings()
    host = os.environ.get("THEOSEEKER_WEB_HOST", settings.web.host)
    port = int(os.environ.get("THEOSEEKER_WEB_PORT", str(settings.web.port)))

    app = create_app(settings)
    print(f"\n  TheoSeeker workbench → http://{host}:{port}\n")
    print("  - Dark-themed local UI: create projects, run experiments, steer research")
    print("  - OpenAPI docs:        /api/docs")
    print("  - Mock provider works with no API key; configure your engine in Settings")
    print("  - Graphs page: /graphs   |  OpenAPI docs: /api/docs\n")
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
