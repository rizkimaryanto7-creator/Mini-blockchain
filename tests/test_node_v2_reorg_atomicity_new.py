import pytest

from test_chain_reorg_manager_v2_new import (
    ADDR_A,
    GENESIS,
    NETWORK_ID,
    make_branches,
)
from src.chain_reorg_manager_v2b_new import prepare_reorganization
from src.chain_v2 import ChainV2
from src.consensus_v2 import TEST_POW_LIMIT_BITS
from src.node_v2 import NodeV2
from src.utxo_v2 import UTXOSet


def test_failed_reorganization_preserves_active_state():
    chain_a, chain_b, tx_a1, tx_b2 = make_branches()

    active_chain = ChainV2(
        pow_limit_bits=TEST_POW_LIMIT_BITS,
        initial_bits=TEST_POW_LIMIT_BITS,
    )
    active_utxos = UTXOSet()
    active_utxos.add_genesis_output(GENESIS, 100, ADDR_A)

    node = NodeV2(active_chain, active_utxos, network_id=NETWORK_ID)

    before_blocks = node.chain.blocks.copy()
    before_entries = active_utxos._entries.copy()

    # Jumlah genesis tidak cukup untuk membelanjakan input 100.
    with pytest.raises(ValueError):
        prepare_reorganization(
            [chain_a, chain_b],
            [(GENESIS, 99, ADDR_A)],
            network_id=NETWORK_ID,
            max_money=1_000,
        )

    assert node.chain.blocks == before_blocks
    assert active_utxos._entries == before_entries
    assert node.chain.height() == -1
    assert active_utxos.get(GENESIS) is not None
