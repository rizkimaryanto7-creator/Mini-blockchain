import json
from pathlib import Path

import pytest

from src.block_v2 import BlockV2
from src.chain_v2 import ChainV2
from src.coinbase_v2 import CoinbaseV2
from src.consensus_v2 import BlockHeader, TEST_POW_LIMIT_BITS, merkle_root
from src.genesis_config_v2 import GenesisAllocation, GenesisConfig
from src.node_v2 import NodeV2
from src.state_replay_v2 import rebuild_utxo
from src.storage_v2 import load_chain
from src.subsidy_v1 import block_subsidy


NETWORK = "kopi-testnet-1"
MAX_MONEY = 21_000_000 * 100_000_000
GENESIS_PATH = "data/kopi-testnet-genesis-v2/chain-genesis-v2.json"
CONFIG_PATH = "data/kopi-testnet-genesis-v2/genesis-config.json"


def make_config():
    return GenesisConfig(
        network_id=NETWORK,
        timestamp=1_760_000_000,
        pow_limit_bits=TEST_POW_LIMIT_BITS,
        initial_bits=TEST_POW_LIMIT_BITS,
        max_money=MAX_MONEY,
        allocations=(
            GenesisAllocation(
                "kopi-testnet-faucet",
                1_000_000 * 100_000_000,
            ),
        ),
    )


def make_genesis_node():
    config = make_config()
    assert json.loads(
        Path(CONFIG_PATH).read_text(encoding="utf-8")
    ) == config.to_dict()

    chain = load_chain(GENESIS_PATH)
    assert chain.height() == 0

    utxo = rebuild_utxo(
        chain,
        config.to_genesis_outputs(),
        network_id=NETWORK,
        max_money=config.max_money,
        genesis_config=config,
    )
    node = NodeV2(chain, utxo, network_id=NETWORK)
    return node, config


def make_candidate(node, config, *, previous_hash=None,
                   wrong_merkle=False, subsidy=None):
    coinbase = CoinbaseV2(
        network_id=NETWORK,
        height=1,
        miner_address="kopi-testnet-miner",
        subsidy=block_subsidy(1) if subsidy is None else subsidy,
        fees=0,
    )
    txids = [coinbase.txid()]
    root = merkle_root(txids)
    if wrong_merkle:
        root = "11" * 32

    header = BlockHeader(
        version=1,
        previous_hash=(
            node.chain.tip().hash_hex()
            if previous_hash is None
            else previous_hash
        ),
        merkle_root_hash=root,
        timestamp=config.timestamp + 1,
        bits=config.initial_bits,
        nonce=0,
    )
    assert header.mine(config.pow_limit_bits, max_nonce=100_000)

    return BlockV2(
        height=1,
        header=header,
        txids=txids,
        transactions=(coinbase,),
    )


def assert_rejection_is_atomic(node, block, expected_message):
    height_before = node.chain.height()
    tip_before = node.chain.tip().hash_hex()
    blocks_before = node.chain.blocks.copy()
    entries_before = node.utxo_set._entries.copy()
    supply_before = node.utxo_set.issued_supply

    with pytest.raises(ValueError, match=expected_message):
        node.accept_block(block, max_timestamp=block.header.timestamp)

    assert node.chain.height() == height_before
    assert node.chain.tip().hash_hex() == tip_before
    assert node.chain.blocks == blocks_before
    assert node.utxo_set._entries == entries_before
    assert node.utxo_set.issued_supply == supply_before


def test_rejects_wrong_previous_hash_atomically():
    node, config = make_genesis_node()
    block = make_candidate(node, config, previous_hash="11" * 32)

    assert_rejection_is_atomic(
        node, block, "Previous hash tidak cocok"
    )


def test_rejects_wrong_merkle_root_atomically():
    node, config = make_genesis_node()
    block = make_candidate(node, config, wrong_merkle=True)

    assert_rejection_is_atomic(
        node, block, "Merkle root tidak cocok"
    )


def test_rejects_wrong_coinbase_subsidy_atomically():
    node, config = make_genesis_node()
    block = make_candidate(
        node, config, subsidy=block_subsidy(1) - 1
    )

    assert_rejection_is_atomic(
        node, block, "Subsidi Coinbase"
    )
