import tempfile
from pathlib import Path

from src.chain_v2 import ChainV2
from src.consensus_v2 import TEST_POW_LIMIT_BITS
from src.storage_v2 import save_chain, load_chain
from test_node_v2_atomicity_new import (
    make_signed_tx,
    make_block,
    GENESIS,
    KEY_A,
    ADDR_A,
    ADDR_B,
)
from test_p2p_multiblock_tcp_v2 import make_coinbase_block


def test_storage_round_trip_preserves_two_complete_blocks():
    chain = ChainV2(
        pow_limit_bits=TEST_POW_LIMIT_BITS,
        initial_bits=TEST_POW_LIMIT_BITS,
    )

    tx = make_signed_tx(
        GENESIS, 100, 90, ADDR_B, KEY_A, ADDR_A
    )
    first = make_block(0, "00" * 32, 100, tx)
    chain.add_block(first, max_timestamp=100)

    second = make_coinbase_block(
        1, first.hash_hex(), 101
    )
    chain.add_block(second, max_timestamp=101)

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "kopi-multiblock.json"

        save_chain(chain, path)
        loaded = load_chain(path)

    assert loaded.height() == 1
    assert [
        block.hash_hex() for block in loaded.blocks
    ] == [
        first.hash_hex(),
        second.hash_hex(),
    ]
    assert loaded.chainwork() == chain.chainwork()

    for original, restored in zip(chain.blocks, loaded.blocks):
        assert restored.txids == original.txids
        assert restored.transactions is not None
        assert len(restored.transactions) == len(original.transactions)
        assert [
            tx.txid() for tx in restored.transactions
        ] == [
            tx.txid() for tx in original.transactions
        ]
