"""Integration test configuration - requires VISIBLYAI_API_KEY.

Every test under ``tests/integration/`` gets the ``integration`` marker, so CI
can deselect them with ``-m "not integration"``. A ``pytestmark`` in a
conftest.py does not reach the test modules, hence the collection hook. Without
an API key the tests are additionally skipped.
"""

import os
from pathlib import Path

import pytest

_INTEGRATION_DIR = Path(__file__).resolve().parent

_SKIP_NO_KEY = pytest.mark.skipif(
    not os.environ.get("VISIBLYAI_API_KEY"),
    reason="VISIBLYAI_API_KEY not set - skipping integration tests",
)


def pytest_collection_modifyitems(config, items):
    for item in items:
        path = Path(item.path).resolve()
        if _INTEGRATION_DIR == path or _INTEGRATION_DIR in path.parents:
            item.add_marker(pytest.mark.integration)
            item.add_marker(_SKIP_NO_KEY)
