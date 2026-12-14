import tempfile
from pathlib import Path

from src.block_v2 import BlockV2
from src.chain_v2 import ChainV2, ZERO_HASH
from src.coinbase_v2 import CoinbaseV2
from src.consensus_v2 import (
    BlockHeader,
    TEST_POW_LIMIT_BITS,
    merkle_root,
)
from src.crypto_v2 import (
    address_from_public_key,
    public_key_from_private_key,
)
from src.storage_v2 import save_chain, load_chain, _transaction_from_dict
from src.subsidy_v1 import block_subsidy
from src.wire_format_v2 import transaction_to_wire, transaction_from_wire


NETWORK = "kopi-mainnet-1"
MINER = address_from_public_key(
    public_key_from_private_key("22".zfill(64)), hrp="kopi"
)
FOUNDER = address_from_public_key(
    public_key_from_private_key("11".zfill(64)), hrp="kopi"
)


def make_coinbase():
    return CoinbaseV2(
        network_id=NETWORK,
        height=1,
        miner_address=MINER,
        subsidy=block_subsidy(1),
        fees=0,
        founder_address=FOUNDER,
    )


def make_chain_with_founder_coinbase():
    chain = ChainV2(pow_limit_bits=TEST_POW_LIMIT_BITS)

    genesis_txids = ["12" * 32]
    genesis_header = BlockHeader(
        version=1,
        previous_hash=ZERO_HASH,
        merkle_root_hash=merkle_root(genesis_txids),
        timestamp=100,
        bits=TEST_POW_LIMIT_BITS,
        nonce=0,
    )
    assert genesis_header.mine(TEST_POW_LIMIT_BITS, max_nonce=100_000)
    chain.add_block(
        BlockV2(height=0, header=genesis_header, txids=genesis_txids),
        max_timestamp=100,
    )

    coinbase = make_coinbase()
    txids = [coinbase.txid()]
    header = BlockHeader(
        version=1,
        previous_hash=chain.tip().hash_hex(),
        merkle_root_hash=merkle_root(txids),
        timestamp=101,
        bits=TEST_POW_LIMIT_BITS,
        nonce=0,
    )
    assert header.mine(TEST_POW_LIMIT_BITS, max_nonce=100_000)

    chain.add_block(
        BlockV2(
            height=1,
            header=header,
            txids=txids,
            transactions=(coinbase,),
        ),
        max_timestamp=101,
    )
    return chain


def test_founder_coinbase_wire_round_trip():
    original = make_coinbase()

    wire = transaction_to_wire(original)
    restored = transaction_from_wire(wire)

    assert restored.founder_address == FOUNDER
    assert restored.txid() == original.txid()


def test_founder_coinbase_storage_dict_round_trip():
    original = make_coinbase()

    restored = _transaction_from_dict(original.to_dict())

    assert restored.founder_address == FOUNDER
    assert restored.txid() == original.txid()


def test_founder_coinbase_chain_storage_round_trip():
    original = make_chain_with_founder_coinbase()

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "founder-chain.json"
        save_chain(original, path)
        restored = load_chain(path)

    loaded_coinbase = restored.blocks[1].transactions[0]
    assert loaded_coinbase.founder_address == FOUNDER
    assert loaded_coinbase.txid() == original.blocks[1].transactions[0].txid()


def test_legacy_coinbase_wire_and_storage_remain_compatible():
    legacy = CoinbaseV2(
        network_id=NETWORK,
        height=1,
        miner_address=MINER,
        subsidy=block_subsidy(1),
        fees=0,
    )

    wire_restored = transaction_from_wire(transaction_to_wire(legacy))
    storage_restored = _transaction_from_dict(legacy.to_dict())

    assert wire_restored.founder_address is None
    assert storage_restored.founder_address is None
    assert wire_restored.txid() == legacy.txid()
    assert storage_restored.txid() == legacy.txid()
