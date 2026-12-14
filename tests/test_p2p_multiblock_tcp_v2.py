import socket
import pytest

from src.peer_protocol_v2 import (
    MAX_CHAINWORK,
    MAX_CHAINWORK_DIGITS,
    validate_chainwork,
    validate_message,
)
from src.sync_manager_v2 import SyncManagerV2, SyncError

from src.block_v2 import BlockV2
from src.coinbase_v2 import CoinbaseV2
from src.consensus_v2 import (
    BlockHeader,
    TEST_POW_LIMIT_BITS,
    merkle_root,
)
from src.p2p_server_v2 import P2PServerV2, fetch_and_accept_block, sync_from_peer
from src.peer_transport_v2 import PeerTransport
from src.subsidy_v1 import block_subsidy
from src.transaction_v2 import OutPoint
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


def free_tcp_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def make_coinbase_block(height, previous_hash, timestamp):
    coinbase = CoinbaseV2(
        network_id=NETWORK,
        height=height,
        miner_address=ADDR_B,
        subsidy=block_subsidy(height),
        fees=0,
    )
    transactions = (coinbase,)
    txids = [tx.txid() for tx in transactions]

    header = BlockHeader(
        version=1,
        previous_hash=previous_hash,
        merkle_root_hash=merkle_root(txids),
        timestamp=timestamp,
        bits=TEST_POW_LIMIT_BITS,
        nonce=0,
    )

    if not header.mine(TEST_POW_LIMIT_BITS, max_nonce=100000):
        raise RuntimeError("Gagal menambang blok coinbase untuk tes")

    return BlockV2(
        height=height,
        header=header,
        txids=txids,
        transactions=transactions,
    )


def test_fetch_two_consecutive_blocks_over_tcp():
    receiver, utxos = make_node()

    tx = make_signed_tx(
        GENESIS, 100, 90, ADDR_B, KEY_A, ADDR_A
    )
    first = make_block(0, "00" * 32, 100, tx)

    second = make_coinbase_block(
        1, first.hash_hex(), 101
    )

    # Peer pengirim menyediakan dua blok untuk permintaan berdasarkan hash.
    sender, _ = make_node()
    sender.chain.blocks = [first, second]

    port = free_tcp_port()
    server = P2PServerV2(
        sender,
        peer_id="kopi-multiblock-server",
        host="127.0.0.1",
        port=port,
        timeout=3.0,
    )

    server.start()
    try:
        fees_first = fetch_and_accept_block(
            receiver,
            "127.0.0.1",
            port,
            first.hash_hex(),
            peer_id="kopi-multiblock-client",
            max_timestamp=100,
            timeout=3.0,
        )

        assert fees_first == 10
        assert receiver.chain.height() == 0
        assert receiver.chain.tip().hash_hex() == first.hash_hex()

        fees_second = fetch_and_accept_block(
            receiver,
            "127.0.0.1",
            port,
            second.hash_hex(),
            peer_id="kopi-multiblock-client",
            max_timestamp=101,
            timeout=3.0,
        )

        assert fees_second == 0
        assert receiver.chain.height() == 1
        assert [
            block.hash_hex() for block in receiver.chain.blocks
        ] == [first.hash_hex(), second.hash_hex()]
        assert receiver.chain.tip().hash_hex() == second.hash_hex()

        # Transaksi blok pertama menghabiskan UTXO awal.
        assert utxos.get(GENESIS) is None

        # Coinbase blok kedua menciptakan UTXO sebesar subsidinya.
        reward = utxos.get(OutPoint(second.txids[0], 0))
        assert reward is not None
        assert reward.amount == block_subsidy(1)
        assert utxos.issued_supply == 100 + block_subsidy(1)
    finally:
        server.close()


