"""Every test starts and ends with the settings Arrawi is installed with, whatever model an earlier test chose."""
import pytest

from arrawi import model


@pytest.fixture(autouse=True)
def usual_settings():
    before = dict(model.SETTINGS)
    yield
    model.SETTINGS.clear()
    model.SETTINGS.update(before)
