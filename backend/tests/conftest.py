import os
import pytest

# Set required env vars before any app module is imported
os.environ.setdefault("OPENAI_API_KEY", "sk-test-key")
os.environ.setdefault("SESSION_SECRET", "test-secret-do-not-use-in-prod-xx")
os.environ.setdefault("DATABASE_URL", "postgresql://meridian:meridian@localhost:5432/meridian")


@pytest.fixture
def anyio_backend():
    return "asyncio"
