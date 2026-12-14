import socket
import time

from src.block_v2 import BlockV2
from src.coinbase_v2 import CoinbaseV2
from src.consensus_v2 import (
    BlockHeader,
    TEST_POW_LIMIT_BITS,
    merkle_root,
)
from src.genesis_config_v2 import GenesisAllocation, GenesisConfig
from src.node_v2 import NodeV2
from src.p2p_server_v2 import P2PServerV2
from src.state_replay_v2 import rebuild_utxo
from src.storage_v2 import load_chain
from src.subsidy_v1 import block_subsidy


NETWORK = "kopi-testnet-1"
MAX_MONEY = 21_000_000 * 100_000_000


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
    raise AssertionError(f"Server port {port} tidak siap")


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


def make_node(genesis_chain, config):
    from src.chain_v2 import ChainV2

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


def test_three_node_automatic_block_relay():
    config = make_config()
    genesis_chain = load_chain(
        "data/kopi-testnet-genesis-v2/chain-genesis-v2.json"
    )

    assert genesis_chain.height() == 0

    node_a = make_node(genesis_chain, config)
    node_b = make_node(genesis_chain, config)
    node_c = make_node(genesis_chain, config)

    nodes = (node_a, node_b, node_c)
    names = ("node-a", "node-b", "node-c")
    ports = (free_port(), free_port(), free_port())

    servers = [
        P2PServerV2(
            node,
            peer_id=name,
            host="127.0.0.1",
            port=port,
            timeout=5,
        )
        for node, name, port in zip(nodes, names, ports)
    ]

    try:
        for server in servers:
            server.start()

        for port in ports:
            wait_for_server(port)

        # Membentuk ring A -> B -> C -> A.
        servers[0].connect_peer("127.0.0.1", ports[1])
        servers[1].connect_peer("127.0.0.1", ports[2])
        servers[2].connect_peer("127.0.0.1", ports[0])

        coinbase = CoinbaseV2(
            network_id=NETWORK,
            height=1,
            miner_address="kopi-testnet-miner",
            subsidy=block_subsidy(1),
            fees=0,
        )

        txids = [coinbase.txid()]
        timestamp = config.timestamp + 1

        header = BlockHeader(
            version=1,
            previous_hash=node_a.chain.tip().hash_hex(),
            merkle_root_hash=merkle_root(txids),
            timestamp=timestamp,
            bits=config.initial_bits,
            nonce=0,
        )

        assert header.mine(
            config.pow_limit_bits,
            max_nonce=100_000,
        )

        block = BlockV2(
            height=1,
            header=header,
            txids=txids,
            transactions=(coinbase,),
        )

        # Node A menerima blok melalui validasi konsensus dan UTXO.
        node_a.accept_block(
            block,
            max_timestamp=timestamp,
        )

        # Siarkan blok ke peer. B dan C harus meneruskannya otomatis.
        sent = servers[0].broadcast_block(block.hash_hex())
        assert sent, "Node A tidak mengirim inventory ke peer."

        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if all(node.chain.height() == 1 for node in nodes):
                break
            time.sleep(0.1)

        assert all(
            node.chain.height() == 1 for node in nodes
        ), "Blok tidak sampai ke seluruh node."

        expected_hash = node_a.chain.tip().hash_hex()
        expected_entries = node_a.utxo_set._entries.copy()
        expected_supply = node_a.utxo_set.issued_supply
        expected_work = node_a.chain.chainwork()

        for name, node in zip(names, nodes):
            assert node.chain.tip().hash_hex() == expected_hash
            assert node.chain.chainwork() == expected_work
            assert node.utxo_set._entries == expected_entries
            assert node.utxo_set.issued_supply == expected_supply

            print(
                f"{name}: height={node.chain.height()} "
                f"tip={node.chain.tip().hash_hex()}"
            )

        print("BLOCK RELAY: PASS")
        print("Three-node automatic propagation: PASS")

    finally:
        for server in reversed(servers):
            server.close()


if __name__ == "__main__":
    test_three_node_automatic_block_relay()
