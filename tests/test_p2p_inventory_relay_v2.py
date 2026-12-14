import socket

from src.p2p_server_v2 import P2PServerV2
from src.peer_transport_v2 import PeerTransport
from src.wire_format_v2 import block_to_wire

from test_node_v2_atomicity_new import (
    NETWORK,
    GENESIS,
    KEY_A,
    ADDR_A,
    ADDR_B,
    make_node,
    make_signed_tx,
    make_block,
)

from test_p2p_multiblock_tcp_v2 import free_tcp_port


PROTOCOL_VERSION = 1


def message(msg_type, **fields):
    return {
        "version": PROTOCOL_VERSION,
        "type": msg_type,
        **fields,
    }


def connect_peer(port, peer_id):
    sock = socket.create_connection(
        ("127.0.0.1", port),
        timeout=3.0,
    )
    transport = PeerTransport(sock, timeout=3.0)

    transport.send(message(
        "hello",
        peer_id=peer_id,
        network_id=NETWORK,
        height=0,
    ))

    response = transport.receive()
    assert response["type"] == "hello"

    return transport


def test_inventory_get_data_block_acceptance_over_tcp():
    receiver, utxos = make_node()

    tx = make_signed_tx(
        GENESIS, 100, 90, ADDR_B, KEY_A, ADDR_A
    )
    block = make_block(0, "00" * 32, 100, tx)
    block_hash = block.hash_hex()

    port = free_tcp_port()
    server = P2PServerV2(
        receiver,
        peer_id="kopi-inventory-server",
        host="127.0.0.1",
        port=port,
        timeout=3.0,
    )

    server.start()
    transport = None

    try:
        transport = connect_peer(
            port,
            "kopi-inventory-client",
        )

        transport.send(message(
            "inventory",
            items=[{
                "kind": "block",
                "hash": block_hash,
            }],
        ))

        ack = transport.receive()
        assert ack["type"] == "inventory_ack"
        assert ack["accepted_count"] == 1

        request = transport.receive()
        assert request["type"] == "get_data"
        assert request["kind"] == "block"
        assert request["item_hash"] == block_hash

        transport.send(message(
            "block",
            block_hash=block_hash,
            payload=block_to_wire(block),
        ))

        # Pesan berikutnya diproses setelah blok diterima.
        transport.send(message("get_tip"))
        tip = transport.receive()

        assert tip["type"] == "tip"
        assert tip["height"] == 0
        assert tip["block_hash"] == block_hash

        assert receiver.chain.height() == 0
        assert receiver.chain.tip().hash_hex() == block_hash
        assert utxos.get(GENESIS) is None

    finally:
        if transport is not None:
            transport.close()
        server.close()


def test_unsolicited_block_is_rejected_over_tcp():
    receiver, _ = make_node()

    tx = make_signed_tx(
        GENESIS, 100, 90, ADDR_B, KEY_A, ADDR_A
    )
    block = make_block(0, "00" * 32, 100, tx)

    port = free_tcp_port()
    server = P2PServerV2(
        receiver,
        peer_id="kopi-unsolicited-server",
        host="127.0.0.1",
        port=port,
        timeout=3.0,
    )

    server.start()
    transport = None

    try:
        transport = connect_peer(
            port,
            "kopi-unsolicited-client",
        )

        transport.send(message(
            "block",
            block_hash=block.hash_hex(),
            payload=block_to_wire(block),
        ))

        response = transport.receive()

        assert response["type"] == "reject"
        assert response["code"] == "UNSOLICITED_BLOCK"
        assert receiver.chain.height() == -1
        assert receiver.chain.tip() is None

    finally:
        if transport is not None:
            transport.close()
        server.close()

