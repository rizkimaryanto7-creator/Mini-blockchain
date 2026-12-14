from test_chain_reorg_manager_v2_new import (
    ADDR_A,
    GENESIS,
    NETWORK_ID,
    make_branches,
)
from src.chain_reorg_manager_v2b_new import prepare_reorganization


def test_manager_forwards_custom_max_money():
    chain_a, chain_b, _, _ = make_branches()

    winner, rebuilt = prepare_reorganization(
        [chain_a, chain_b],
        [(GENESIS, 100, ADDR_A)],
        network_id=NETWORK_ID,
        max_money=20_000_000_000,
    )

    assert winner.height() == 2
    assert winner.tip().hash_hex() == chain_b.tip().hash_hex()
    assert rebuilt.max_money == 20_000_000_000

    # Output akhir dari cabang pemenang harus bernilai 70.
    assert any(
        entry.amount == 70
        for entry in rebuilt._entries.values()
    )
