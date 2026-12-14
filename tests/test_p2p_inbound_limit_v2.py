import socket
import time

from src.p2p_server_v2 import P2PServerV2
from test_node_v2_atomicity_new import make_node
from test_p2p_multiblock_tcp_v2 import free_tcp_port


def wait_until(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return bool(predicate())


def test_inbound_connection_limit_rejects_excess_and_releases_slot():
    node, _ = make_node()
    server = P2PServerV2(
        node,
        peer_id="inbound-limit-server",
        host="127.0.0.1",
        port=free_tcp_port(),
        timeout=5.0,
    )
    sockets = []
    excess = None
    server.start()

    try:
        # Penuhi seluruh 32 slot dengan koneksi tanpa handshake.
        for _ in range(32):
            sock = socket.create_connection(
                ("127.0.0.1", server.port), timeout=3.0
            )
            sock.settimeout(3.0)
            sockets.append(sock)

        assert wait_until(
            lambda: server._inbound_slots._value == 0
        ), "32 koneksi belum menempati seluruh slot"

        # Koneksi berikutnya harus ditutup oleh accept loop.
        excess = socket.create_connection(
            ("127.0.0.1", server.port), timeout=3.0
        )
        excess.settimeout(3.0)

        assert wait_until(
            lambda: server._inbound_slots._value == 0
        )

        assert wait_until(
            lambda: _is_closed_by_peer(excess),
            timeout=4.0,
        ), "Koneksi berlebih tidak ditutup"

        # Tutup satu koneksi aktif dan pastikan slot kembali tersedia.
        sockets[0].close()
        sockets[0] = None

        def slot_available():
            if server._inbound_slots.acquire(blocking=False):
                server._inbound_slots.release()
                return True
            return False

        assert wait_until(slot_available), "Slot tidak dilepaskan"

    finally:
        if excess is not None:
            excess.close()

        for sock in sockets:
            if sock is not None:
                sock.close()

        server.close()


def _is_closed_by_peer(sock):
    try:
        return sock.recv(1) == b""
    except (ConnectionResetError, BrokenPipeError):
        return True
    except socket.timeout:
        return False
