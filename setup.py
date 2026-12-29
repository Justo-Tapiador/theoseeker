"""Build hook: ship ``config/*.yaml`` inside the wheel.

TheoSeeker reads its YAML registries (settings, prompts, domains, model
catalog) from the repository's ``config/`` directory. An editable install
finds it at the checkout root; a regular wheel needs a copy inside the
package, which ``core/config.py`` falls back to when no checkout is present.
Metadata still lives in ``pyproject.toml``.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py as _build_py


class build_py(_build_py):
    def run(self) -> None:
        super().run()
        source = Path(__file__).resolve().parent / "config"
        target = Path(self.build_lib) / "theoseeker" / "config"
        target.mkdir(parents=True, exist_ok=True)
        for path in sorted(source.glob("*.yaml")):
            shutil.copyfile(path, target / path.name)


setup(cmdclass={"build_py": build_py})
