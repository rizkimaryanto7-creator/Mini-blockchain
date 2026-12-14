from src.chain_v2 import ChainV2, ZERO_HASH
from src.consensus_v2 import BlockHeader, TEST_POW_LIMIT_BITS, merkle_root
from src.block_v2 import BlockV2
from src.node_snapshot_v2_new import read_node_snapshot
from src.node_v2 import NodeV2
from src.utxo_v2 import UTXOSet


def make_genesis_block():
    txids = ["12" * 32]
    header = BlockHeader(
        version=1,
        previous_hash=ZERO_HASH,
        merkle_root_hash=merkle_root(txids),
        timestamp=100,
        bits=TEST_POW_LIMIT_BITS,
        nonce=0,
    )
    if not header.mine(TEST_POW_LIMIT_BITS, max_nonce=1000):
        raise RuntimeError("Nonce valid tidak ditemukan")

    return BlockV2(height=0, header=header, txids=txids)


def test_snapshot_contains_valid_genesis_block():
    chain = ChainV2()
    genesis = make_genesis_block()
    chain.add_block(genesis, max_timestamp=200)

    node = NodeV2(chain, UTXOSet(), network_id="kopi-mainnet-1")
    snapshot = read_node_snapshot(node)

    assert snapshot.height == 0
    assert len(snapshot.chain_blocks) == 1
    assert snapshot.tip_hash == genesis.hash_hex()
    assert snapshot.chain_blocks[0].hash_hex() == genesis.hash_hex()
    assert snapshot.network_id == "kopi-mainnet-1"
