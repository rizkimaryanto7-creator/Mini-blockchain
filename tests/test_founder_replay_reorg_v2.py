import pytest

from src.block_v2 import BlockV2
from src.chain_v2 import ChainV2
from src.consensus_v2 import BlockHeader, TEST_POW_LIMIT_BITS, merkle_root
from src.coinbase_v2 import CoinbaseV2
from src.crypto_v2 import address_from_public_key, public_key_from_private_key
from src.state_replay_v2 import rebuild_utxo
from src.subsidy_v1 import block_subsidy
from src.transaction_v2 import OutPoint
from src.chain_reorg_manager_v2_new import prepare_reorganization

from test_chain_reorg_manager_v2_new import (
    ADDR_A,
    GENESIS,
    NETWORK_ID,
    make_branches,
    make_chain,
)

FOUNDER = address_from_public_key(
    public_key_from_private_key("11".zfill(64)), hrp="kopi"
)
OTHER_FOUNDER = address_from_public_key(
    public_key_from_private_key("33".zfill(64)), hrp="kopi"
)


def make_founder_chain(founder_address):
    chain_a, _, tx_a1, _ = make_branches()
    genesis_block = chain_a.blocks[0]

    coinbase = CoinbaseV2(
        network_id=NETWORK_ID,
        height=1,
        miner_address=ADDR_A,
        subsidy=block_subsidy(1),
        fees=10,
        founder_address=founder_address,
    )

    transactions = (coinbase, tx_a1)
    txids = [tx.txid() for tx in transactions]

    header = BlockHeader(
        version=1,
        previous_hash=genesis_block.header.hash_hex(),
        merkle_root_hash=merkle_root(txids),
        timestamp=101,
        bits=TEST_POW_LIMIT_BITS,
        nonce=0,
    )
    if not header.mine(TEST_POW_LIMIT_BITS, max_nonce=100000):
        raise RuntimeError("Gagal menambang blok tes founder")

    block = BlockV2(
        height=1,
        header=header,
        txids=txids,
        transactions=transactions,
    )

    chain = make_chain([genesis_block, block])
    return chain, coinbase


def test_replay_accepts_configured_founder():
    chain, coinbase = make_founder_chain(FOUNDER)

    rebuilt = rebuild_utxo(
        chain,
        [(GENESIS, 100, ADDR_A)],
        network_id=NETWORK_ID,
        founder_address=FOUNDER,
        founder_activation_height=1,
    )

    miner = rebuilt.get(OutPoint(coinbase.txid(), 0))
    founder = rebuilt.get(OutPoint(coinbase.txid(), 1))

    assert miner is not None
    assert founder is not None
    assert founder.recipient_address == FOUNDER
    assert founder.amount == coinbase.subsidy * 5 // 100
    assert miner.amount == coinbase.subsidy - founder.amount + 10
    assert rebuilt.issued_supply == 100 + coinbase.subsidy


def test_replay_rejects_wrong_founder():
    chain, _ = make_founder_chain(OTHER_FOUNDER)

    with pytest.raises(ValueError, match="Alamat founder Coinbase"):
        rebuild_utxo(
            chain,
            [(GENESIS, 100, ADDR_A)],
            network_id=NETWORK_ID,
            founder_address=FOUNDER,
            founder_activation_height=1,
        )


def test_reorg_manager_rejects_candidate_with_wrong_founder():
    chain, _ = make_founder_chain(OTHER_FOUNDER)

    with pytest.raises(ValueError, match="Alamat founder Coinbase"):
        prepare_reorganization(
            [chain],
            [(GENESIS, 100, ADDR_A)],
            network_id=NETWORK_ID,
            founder_address=FOUNDER,
            founder_activation_height=1,
        )
