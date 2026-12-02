import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="logmind_test_")
os.environ.update(ATLAS_NO_ENV_FILE="1", DATABASE_URL=f"sqlite:///{_tmp}/test.db", UPLOAD_DIR=f"{_tmp}/uploads", CACHE_DIR=f"{_tmp}/cache", DATASET_DIR=f"{_tmp}/datasets",
                  EMBEDDINGS_ENABLED="false", RATE_LIMIT_PER_MINUTE="0", HF_TOKEN="test-token-not-real", OLLAMA_ENABLED="false",
                  ADMIN_PASSWORD="admin-test-pass", AUTH_SECRET="test-secret", ALLOW_FAULT_INJECTION="true", LLM_BACKOFF_SECONDS="0",
                  PROJECT_BUDGET_USD="100", USER_DAILY_BUDGET_USD="100")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

SAMPLE = Path(__file__).resolve().parents[1] / "sample_data"


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        r = c.post("/api/auth/login", json={"username": "admin", "password": "admin-test-pass"})
        c.headers["Authorization"] = f"Bearer {r.json()['token']}"
        yield c


@pytest.fixture(scope="session")
def sample_dir():
    return SAMPLE
