"""No analysis test can reach the network: the guard in ``conftest.py`` refuses every connection."""

from __future__ import annotations

import socket
import urllib.request

import pytest

from tests.analysis.conftest import LOOPBACK, NetworkGuard, NetworkRefusedError

#: An address from the range kept for documentation (RFC 5737): no machine answers there.
ELSEWHERE = ("192.0.2.1", 80)


def test_a_connection_from_an_analysis_test_is_refused(no_network: NetworkGuard) -> None:
    with pytest.raises(NetworkRefusedError):
        socket.create_connection(ELSEWHERE, timeout=1)

    assert no_network.refused == [ELSEWHERE]


def test_connect_ex_is_refused_too() -> None:
    with (
        socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock,
        pytest.raises(NetworkRefusedError),
    ):
        sock.connect_ex(ELSEWHERE)


def test_an_http_request_from_an_analysis_test_is_refused() -> None:
    with pytest.raises(OSError, match="may not connect"):
        urllib.request.urlopen(f"http://{ELSEWHERE[0]}/", timeout=1)


def test_loopback_is_refused_until_a_test_asks_for_it(no_network: NetworkGuard) -> None:
    with socket.create_server((LOOPBACK, 0)) as server:
        address = (LOOPBACK, server.getsockname()[1])
        with pytest.raises(NetworkRefusedError):
            socket.create_connection(address, timeout=1)

        no_network.allow_loopback()

        with socket.create_connection(address, timeout=1) as connected:
            assert connected.getpeername() == address


def test_allowing_loopback_lets_no_other_address_through(no_network: NetworkGuard) -> None:
    no_network.allow_loopback()

    with pytest.raises(NetworkRefusedError):
        socket.create_connection(ELSEWHERE, timeout=1)
    with pytest.raises(NetworkRefusedError):
        no_network.check(socket.AF_INET6, ("::1", 80, 0, 0))
