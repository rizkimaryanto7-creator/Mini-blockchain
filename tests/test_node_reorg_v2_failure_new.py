import pytest

from test_chain_reorg_manager_v2_new import (
    ADDR_A,
    GENESIS,
    NETWORK_ID,
    make_branches,
)
from src.chain_v2 import ChainV2
from src.consensus_v2 import TEST_POW_LIMIT_BITS
from src.node_reorg_v2_new import reorganize_node
from src.node_v2 import NodeV2
from src.utxo_v2 import UTXOSet


def test_failed_reorganization_preserves_active_state():
    chain_a, chain_b, _, _ = make_branches()

    active_chain = ChainV2(
        pow_limit_bits=TEST_POW_LIMIT_BITS,
        initial_bits=TEST_POW_LIMIT_BITS,
    )
    active_utxos = UTXOSet(max_money=1_000)
    active_utxos.add_genesis_output(GENESIS, 100, ADDR_A)

    node = NodeV2(active_chain, active_utxos, network_id=NETWORK_ID)

    before_blocks = node.chain.blocks.copy()
    before_entries = active_utxos._entries.copy()
    before_max_money = active_utxos.max_money

    with pytest.raises(ValueError):
        reorganize_node(
            node,
            [chain_a, chain_b],
            [(GENESIS, 99, ADDR_A)],
        )

    assert node.chain.blocks == before_blocks
    assert active_utxos._entries == before_entries
    assert active_utxos.max_money == before_max_money
    assert node.chain.height() == -1
    assert active_utxos.get(GENESIS) is not None


def test_wrong_genesis_config_preserves_active_node_state():
    from src.genesis_config_v2 import GenesisAllocation, GenesisConfig

    chain_a, chain_b, _, _ = make_branches()

    active_chain = ChainV2(
        pow_limit_bits=TEST_POW_LIMIT_BITS,
        initial_bits=TEST_POW_LIMIT_BITS,
    )
    active_utxos = UTXOSet(max_money=1_000)
    active_utxos.add_genesis_output(GENESIS, 100, ADDR_A)

    node = NodeV2(active_chain, active_utxos, network_id=NETWORK_ID)

    before_chain_object = node.chain
    before_utxo_object = node.utxo_set
    before_blocks = node.chain.blocks.copy()
    before_entries = active_utxos._entries.copy()
    before_max_money = active_utxos.max_money

    wrong_config = GenesisConfig(
        network_id=NETWORK_ID,
        timestamp=101,
        pow_limit_bits=TEST_POW_LIMIT_BITS,
        initial_bits=TEST_POW_LIMIT_BITS,
        max_money=1_000,
        allocations=(
            GenesisAllocation(ADDR_A, 100),
        ),
    )

    with pytest.raises(ValueError, match="genesis"):
        reorganize_node(
            node,
            [chain_a, chain_b],
            [(GENESIS, 100, ADDR_A)],
            genesis_config=wrong_config,
        )

    assert node.chain is before_chain_object
    assert node.utxo_set is before_utxo_object
    assert node.chain.blocks == before_blocks
    assert active_utxos._entries == before_entries
    assert active_utxos.max_money == before_max_money
    assert active_utxos.get(GENESIS) is not None
