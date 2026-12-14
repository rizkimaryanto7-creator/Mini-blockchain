import pytest

from src.block_v2 import BlockV2
from src.consensus_v2 import BlockHeader, TEST_POW_LIMIT_BITS, merkle_root
from src.coinbase_v2 import CoinbaseV2
from src.subsidy_v1 import block_subsidy
from src.transaction_v2 import OutPoint

from test_node_v2_atomicity_new import (
    NETWORK,
    ADDR_A,
    ADDR_B,
    KEY_A,
    GENESIS,
    make_node,
    make_signed_tx,
    make_block,
)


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


def accept_first_block(node, utxos):
    tx = make_signed_tx(
        GENESIS, 100, 90, ADDR_B, KEY_A, ADDR_A
    )
    block = make_block(0, "00" * 32, 100, tx)
    node.accept_block(block, max_timestamp=100)
    return block


def test_node_accepts_two_consecutive_blocks():
    node, utxos = make_node()
    first = accept_first_block(node, utxos)

    second = make_coinbase_block(
        1, first.hash_hex(), 101
    )
    fees = node.accept_block(second, max_timestamp=101)

    assert fees == 0
    assert node.chain.height() == 1
    assert node.chain.blocks == [first, second]
    assert node.chain.tip().hash_hex() == second.hash_hex()

    assert utxos.get(GENESIS) is None
    assert utxos.get(OutPoint(second.txids[0], 0)) is not None
    assert utxos.get(OutPoint(second.txids[0], 0)).amount == (
        block_subsidy(1)
    )
    assert utxos.issued_supply == 100 + block_subsidy(1)


def test_wrong_previous_hash_does_not_change_state_after_first_block():
    node, utxos = make_node()
    first = accept_first_block(node, utxos)

    blocks_before = node.chain.blocks.copy()
    entries_before = utxos._entries.copy()
    supply_before = utxos.issued_supply

    invalid_second = make_coinbase_block(
        1, "ff" * 32, 101
    )

    with pytest.raises(ValueError, match="Previous hash"):
        node.accept_block(invalid_second, max_timestamp=101)

    assert node.chain.blocks == blocks_before
    assert node.chain.height() == 0
    assert node.chain.tip().hash_hex() == first.hash_hex()
    assert utxos._entries == entries_before
    assert utxos.issued_supply == supply_before
