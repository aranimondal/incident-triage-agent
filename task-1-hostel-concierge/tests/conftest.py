import os
import pytest
@pytest.fixture(autouse=True)
def fixed_demo_time(monkeypatch):
    monkeypatch.setenv("HOSTEL_DEMO_TIME","2026-12-03T08:00:00+05:30")
