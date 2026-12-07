"""Contract karte-1323 v001, milestone 1: CI workflow for the Python tests.

Checks ``.github/workflows/tests.yml``, the ``test`` extra and the pytest markers
in ``pyproject.toml`` and the ``integration`` marker hook in
``tests/integration/conftest.py``. Each detector is also fed a broken probe.
"""

import fnmatch
import os
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "tests.yml"
PYPROJECT = REPO_ROOT / "pyproject.toml"

EXPECTED_BRANCHES = {"develop", "master", "main"}
EXPECTED_PATHS = {
    "**/*.py",
    "src/**",
    "tests/**",
    "pyproject.toml",
    "requirements*.txt",
    "CHANGELOG.md",
    ".github/workflows/tests.yml",
}


def _load(text):
    return yaml.safe_load(text)


def _on(data):
    # PyYAML reads the bare key ``on`` as boolean True.
    return data.get("on", data.get(True)) or {}


def _workflow_text():
    return WORKFLOW.read_text(encoding="utf-8")


def _steps(data):
    return (data.get("jobs") or {}).get("pytest", {}).get("steps") or []


def _trigger_problems(text):
    """Return the names of keys that violate K1.1 (empty list = ok)."""
    data = _load(text)
    problems = []
    if data.get("name") != "Tests":
        problems.append("name")
    on = _on(data)
    if not isinstance(on, dict) or set(on) != {"pull_request"}:
        problems.append("on")
    if "pull_request_target" in text:
        problems.append("pull_request_target")
    pr = on.get("pull_request") if isinstance(on, dict) else None
    if not isinstance(pr, dict) or set(pr.get("branches") or []) != EXPECTED_BRANCHES:
        problems.append("branches")
    job = (data.get("jobs") or {}).get("pytest")
    if not isinstance(job, dict):
        problems.append("jobs.pytest")
        return problems
    timeout = job.get("timeout-minutes")
    if not isinstance(timeout, int) or timeout > 15:
        problems.append("timeout-minutes")
    steps = _steps(data)
    uses = [s.get("uses") for s in steps if s.get("uses")]
    if "actions/checkout@v4" not in uses:
        problems.append("actions/checkout")
    if "actions/setup-python@v5" not in uses:
        problems.append("actions/setup-python")
    py = [s for s in steps if s.get("uses") == "actions/setup-python@v5"]
    if not py or str((py[0].get("with") or {}).get("python-version")) != "3.12":
        problems.append("python-version")
    runs = [s.get("run", "") for s in steps]
    if not any('pip install -e ".[test]"' in r for r in runs):
        problems.append("pip install")
    pytest_runs = [r for r in runs if "pytest" in r]
    if not pytest_runs or not all('-m "not integration"' in r and "-rs" in r for r in pytest_runs):
        problems.append("pytest -m")
    return problems


def _paths(text):
    pr = _on(_load(text)).get("pull_request") or {}
    return pr


def _matches(path, patterns):
    return any(fnmatch.fnmatch(path, p) for p in patterns)


def _concurrency_problems(text):
    data = _load(text)
    conc = data.get("concurrency")
    if not isinstance(conc, dict):
        return ["concurrency"]
    problems = []
    group = str(conc.get("group", ""))
    if "${{ github.workflow }}" not in group or "${{ github.head_ref || github.ref }}" not in group:
        problems.append("concurrency.group")
    if conc.get("cancel-in-progress") is not True:
        problems.append("cancel-in-progress")
    return problems


def _secret_problems(text):
    problems = []
    if "secrets." in text:
        problems.append("secrets.")
    if "VISIBLYAI_API_KEY" in text:
        problems.append("VISIBLYAI_API_KEY")
    data = _load(text)

    def _has_env(node):
        if isinstance(node, dict):
            return "env" in node or any(_has_env(v) for v in node.values())
        if isinstance(node, list):
            return any(_has_env(v) for v in node)
        return False

    if _has_env(data):
        problems.append("env")
    if data.get("permissions") != {"contents": "read"}:
        problems.append("permissions")
    return problems


# --- K1.1 -------------------------------------------------------------------

def test_k1_1_trigger_pull_request():
    """K1.1: tests.yml triggers only on pull_request to develop/master/main and runs pytest."""
    assert WORKFLOW.is_file()
    assert _trigger_problems(_workflow_text()) == []


def test_k1_1_detector_catches_probe():
    """K1.1: Broken probes (pull_request_target, missing develop, pytest without -m) are red."""
    good = _workflow_text()
    probe_target = good.replace("  pull_request:\n", "  pull_request_target:\n", 1)
    assert "pull_request_target" in _trigger_problems(probe_target)
    probe_branches = good.replace("[develop, master, main]", "[master, main]")
    assert "branches" in _trigger_problems(probe_branches)
    probe_marker = good.replace('pytest -m "not integration" -rs', "pytest -rs")
    assert "pytest -m" in _trigger_problems(probe_marker)


# --- K1.2 -------------------------------------------------------------------