def test_failed_block_can_be_requested_again_over_tcp():
    receiver, _ = make_node()

    tx = make_signed_tx(
        GENESIS, 100, 90, ADDR_B, KEY_A, ADDR_A
    )

    # Struktur blok valid, tetapi previous_hash salah untuk blok pertama.
    block = make_block(0, "ff" * 32, 100, tx)
    block_hash = block.hash_hex()
    inventory = [{
        "kind": "block",
        "hash": block_hash,
    }]

    port = free_tcp_port()
    server = P2PServerV2(
        receiver,
        peer_id="kopi-retry-server",
        host="127.0.0.1",
        port=port,
        timeout=3.0,
    )

    server.start()
    transport = None

    try:
        transport = connect_peer(
            port,
            "kopi-retry-client",
        )

        # Percobaan pertama.
        transport.send(message("inventory", items=inventory))
        assert transport.receive()["type"] == "inventory_ack"

        request = transport.receive()
        assert request["type"] == "get_data"
        assert request["item_hash"] == block_hash

        transport.send(message(
            "block",
            block_hash=block_hash,
            payload=block_to_wire(block),
        ))

        rejection = transport.receive()
        assert rejection["type"] == "reject"
        assert rejection["code"] == "INVALID_BLOCK"

        # Percobaan kedua: inventory yang sama harus meminta ulang blok.
        transport.send(message("inventory", items=inventory))
        assert transport.receive()["type"] == "inventory_ack"

        retry_request = transport.receive()
        assert retry_request["type"] == "get_data"
        assert retry_request["kind"] == "block"
        assert retry_request["item_hash"] == block_hash

        # Blok gagal tidak boleh mengubah rantai lokal.
        assert receiver.chain.height() == -1
        assert receiver.chain.tip() is None

    finally:
        if transport is not None:
            transport.close()
        server.close()



def test_three_node_inventory_relay_over_tcp():
    import time

    node_b, _ = make_node()
    node_c, _ = make_node()

    tx = make_signed_tx(
        GENESIS, 100, 90, ADDR_B, KEY_A, ADDR_A
    )
    block = make_block(0, "00" * 32, 100, tx)
    block_hash = block.hash_hex()

    port_b = free_tcp_port()
    port_c = free_tcp_port()

    server_b = P2PServerV2(
        node_b,
        peer_id="kopi-node-b",
        host="127.0.0.1",
        port=port_b,
        timeout=3.0,
    )
    server_c = P2PServerV2(
        node_c,
        peer_id="kopi-node-c",
        host="127.0.0.1",
        port=port_c,
        timeout=3.0,
    )

    server_b.start()
    server_c.start()

    peer_a = None

    try:
        # Peer A tersambung ke Node B.
        peer_a = connect_peer(port_b, "kopi-node-a")

        # Node B membuka sesi keluar resmi menuju Node C.
        remote_peer_id = server_b.connect_peer(
            "127.0.0.1",
            port_c,
        )
        assert remote_peer_id == "kopi-node-c"

        # Tunggu sampai server Node C mendaftarkan koneksi B.
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            if "kopi-node-b" in server_c.peer_manager.peer_ids():
                break
            time.sleep(0.01)
        assert "kopi-node-b" in server_c.peer_manager.peer_ids()

        # Node B harus memiliki blok valid sebelum mengumumkannya.
        node_b.accept_block(
            block,
            max_timestamp=0xFFFFFFFF,
        )

        sent = server_b.broadcast_block(block_hash)

        assert "kopi-node-a" in sent
        assert "kopi-node-c" in sent

        # Peer A menerima inventory dari Node B.
        inventory_a = peer_a.receive()
        assert inventory_a["type"] == "inventory"
        assert inventory_a["items"][0]["hash"] == block_hash

        # Sesi keluar Node B menangani get_data secara otomatis.
        # Tidak ada pembacaan manual atau koneksi fetch kedua.
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            if node_c.chain.height() == 0:
                break
            time.sleep(0.01)

        assert node_c.chain.height() == 0
        assert node_c.chain.tip().hash_hex() == block_hash

    finally:
        if peer_a is not None:
            peer_a.close()

        server_b.close()
        server_c.close()
