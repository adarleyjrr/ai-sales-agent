import pytest

from .fakes import Chat


@pytest.fixture
def chat():
    return Chat()
