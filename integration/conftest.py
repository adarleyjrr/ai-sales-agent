import os

import pytest
from psycopg.conninfo import conninfo_to_dict

from ai_sales_agent.adapters.postgres import Postgres


@pytest.fixture
def store():
    test = os.environ.get("TEST_DATABASE_URL")
    app = os.environ.get("DATABASE_URL")
    if not test or not app:
        pytest.fail("Separate application and test URLs required")
    name = conninfo_to_dict(test).get("dbname", "")
    if (
        not isinstance(name, str)
        or not name.endswith("_test")
        or name == conninfo_to_dict(app).get("dbname")
    ):
        pytest.fail("Refusing non-test database")
    return Postgres(test, 1)
