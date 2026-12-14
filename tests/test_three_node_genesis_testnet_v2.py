import socket
import time

from src.block_v2 import BlockV2
from src.chain_v2 import ChainV2
from src.coinbase_v2 import CoinbaseV2
from src.consensus_v2 import BlockHeader, TEST_POW_LIMIT_BITS, merkle_root
from src.genesis_config_v2 import GenesisAllocation, GenesisConfig
from src.node_v2 import NodeV2
from src.p2p_server_v2 import P2PServerV2, sync_from_peer
from src.state_replay_v2 import rebuild_utxo
from src.storage_v2 import load_chain, save_chain
from src.subsidy_v1 import block_subsidy


NETWORK = "kopi-testnet-1"
MAX_MONEY = 21_000_000 * 100_000_000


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


def make_node(genesis_chain, config, peer_id):
    chain = ChainV2(
        pow_limit_bits=config.pow_limit_bits,
        initial_bits=config.initial_bits,
    )
    chain.blocks = list(genesis_chain.blocks)

    utxo = rebuild_utxo(
        chain,
        config.to_genesis_outputs(),
        network_id=NETWORK,
        max_money=config.max_money,
        genesis_config=config,
    )
    return NodeV2(chain, utxo, network_id=NETWORK)


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_for_server(port, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(
                ("127.0.0.1", port), timeout=0.2
            ):
                return
        except OSError:
            time.sleep(0.05)
    raise AssertionError("P2P server tidak siap")


def test_three_node_genesis_testnet(tmp_path):
    config = make_config()
    genesis_path = "data/kopi-testnet-genesis-v2/chain-genesis-v2.json"
    config_path = "data/kopi-testnet-genesis-v2/genesis-config.json"

    import json
    from pathlib import Path

    assert json.loads(
        Path(config_path).read_text(encoding="utf-8")
    ) == config.to_dict()

    genesis_chain = load_chain(genesis_path)
    assert genesis_chain.height() == 0
    assert genesis_chain.tip().txids == [config.genesis_txid()]

    node_a = make_node(genesis_chain, config, "node-a")
    node_b = make_node(genesis_chain, config, "node-b")
    node_c = make_node(genesis_chain, config, "node-c")

    coinbase = CoinbaseV2(
        network_id=NETWORK,
        height=1,
        miner_address="kopi-testnet-miner",
        subsidy=block_subsidy(1),
        fees=0,
    )
    txids = [coinbase.txid()]
    header = BlockHeader(
        version=1,
        previous_hash=node_a.chain.tip().hash_hex(),
        merkle_root_hash=merkle_root(txids),
        timestamp=config.timestamp + 1,
        bits=config.initial_bits,
        nonce=0,
    )
    assert header.mine(config.pow_limit_bits, max_nonce=100_000)

    block = BlockV2(
        height=1,
        header=header,
        txids=txids,
        transactions=(coinbase,),
    )

    node_a.accept_block(block, max_timestamp=header.timestamp)
    assert node_a.chain.height() == 1

    port = free_port()
    server = P2PServerV2(
        node_a,
        peer_id="node-a",
        host="127.0.0.1",
        port=port,
        timeout=3,
    )
    server.start()

    try:
        wait_for_server(port)

        accepted_b = sync_from_peer(
            node_b,
            "127.0.0.1",
            port,
            peer_id="node-b",
            max_timestamp=header.timestamp,
            timeout=5,
        )
        accepted_c = sync_from_peer(
            node_c,
            "127.0.0.1",
            port,
            peer_id="node-c",
            max_timestamp=header.timestamp,
            timeout=5,
        )

        assert node_a.chain.height() == 1
        assert node_b.chain.height() == 1
        assert node_c.chain.height() == 1

        expected_hash = node_a.chain.tip().hash_hex()
        expected_work = node_a.chain.chainwork()
        expected_entries = node_a.utxo_set._entries.copy()
        expected_supply = node_a.utxo_set.issued_supply

        for node in (node_b, node_c):
            assert node.chain.tip().hash_hex() == expected_hash
            assert node.chain.chainwork() == expected_work
            assert node.utxo_set._entries == expected_entries
            assert node.utxo_set.issued_supply == expected_supply

        recovery_path = tmp_path / "recovered-chain.json"
        save_chain(node_a.chain, recovery_path)
        recovered_chain = load_chain(recovery_path)
        recovered_utxo = rebuild_utxo(
            recovered_chain,
            config.to_genesis_outputs(),
            network_id=NETWORK,
            max_money=config.max_money,
            genesis_config=config,
        )

        assert recovered_chain.tip().hash_hex() == expected_hash
        assert recovered_chain.chainwork() == expected_work
        assert recovered_utxo._entries == expected_entries
        assert recovered_utxo.issued_supply == expected_supply

        print("Node B accepted:", accepted_b)
        print("Node C accepted:", accepted_c)
        print("Genesis hash:", genesis_chain.tip().hash_hex())
        print("Final tip:", expected_hash)
        print("Height:", node_a.chain.height())
        print("Chainwork:", expected_work)
        print("UTXO count:", len(expected_entries))
        print("Issued supply:", expected_supply)
        print("Three-node testnet: PASS")
    finally:
        server.close()
