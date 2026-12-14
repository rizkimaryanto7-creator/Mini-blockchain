from test_chain_reorg_manager_v2_new import (
    ADDR_A,
    ADDR_B,
    GENESIS,
    NETWORK_ID,
    make_branches,
)
from src.chain_v2 import ChainV2
from src.consensus_v2 import TEST_POW_LIMIT_BITS
from src.node_reorg_v2_new import reorganize_node
from src.node_v2 import NodeV2
from src.utxo_v2 import UTXOSet
from src.transaction_v2 import OutPoint
from src.subsidy_v1 import block_subsidy


def test_reorganize_node_installs_winning_chain_and_utxo():
    chain_a, chain_b, tx_a1, tx_b2 = make_branches()

    active_chain = ChainV2(
        pow_limit_bits=TEST_POW_LIMIT_BITS,
        initial_bits=TEST_POW_LIMIT_BITS,
    )
    active_utxos = UTXOSet(max_money=20_000_000_000)
    active_utxos.add_genesis_output(GENESIS, 100, ADDR_A)
    node = NodeV2(active_chain, active_utxos, network_id=NETWORK_ID)

    original_chain_object = node.chain
    original_utxo_object = node.utxo_set

    installed_chain, installed_utxo = reorganize_node(
        node,
        [chain_a, chain_b],
        [(GENESIS, 100, ADDR_A)],
    )

    assert installed_chain is original_chain_object
    assert installed_utxo is original_utxo_object
    assert node.chain.tip().hash_hex() == chain_b.tip().hash_hex()
    assert node.chain.height() == 2
    assert node.utxo_set.max_money == 20_000_000_000
    assert node.utxo_set.issued_supply == 100 + block_subsidy(1) + block_subsidy(2)

    winning_outpoint = OutPoint(tx_b2.txid(), 0)
    assert node.utxo_set.get(winning_outpoint).amount == 70

    losing_outpoint = OutPoint(tx_a1.txid(), 0)
    assert node.utxo_set.get(losing_outpoint) is None


def test_reorganization_revalidates_mempool_against_winning_utxo():
    from test_chain_reorg_manager_v2_new import signed_spend, KEY_A

    chain_a, chain_b, _, _ = make_branches()

    extra_genesis = OutPoint("11" * 32, 0)

    active_chain = ChainV2(
        pow_limit_bits=TEST_POW_LIMIT_BITS,
        initial_bits=TEST_POW_LIMIT_BITS,
    )
    active_utxos = UTXOSet(max_money=20_000_000_000)
    active_utxos.add_genesis_output(GENESIS, 100, ADDR_A)
    active_utxos.add_genesis_output(extra_genesis, 50, ADDR_A)

    node = NodeV2(active_chain, active_utxos, network_id=NETWORK_ID)

    # Transaksi ini tetap valid karena extra_genesis tidak dibelanjakan
    # oleh rantai pemenang.
    retained_tx = signed_spend(
        extra_genesis, 50, ADDR_A, KEY_A, ADDR_B, 40
    )

    # Transaksi ini menjadi tidak valid karena GENESIS dibelanjakan
    # oleh blok genesis pada rantai pemenang.
    invalidated_tx = signed_spend(
        GENESIS, 100, ADDR_A, KEY_A, ADDR_B, 90
    )

    assert node.mempool.add_transaction(retained_tx) is True
    assert node.mempool.add_transaction(invalidated_tx) is True
    assert len(node.mempool) == 2

    reorganize_node(
        node,
        [chain_a, chain_b],
        [
            (GENESIS, 100, ADDR_A),
            (extra_genesis, 50, ADDR_A),
        ],
    )

    assert node.chain.tip().hash_hex() == chain_b.tip().hash_hex()
    assert node.mempool.txids() == (retained_tx.txid(),)
    assert node.mempool.get(retained_tx.txid()) == retained_tx
    assert node.mempool.get(invalidated_tx.txid()) is None
