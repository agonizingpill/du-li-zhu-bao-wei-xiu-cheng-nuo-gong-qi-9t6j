import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

os.environ['DATABASE_URL'] = 'sqlite:////tmp/lead_orders_test.db'
os.environ['REDIS_URL'] = 'redis://127.0.0.1:6379/9'
os.environ['JWT_SECRET'] = 'test-secret'

import fakeredis  # noqa: E402

import core.queueing as queueing  # noqa: E402

queueing.broker = fakeredis.FakeStrictRedis(decode_responses=True)

import pytest  # noqa: E402

from core.db import engine, metadata  # noqa: E402


@pytest.fixture(autouse=True)
def clean_state():
    metadata.drop_all(engine)
    metadata.create_all(engine)
    queueing.broker.flushall()
    yield


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from core.app import app
    with TestClient(app) as test_client:
        yield test_client
