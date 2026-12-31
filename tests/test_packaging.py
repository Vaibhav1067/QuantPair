import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_pyproject_and_requirements_list_the_same_runtime_packages():
    listed = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
    required = (ROOT / "requirements.txt").read_text(encoding="utf-8").split()
    dev = ("pytest", "ruff")
    assert sorted(listed) == sorted(r for r in required if not r.startswith(dev))
