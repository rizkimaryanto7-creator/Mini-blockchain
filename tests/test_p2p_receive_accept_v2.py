import pytest

from src.p2p_server_v2 import receive_and_accept_block
from src.wire_format_v2 import block_to_wire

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
from src.transaction_v2 import OutPoint


def make_valid_candidate(timestamp):
    node, utxos = make_node()
    tx = make_signed_tx(
        GENESIS, 100, 90, ADDR_B, KEY_A, ADDR_A
    )
    block = make_block(
        0, "00" * 32, timestamp, tx
    )
    return node, utxos, block


def test_p2p_receive_accepts_valid_block():
    node, utxos, block = make_valid_candidate(100)

    payload = block_to_wire(block)
    fees = receive_and_accept_block(
        node,
        payload,
        block.hash_hex(),
        max_timestamp=100,
    )

    assert fees == 10
    assert node.chain.height() == 0
    assert node.chain.tip().hash_hex() == block.hash_hex()
    assert utxos.get(GENESIS) is None

    output = utxos.get(OutPoint(block.txids[0], 0))
    assert output is not None
    assert output.amount == 90


def test_p2p_rejects_future_timestamp_atomically():
    node, utxos, block = make_valid_candidate(101)

    payload = block_to_wire(block)
    entries_before = utxos._entries.copy()
    supply_before = utxos.issued_supply
    blocks_before = node.chain.blocks.copy()

    with pytest.raises(ValueError):
        receive_and_accept_block(
            node,
            payload,
            block.hash_hex(),
            max_timestamp=100,
        )

    assert node.chain.blocks == blocks_before
    assert node.chain.height() == -1
    assert utxos._entries == entries_before
    assert utxos.issued_supply == supply_before
    assert utxos.get(GENESIS) is not None


def test_p2p_rejects_mismatched_expected_hash_atomically():
    node, utxos, block = make_valid_candidate(100)

    payload = block_to_wire(block)
    entries_before = utxos._entries.copy()
    supply_before = utxos.issued_supply

    with pytest.raises(ValueError, match="Hash blok"):
        receive_and_accept_block(
            node,
            payload,
            "f" * 64,
            max_timestamp=100,
        )

    assert node.chain.height() == -1
    assert node.chain.tip() is None
    assert utxos._entries == entries_before
    assert utxos.issued_supply == supply_before


def test_p2p_rejects_invalid_transaction_atomically():
    node, utxos, block = make_valid_candidate(100)

    # Buat blok dengan transaksi yang tanda tangannya tidak valid.
    bad_tx = make_signed_tx(
        GENESIS, 100, 90, ADDR_B, KEY_A, ADDR_A
    )
    bad_tx.inputs[0].signature_hex = "00" * (len(bad_tx.inputs[0].signature_hex) // 2)

    bad_block = make_block(
        0, "00" * 32, 100, bad_tx
    )

    payload = block_to_wire(bad_block)

    entries_before = utxos._entries.copy()
    supply_before = utxos.issued_supply
    blocks_before = node.chain.blocks.copy()

    with pytest.raises(ValueError):
        receive_and_accept_block(
            node,
            payload,
            bad_block.hash_hex(),
            max_timestamp=100,
        )

    assert node.chain.blocks == blocks_before
    assert node.chain.height() == -1
    assert node.chain.tip() is None
    assert utxos._entries == entries_before
    assert utxos.issued_supply == supply_before
    assert utxos.get(GENESIS) is not None
