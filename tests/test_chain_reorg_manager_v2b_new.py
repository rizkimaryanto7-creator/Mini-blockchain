from test_chain_reorg_manager_v2_new import (
    ADDR_A,
    GENESIS,
    NETWORK_ID,
    make_branches,
)
from src.chain_reorg_manager_v2b_new import prepare_reorganization


def test_manager_forwards_custom_max_money():
    chain_a, chain_b, tx_a1, tx_b2 = make_branches()

    winner, rebuilt = prepare_reorganization(
        [chain_a, chain_b],
        [(GENESIS, 100, ADDR_A)],
        network_id=NETWORK_ID,
        max_money=20_000_000_000,
    )

    assert winner.tip().hash_hex() == chain_b.tip().hash_hex()
    assert winner.chainwork() > chain_a.chainwork()
    assert rebuilt.max_money == 20_000_000_000

    from src.transaction_v2 import OutPoint

    winning_outpoint = OutPoint(tx_b2.txid(), 0)
    losing_outpoint = OutPoint(tx_a1.txid(), 0)

    assert rebuilt.get(winning_outpoint) is not None
    assert rebuilt.get(winning_outpoint).amount == 70
    assert rebuilt.get(losing_outpoint) is None
