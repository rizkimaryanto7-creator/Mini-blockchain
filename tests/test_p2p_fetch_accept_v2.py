import socket

import pytest

from src.chain_v2 import ChainV2
from src.consensus_v2 import TEST_POW_LIMIT_BITS
from src.node_v2 import NodeV2
from src.p2p_server_v2 import P2PServerV2, fetch_and_accept_block
from src.utxo_v2 import UTXOSet
from src.transaction_v2 import OutPoint

from test_node_v2_atomicity_new import (
    NETWORK,
    make_node,
    make_signed_tx,
    make_block,
    GENESIS,
    KEY_A,
    ADDR_A,
    ADDR_B,
)


def free_tcp_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def make_sender_node(block):
    chain = ChainV2(
        pow_limit_bits=TEST_POW_LIMIT_BITS,
        initial_bits=TEST_POW_LIMIT_BITS,
    )
    chain.blocks = [block]

    return NodeV2(
        chain,
        UTXOSet(),
        network_id=NETWORK,
    )


def run_fetch_test(block_timestamp, max_timestamp):
    tx = make_signed_tx(
        GENESIS, 100, 90, ADDR_B, KEY_A, ADDR_A
    )
    block = make_block(
        0, "00" * 32, block_timestamp, tx
    )

    sender = make_sender_node(block)
    receiver, utxos = make_node()

    port = free_tcp_port()
    server = P2PServerV2(
        sender,
        peer_id="kopi-integration-server",
        host="127.0.0.1",
        port=port,
        timeout=3.0,
    )

    server.start()
    try:
        fees = fetch_and_accept_block(
            receiver,
            "127.0.0.1",
            port,
            block.hash_hex(),
            peer_id="kopi-integration-client",
            max_timestamp=max_timestamp,
            timeout=3.0,
        )
        return receiver, utxos, block, fees
    finally:
        server.close()


def test_fetch_and_accept_over_tcp():
    receiver, utxos, block, fees = run_fetch_test(100, 100)

    assert fees == 10
    assert receiver.chain.height() == 0
    assert receiver.chain.tip().hash_hex() == block.hash_hex()
    assert utxos.get(GENESIS) is None

    output = utxos.get(OutPoint(block.txids[0], 0))
    assert output is not None
    assert output.amount == 90
    assert output.recipient_address == ADDR_B


def test_invalid_block_over_tcp_does_not_change_state():
    # Blok valid secara struktur, tetapi timestamp melampaui batas penerima.
    tx = make_signed_tx(
        GENESIS, 100, 90, ADDR_B, KEY_A, ADDR_A
    )
    block = make_block(
        0, "00" * 32, 101, tx
    )

    sender = make_sender_node(block)
    receiver, utxos = make_node()
    port = free_tcp_port()

    entries_before = utxos._entries.copy()
    supply_before = utxos.issued_supply
    blocks_before = receiver.chain.blocks.copy()

    server = P2PServerV2(
        sender,
        peer_id="kopi-integration-server",
        host="127.0.0.1",
        port=port,
        timeout=3.0,
    )

    server.start()
    try:
        with pytest.raises(ValueError):
            fetch_and_accept_block(
                receiver,
                "127.0.0.1",
                port,
                block.hash_hex(),
                peer_id="kopi-integration-client",
                max_timestamp=100,
                timeout=3.0,
            )

        assert receiver.chain.blocks == blocks_before
        assert receiver.chain.height() == -1
        assert utxos._entries == entries_before
        assert utxos.issued_supply == supply_before
        assert utxos.get(GENESIS) is not None
    finally:
        server.close()
