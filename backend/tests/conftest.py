import io
import os
import tempfile

# Must be set before the app is imported: settings are read at import time.
os.environ["PQG_STORAGE_DIR"] = tempfile.mkdtemp(prefix="pqg-test-")

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import app


@pytest.fixture(scope="session")
def client():
    return TestClient(app)


def make_image_bytes(fmt="PNG", size=(200, 100), color=(255, 255, 255)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format=fmt)
    return buf.getvalue()
