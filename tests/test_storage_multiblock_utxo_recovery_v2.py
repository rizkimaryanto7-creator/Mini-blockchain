import tempfile
from pathlib import Path

from src.chain_v2 import ChainV2
from src.consensus_v2 import TEST_POW_LIMIT_BITS
from src.state_replay_v2 import rebuild_utxo
from src.storage_v2 import save_chain, load_chain
from src.transaction_v2 import OutPoint
from src.subsidy_v1 import block_subsidy
from test_node_v2_atomicity_new import (
    NETWORK,
    GENESIS,
    KEY_A,
    ADDR_A,
    ADDR_B,
    make_node,
    make_signed_tx,
    make_block,
)
from test_p2p_multiblock_tcp_v2 import make_coinbase_block


def test_saved_multiblock_chain_rebuilds_expected_utxo_state():
    node, live_utxos = make_node()

    tx = make_signed_tx(
        GENESIS, 100, 90, ADDR_B, KEY_A, ADDR_A
    )
    first = make_block(0, "00" * 32, 100, tx)
    node.accept_block(first, max_timestamp=100)

    second = make_coinbase_block(
        1, first.hash_hex(), 101
    )
    node.accept_block(second, max_timestamp=101)

    genesis_outputs = [(GENESIS, 100, ADDR_A)]

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "kopi-recovery.json"
        save_chain(node.chain, path)
        loaded = load_chain(path)

    rebuilt = rebuild_utxo(
        loaded,
        genesis_outputs,
        network_id=NETWORK,
    )

    assert loaded.height() == 1
    assert rebuilt.get(GENESIS) is None

    first_output = rebuilt.get(OutPoint(first.txids[0], 0))
    assert first_output is not None
    assert first_output.amount == 90
    assert first_output.recipient_address == ADDR_B

    coinbase_output = rebuilt.get(OutPoint(second.txids[0], 0))
    assert coinbase_output is not None
    assert coinbase_output.amount == block_subsidy(1)

    assert len(rebuilt) == len(live_utxos)
    assert rebuilt._entries == live_utxos._entries
    assert rebuilt.issued_supply == live_utxos.issued_supply
