from src.chain_v2 import ChainV2
from src.consensus_v2 import TEST_POW_LIMIT_BITS
from src.state_replay_v2 import rebuild_utxo
from src.transaction_v2 import OutPoint
from src.utxo_v2 import UTXOSet


def test_rebuild_utxo_preserves_custom_max_money():
    chain = ChainV2(
        pow_limit_bits=TEST_POW_LIMIT_BITS,
        initial_bits=TEST_POW_LIMIT_BITS,
    )
    custom_max_money = 1_000

    rebuilt = rebuild_utxo(
        chain,
        [(OutPoint("00" * 32, 0), 100, "address-A")],
        network_id="kopi-mainnet-1",
        max_money=custom_max_money,
    )

    assert rebuilt.max_money == custom_max_money