def test_k1_2_path_filter():
    """K1.2: Path filter covers Python code, tests and dependency files, not docs or plugins."""
    pr = _paths(_workflow_text())
    assert "paths-ignore" not in pr
    patterns = pr.get("paths") or []
    assert set(patterns) == EXPECTED_PATHS
    for path in ("src/visiblyai_mcp/server.py", "tests/integration/conftest.py",
                 "pyproject.toml", "requirements-dev.txt", "CHANGELOG.md"):
        assert _matches(path, patterns), path
    for path in ("README.md", "docs/contracts/karte-1323_v001.md",
                 "skills/content-nss-optimize/SKILL.md", "plugins/x/manifest.json"):
        assert not _matches(path, patterns), path
    # Negative: a catch-all filter is red.
    probe = {"paths": ["**"]}
    assert set(probe["paths"]) != EXPECTED_PATHS
    assert _matches("README.md", probe["paths"])


# --- K1.3 -------------------------------------------------------------------

def test_k1_3_concurrency_per_branch():
    """K1.3: concurrency group per workflow and branch, cancel-in-progress true."""
    good = _workflow_text()
    assert _concurrency_problems(good) == []
    fixed_group = good.replace(
        "${{ github.workflow }}-${{ github.head_ref || github.ref }}", "tests")
    assert "concurrency.group" in _concurrency_problems(fixed_group)
    assert "cancel-in-progress" in _concurrency_problems(
        good.replace("cancel-in-progress: true", "cancel-in-progress: false"))
    assert "cancel-in-progress" in _concurrency_problems(
        good.replace("cancel-in-progress: true", "cancel-in-progress: 'true'"))
    assert "cancel-in-progress" in _concurrency_problems(
        good.replace("  cancel-in-progress: true\n", ""))
    assert _concurrency_problems("name: Tests\n") == ["concurrency"]


# --- K1.4 -------------------------------------------------------------------

def test_k1_4_manifest_test_extra():
    """K1.4: test extra and markers in pyproject.toml; runtime deps unchanged."""
    tomllib = pytest.importorskip("tomllib")
    data = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    project = data["project"]
    assert project["optional-dependencies"]["test"] == ["pytest>=8,<10", "pyyaml>=6,<7"]
    assert project["dependencies"] == ["mcp[cli]>=1.10.0,<2.0.0", "httpx>=0.25.0"]
    for dep in project["dependencies"]:
        assert not dep.lower().startswith(("pytest", "pyyaml")), dep
    ini = data["tool"]["pytest"]["ini_options"]
    assert "--strict-markers" in ini["addopts"]
    names = {m.split(":", 1)[0].strip() for m in ini["markers"]}
    assert {"integration", "expensive"} <= names


def test_k1_4_unregistered_marker_is_rejected(tmp_path):
    """K1.4: --strict-markers turns an unregistered marker into a collection error."""
    probe = tmp_path / "test_probe_marker.py"
    probe.write_text("import pytest\n\n@pytest.mark.netwrk\ndef test_x():\n    pass\n",
                     encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-m", "pytest", str(probe), "-q", "-p", "no:cacheprovider",
         "-c", str(PYPROJECT), "--rootdir", str(REPO_ROOT)],
        capture_output=True, text=True, timeout=120, cwd=REPO_ROOT,
    )
    assert result.returncode != 0
    assert "netwrk" in result.stdout + result.stderr


# --- K1.5 -------------------------------------------------------------------

def test_k1_5_no_secrets_in_workflow():
    """K1.5: No secrets, no API key, no env, permissions contents: read only."""
    good = _workflow_text()
    assert _secret_problems(good) == []
    with_secret = good.replace(
        "      - name: Run unit tests",
        "      - env:\n          VISIBLYAI_API_KEY: ${{ secrets.VISIBLYAI_API_KEY }}\n"
        "        name: Run unit tests")
    problems = _secret_problems(with_secret)
    assert {"secrets.", "VISIBLYAI_API_KEY", "env"} <= set(problems)
    assert "permissions" in _secret_problems(
        good.replace("permissions:\n  contents: read", "permissions: write-all"))


def _env_without_key():
    env = {k: v for k, v in os.environ.items() if k != "VISIBLYAI_API_KEY"}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def test_k1_5_integration_deselected():
    """K1.5: -m "not integration" collects no item under tests/integration/."""
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider",
         "-m", "not integration"],
        capture_output=True, text=True, timeout=120, cwd=REPO_ROOT, env=_env_without_key(),
    )
    assert result.returncode == 0, result.stdout + result.stderr
    collected = [line for line in result.stdout.splitlines() if "::" in line]
    assert collected, result.stdout
    assert not [line for line in collected if line.startswith("tests/integration/")]
    # Positive control: the integration tests exist and carry the marker.
    only = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider",
         "-m", "integration", "tests/integration"],
        capture_output=True, text=True, timeout=120, cwd=REPO_ROOT, env=_env_without_key(),
    )
    marked = [line for line in only.stdout.splitlines() if "::" in line]
    assert marked and all(line.startswith("tests/integration/") for line in marked)


def test_k1_5_integration_skipped_without_key():
    """K1.5: Without VISIBLYAI_API_KEY the integration suite only skips, exit code 0."""
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/integration", "-q", "-p", "no:cacheprovider"],
        capture_output=True, text=True, timeout=120, cwd=REPO_ROOT, env=_env_without_key(),
    )
    out = result.stdout + result.stderr
    assert result.returncode == 0, out
    assert "skipped" in out
    assert "failed" not in out
    assert "error" not in out.lower()
