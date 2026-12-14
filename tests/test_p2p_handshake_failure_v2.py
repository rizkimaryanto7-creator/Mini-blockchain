import socket
import threading
import time

from src.p2p_server_v2 import P2PServerV2
from src.peer_transport_v2 import PeerTransport
from test_node_v2_atomicity_new import NETWORK, make_node
from test_p2p_multiblock_tcp_v2 import free_tcp_port


def wait_until(predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return bool(predicate())


def test_inbound_wrong_network_is_rejected_and_not_registered():
    node, _ = make_node()
    port = free_tcp_port()
    server = P2PServerV2(
        node,
        peer_id="handshake-server",
        host="127.0.0.1",
        port=port,
        timeout=2.0,
    )
    server.start()

    try:
        sock = socket.create_connection(
            ("127.0.0.1", port), timeout=2.0
        )
        with PeerTransport(sock, timeout=2.0) as transport:
            transport.send({
                "version": 1,
                "type": "hello",
                "peer_id": "wrong-network-client",
                "network_id": (
                    "kopi-testnet-1"
                    if NETWORK == "kopi-mainnet-1"
                    else "kopi-mainnet-1"
                ),
                "height": 0,
            })
            response = transport.receive()

        assert response["type"] == "reject"
        assert response["code"] == "WRONG_NETWORK"
        assert "wrong-network-client" not in server.peer_manager.peer_ids()
    finally:
        server.close()


def test_outbound_wrong_handshake_response_cleans_up():
    node, _ = make_node()
    port = free_tcp_port()
    ready = threading.Event()
    errors = []

    def fake_server():
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            listener.setsockopt(
                socket.SOL_SOCKET, socket.SO_REUSEADDR, 1
            )
            listener.bind(("127.0.0.1", port))
            listener.listen(1)
            listener.settimeout(3.0)
            ready.set()

            client, _ = listener.accept()
            with PeerTransport(client, timeout=2.0) as transport:
                hello = transport.receive()
                assert hello["type"] == "hello"

                # Respons sah secara format, tetapi bukan hello.
                transport.send({
                    "version": 1,
                    "type": "reject",
                    "code": "HELLO_REQUIRED",
                    "reason": "Tes respons handshake yang salah",
                })
        except Exception as exc:
            errors.append(exc)
        finally:
            listener.close()

    worker = threading.Thread(target=fake_server, daemon=True)
    worker.start()
    assert ready.wait(timeout=3.0)

    client_server = P2PServerV2(
        node,
        peer_id="handshake-client",
        host="127.0.0.1",
        port=free_tcp_port(),
        timeout=2.0,
    )

    try:
        try:
            client_server.connect_peer("127.0.0.1", port)
        except ConnectionError as exc:
            assert "Handshake peer gagal" in str(exc)
        else:
            raise AssertionError("Handshake yang salah harus ditolak")

        assert not client_server.peer_manager.peer_ids()
        assert client_server._outbound_sessions == {}
        assert wait_until(lambda: not worker.is_alive())
        assert errors == []
    finally:
        client_server.close()
        worker.join(timeout=1.0)
