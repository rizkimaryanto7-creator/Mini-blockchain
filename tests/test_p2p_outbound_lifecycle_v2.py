import time

import pytest

from src.p2p_server_v2 import P2PServerV2
from test_node_v2_atomicity_new import make_node
from test_p2p_multiblock_tcp_v2 import free_tcp_port


def wait_until(predicate, timeout=4.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return bool(predicate())


def test_outbound_peer_duplicate_disconnect_reconnect_and_close():
    node_b, _ = make_node()
    node_c, _ = make_node()

    port_b = free_tcp_port()
    port_c = free_tcp_port()

    server_b = P2PServerV2(
        node_b,
        peer_id="lifecycle-node-b",
        host="127.0.0.1",
        port=port_b,
        timeout=3.0,
    )
    server_c = P2PServerV2(
        node_c,
        peer_id="lifecycle-node-c",
        host="127.0.0.1",
        port=port_c,
        timeout=3.0,
    )

    server_b.start()
    server_c.start()

    try:
        # 1. Buat sesi outbound pertama.
        assert server_b.connect_peer("127.0.0.1", port_c) == (
            "lifecycle-node-c"
        )

        assert wait_until(
            lambda: "lifecycle-node-c"
            in server_b.peer_manager.peer_ids()
        )
        assert wait_until(
            lambda: "lifecycle-node-b"
            in server_c.peer_manager.peer_ids()
        )

        old_transport, old_worker = (
            server_b._outbound_sessions["lifecycle-node-c"]
        )

        # 2. Koneksi kedua dengan peer ID yang sama harus ditolak.
        with pytest.raises(ValueError, match="Peer sudah terdaftar"):
            server_b.connect_peer("127.0.0.1", port_c)

        # Kegagalan sesi kedua tidak boleh merusak sesi pertama.
        assert server_b.peer_manager.peer_ids().count(
            "lifecycle-node-c"
        ) == 1

        current = server_b._outbound_sessions["lifecycle-node-c"]
        assert current[0] is old_transport
        assert current[1] is old_worker
        assert old_worker.is_alive()

        # 3. Simulasikan putusnya koneksi outbound.
        old_transport.close()

        assert wait_until(
            lambda: "lifecycle-node-c"
            not in server_b.peer_manager.peer_ids()
        )
        assert wait_until(
            lambda: "lifecycle-node-c"
            not in server_b._outbound_sessions
        )
        assert wait_until(lambda: not old_worker.is_alive())

        # Tunggu sampai sisi server C membersihkan koneksi lamanya.
        assert wait_until(
            lambda: "lifecycle-node-b"
            not in server_c.peer_manager.peer_ids()
        )

        # 4. Peer ID yang sama harus bisa tersambung kembali.
        assert server_b.connect_peer("127.0.0.1", port_c) == (
            "lifecycle-node-c"
        )

        assert wait_until(
            lambda: "lifecycle-node-c"
            in server_b._outbound_sessions
        )
        assert wait_until(
            lambda: "lifecycle-node-b"
            in server_c.peer_manager.peer_ids()
        )

        new_transport, new_worker = (
            server_b._outbound_sessions["lifecycle-node-c"]
        )
        assert new_transport is not old_transport
        assert new_worker is not old_worker
        assert new_worker.is_alive()

        # 5. Shutdown harus menghentikan thread outbound.
        server_b.close()
        assert wait_until(lambda: not new_worker.is_alive())
        assert "lifecycle-node-c" not in server_b.peer_manager.peer_ids()

    finally:
        server_b.close()
        server_c.close()
