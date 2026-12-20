import socket

import pytest
import pytest_socket


def test_package_imports_without_service_configuration() -> None:
    import ai_sales_agent

    assert ai_sales_agent.__name__ == "ai_sales_agent"


def test_routine_tests_block_network_sockets() -> None:
    with pytest.raises(pytest_socket.SocketBlockedError):
        socket.socket().close()