def test_invalid_second_block_over_tcp_preserves_receiver_state():
    receiver, utxos = make_node()

    tx = make_signed_tx(
        GENESIS, 100, 90, ADDR_B, KEY_A, ADDR_A
    )
    first = make_block(0, "00" * 32, 100, tx)

    # Blok kedua sengaja menunjuk ke hash yang salah.
    invalid_second = make_coinbase_block(
        1, "ff" * 32, 101
    )

    sender, _ = make_node()
    sender.chain.blocks = [first, invalid_second]

    port = free_tcp_port()
    server = P2PServerV2(
        sender,
        peer_id="kopi-invalid-block-server",
        host="127.0.0.1",
        port=port,
        timeout=3.0,
    )

    server.start()
    try:
        fetch_and_accept_block(
            receiver,
            "127.0.0.1",
            port,
            first.hash_hex(),
            peer_id="kopi-invalid-block-client",
            max_timestamp=100,
            timeout=3.0,
        )

        blocks_before = [
            block.hash_hex() for block in receiver.chain.blocks
        ]
        entries_before = utxos._entries.copy()
        supply_before = utxos.issued_supply

        try:
            fetch_and_accept_block(
                receiver,
                "127.0.0.1",
                port,
                invalid_second.hash_hex(),
                peer_id="kopi-invalid-block-client",
                max_timestamp=101,
                timeout=3.0,
            )
        except ValueError:
            pass
        else:
            raise AssertionError("Blok dengan previous_hash salah diterima")

        assert [
            block.hash_hex() for block in receiver.chain.blocks
        ] == blocks_before
        assert receiver.chain.height() == 0
        assert utxos._entries == entries_before
        assert utxos.issued_supply == supply_before
    finally:
        server.close()


def test_get_data_returns_requested_block_over_tcp():
    tx = make_signed_tx(GENESIS, 100, 90, ADDR_B, KEY_A, ADDR_A)
    block = make_block(0, "00" * 32, 100, tx)

    sender, _ = make_node()
    sender.chain.blocks = [block]

    port = free_tcp_port()
    server = P2PServerV2(
        sender,
        peer_id="kopi-get-data-server",
        host="127.0.0.1",
        port=port,
        timeout=3.0,
    )
    server.start()

    try:
        import socket

        sock = socket.create_connection(("127.0.0.1", port), timeout=3.0)
        with PeerTransport(sock, timeout=3.0) as transport:
            transport.send({
                "version": 1,
                "type": "hello",
                "peer_id": "kopi-get-data-client",
                "network_id": NETWORK,
                "height": 0,
            })
            hello = transport.receive()
            assert hello["type"] == "hello"

            transport.send({
                "version": 1,
                "type": "get_data",
                "kind": "block",
                "item_hash": block.hash_hex(),
            })
            response = transport.receive()

        assert response["type"] == "block"
        assert response["block_hash"] == block.hash_hex()
        assert isinstance(response["payload"], dict)
    finally:
        server.close()


def test_get_data_unknown_block_returns_reject():
    sender, _ = make_node()
    port = free_tcp_port()
    server = P2PServerV2(
        sender,
        peer_id="kopi-get-data-missing-server",
        host="127.0.0.1",
        port=port,
        timeout=3.0,
    )
    server.start()

    try:
        import socket

        sock = socket.create_connection(("127.0.0.1", port), timeout=3.0)
        with PeerTransport(sock, timeout=3.0) as transport:
            transport.send({
                "version": 1,
                "type": "hello",
                "peer_id": "kopi-get-data-missing-client",
                "network_id": NETWORK,
                "height": 0,
            })
            assert transport.receive()["type"] == "hello"

            transport.send({
                "version": 1,
                "type": "get_data",
                "kind": "block",
                "item_hash": "ab" * 32,
            })
            response = transport.receive()

        assert response["type"] == "reject"
        assert response["code"] == "BLOCK_NOT_FOUND"
    finally:
        server.close()


def test_get_data_transaction_returns_explicit_reject():
    sender, _ = make_node()
    port = free_tcp_port()
    server = P2PServerV2(
        sender,
        peer_id="kopi-get-data-tx-server",
        host="127.0.0.1",
        port=port,
        timeout=3.0,
    )
    server.start()

    try:
        import socket

        sock = socket.create_connection(("127.0.0.1", port), timeout=3.0)
        with PeerTransport(sock, timeout=3.0) as transport:
            transport.send({
                "version": 1,
                "type": "hello",
                "peer_id": "kopi-get-data-tx-client",
                "network_id": NETWORK,
                "height": 0,
            })
            assert transport.receive()["type"] == "hello"

            transport.send({
                "version": 1,
                "type": "get_data",
                "kind": "transaction",
                "item_hash": "cd" * 32,
            })
            response = transport.receive()

        assert response["type"] == "reject"
        assert response["code"] == "TRANSACTION_NOT_FOUND"
    finally:
        server.close()


