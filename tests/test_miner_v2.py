from src.miner_v2 import CPUMinerV2
from src.transaction_v2 import OutPoint
from src.subsidy_v1 import block_subsidy
from tests.test_node_v2_atomicity_new import (
    make_node,
    make_block,
    make_signed_tx,
    GENESIS,
    KEY_A,
    KEY_B,
    ADDR_A,
    ADDR_B,
)


def test_miner_includes_mempool_transaction_and_collects_fee():
    node, utxos = make_node()

    # Bentuk genesis dengan transaksi normal.
    genesis_tx = make_signed_tx(
        GENESIS, 100, 90, ADDR_B, KEY_A, ADDR_A
    )
    genesis_block = make_block(
        0, "00" * 32, 100, genesis_tx
    )
    node.accept_block(genesis_block, max_timestamp=100)

    # Transaksi berikutnya menghasilkan fee 10.
    pending_tx = make_signed_tx(
        OutPoint(genesis_tx.txid(), 0),
        90,
        80,
        ADDR_A,
        KEY_B,
        ADDR_B,
    )

    assert node.mempool.add_transaction(pending_tx) is True
    assert len(node.mempool) == 1

    miner = CPUMinerV2(node, ADDR_A)
    block = miner.mine_once(max_nonce=10000)

    coinbase = block.transactions[0]

    assert block.height == 1
    assert pending_tx.txid() in block.txids
    assert coinbase.fees == 10
    assert coinbase.subsidy == block_subsidy(1)
    assert coinbase.payout == block_subsidy(1) + 10

    # Output transaksi sudah masuk UTXO.
    output = utxos.get(OutPoint(pending_tx.txid(), 0))
    assert output is not None
    assert output.amount == 80
    assert output.recipient_address == ADDR_A

    # Coinbase tersimpan sebagai UTXO yang belum matang.
    reward = utxos.get(OutPoint(coinbase.txid(), 0))
    assert reward is not None
    assert reward.amount == coinbase.payout
    assert reward.is_coinbase is True
    assert reward.created_height == 1

    # Transaksi yang terkonfirmasi dikeluarkan dari mempool.
    assert node.mempool.get(pending_tx.txid()) is None
    assert len(node.mempool) == 0

    print("MINER MEMPOOL + FEE TEST: PASSED")
