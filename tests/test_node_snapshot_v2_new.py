from src.chain_v2 import ChainV2
from src.node_snapshot_v2_new import read_node_snapshot
from src.node_v2 import NodeV2
from src.utxo_v2 import UTXOSet


def test_snapshot_of_empty_chain():
    node = NodeV2(
        ChainV2(),
        UTXOSet(),
        network_id="kopi-mainnet-1",
    )

    snapshot = read_node_snapshot(node)

    assert snapshot.chain_blocks == ()
    assert snapshot.height == -1
    assert snapshot.network_id == "kopi-mainnet-1"
    assert snapshot.utxo_entries == {}
    assert snapshot.max_money == node.utxo_set.max_money


def test_snapshot_is_detached_from_later_chain_changes():
    node = NodeV2(
        ChainV2(),
        UTXOSet(),
        network_id="kopi-mainnet-1",
    )

    snapshot = read_node_snapshot(node)
    node.chain.blocks.append(object())

    assert snapshot.chain_blocks == ()
    assert snapshot.height == -1