def test_persistent_batch_sync_uses_one_tcp_connection(monkeypatch):
    import src.p2p_server_v2 as p2p_module

    receiver, _ = make_node()
    tx = make_signed_tx(GENESIS, 100, 90, ADDR_B, KEY_A, ADDR_A)
    first = make_block(0, "00" * 32, 100, tx)
    second = make_coinbase_block(1, first.hash_hex(), 101)

    sender, _ = make_node()
    sender.chain.blocks = [first, second]

    port = free_tcp_port()
    server = P2PServerV2(
        sender,
        peer_id="kopi-batch-server",
        host="127.0.0.1",
        port=port,
        timeout=3.0,
    )

    original_connect = p2p_module.socket.create_connection
    connections = []

    def counted_connect(*args, **kwargs):
        connections.append(args[0])
        return original_connect(*args, **kwargs)

    monkeypatch.setattr(
        p2p_module.socket,
        "create_connection",
        counted_connect,
    )

    server.start()
    try:
        accepted = sync_from_peer(
            receiver,
            "127.0.0.1",
            port,
            peer_id="kopi-batch-client",
            max_timestamp=101,
            timeout=3.0,
            batch_size=200,
        )

        assert accepted == 2
        assert len(connections) == 1
        assert receiver.chain.height() == 1
        assert receiver.chain.tip().hash_hex() == second.hash_hex()
    finally:
        server.close()


def test_valid_inventory_receives_ack_over_tcp():
    sender, _ = make_node()
    port = free_tcp_port()
    server = P2PServerV2(
        sender,
        peer_id="kopi-inventory-server",
        host="127.0.0.1",
        port=port,
        timeout=3.0,
    )
    server.start()

    try:
        sock = socket.create_connection(("127.0.0.1", port), timeout=3.0)
        with PeerTransport(sock, timeout=3.0) as transport:
            transport.send({
                "version": 1,
                "type": "hello",
                "peer_id": "kopi-inventory-client",
                "network_id": NETWORK,
                "height": 0,
            })
            hello = transport.receive()
            assert hello["type"] == "hello"

            items = [
                {"kind": "block", "hash": "ab" * 32},
                {"kind": "transaction", "hash": "cd" * 32},
            ]
            transport.send({
                "version": 1,
                "type": "inventory",
                "items": items,
            })
            response = transport.receive()

        assert response["type"] == "inventory_ack"
        assert response["accepted_count"] == 2
    finally:
        server.close()


def test_inventory_rejects_malformed_hash():
    import pytest
    from src.peer_protocol_v2 import validate_message

    message = {
        "version": 1,
        "type": "inventory",
        "items": [{"kind": "block", "hash": "not-a-valid-hash"}],
    }

    with pytest.raises(ValueError, match="hash"):
        validate_message(message)


def test_message_type_must_be_string():
    import pytest
    from src.peer_protocol_v2 import validate_message

    for invalid_type in ([], {}):
        message = {
            "version": 1,
            "type": invalid_type,
        }
        with pytest.raises(ValueError, match="string"):
            validate_message(message)


def test_chainwork_accepts_theoretical_maximum():
    value = str(MAX_CHAINWORK)
    assert len(value) == MAX_CHAINWORK_DIGITS
    assert validate_chainwork(value) == MAX_CHAINWORK


def test_chainwork_rejects_value_above_theoretical_maximum():
    with pytest.raises(ValueError):
        validate_chainwork(str(MAX_CHAINWORK + 1))


def test_chainwork_rejects_oversized_decimal():
    with pytest.raises(ValueError):
        validate_chainwork("9" * (MAX_CHAINWORK_DIGITS + 1))


def test_chainwork_rejects_noncanonical_decimal():
    for value in ("", "00", "001", "+1", "-1", "1.0", "１２３"):
        with pytest.raises(ValueError):
            validate_chainwork(value)


def test_tip_message_rejects_invalid_chainwork():
    base = {
        "version": 1,
        "type": "tip",
        "height": 1,
        "block_hash": "00" * 32,
    }

    invalid_values = [
        "9" * (MAX_CHAINWORK_DIGITS + 1),
        str(MAX_CHAINWORK + 1),
        "001",
        "１２３",
    ]

    for value in invalid_values:
        with pytest.raises(ValueError):
            validate_message({**base, "chainwork": value})


def test_sync_manager_rejects_invalid_local_chainwork():
    tip = {
        "height": 1,
        "block_hash": "00" * 32,
        "chainwork": "9" * (MAX_CHAINWORK_DIGITS + 1),
    }

    with pytest.raises(SyncError):
        SyncManagerV2._check_tip(tip)
