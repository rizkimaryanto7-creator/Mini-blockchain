import socket
import time

from src.block_v2 import BlockV2
from src.chain_v2 import ChainV2
from src.coinbase_v2 import CoinbaseV2
from src.consensus_v2 import (
    BlockHeader,
    TEST_POW_LIMIT_BITS,
    merkle_root,
)
from src.genesis_config_v2 import GenesisAllocation, GenesisConfig
from src.node_v2 import NodeV2
from src.p2p_server_v2 import P2PServerV2, sync_from_peer
from src.state_replay_v2 import rebuild_utxo
from src.storage_v2 import load_chain
from src.subsidy_v1 import block_subsidy


NETWORK = "kopi-testnet-1"
MAX_MONEY = 21_000_000 * 100_000_000
GENESIS_PATH = "data/kopi-testnet-genesis-v2/chain-genesis-v2.json"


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


def make_node(genesis, config):
    chain = ChainV2(
        pow_limit_bits=config.pow_limit_bits,
        initial_bits=config.initial_bits,
    )
    chain.blocks = list(genesis.blocks)

    utxo = rebuild_utxo(
        chain,
        config.to_genesis_outputs(),
        network_id=NETWORK,
        max_money=config.max_money,
        genesis_config=config,
    )

    return NodeV2(chain, utxo, network_id=NETWORK)


def make_coinbase_block(previous_hash, height, timestamp, miner):
    coinbase = CoinbaseV2(
        network_id=NETWORK,
        height=height,
        miner_address=miner,
        subsidy=block_subsidy(height),
        fees=0,
    )

    transactions = (coinbase,)
    txids = [tx.txid() for tx in transactions]

    header = BlockHeader(
        version=1,
        previous_hash=previous_hash,
        merkle_root_hash=merkle_root(txids),
        timestamp=timestamp,
        bits=TEST_POW_LIMIT_BITS,
        nonce=0,
    )

    if not header.mine(TEST_POW_LIMIT_BITS, max_nonce=100_000):
        raise RuntimeError("Mining blok tes gagal")

    return BlockV2(
        height=height,
        header=header,
        txids=txids,
        transactions=transactions,
    )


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


def test_tcp_fork_reorganization_selects_greater_chainwork(tmp_path):
    config = make_config()
    genesis = load_chain(GENESIS_PATH)

    assert genesis.height() == 0

    local_node = make_node(genesis, config)
    peer_node = make_node(genesis, config)

    genesis_hash = genesis.tip().hash_hex()

    # Cabang lokal A: satu blok.
    block_a1 = make_coinbase_block(
        genesis_hash,
        1,
        config.timestamp + 1,
        "kopi-miner-branch-a",
    )

    local_node.accept_block(
        block_a1,
        max_timestamp=block_a1.header.timestamp,
    )

    # Cabang peer B: dua blok dengan genesis yang sama,
    # tetapi blok pertama berbeda dari cabang A.
    block_b1 = make_coinbase_block(
        genesis_hash,
        1,
        config.timestamp + 2,
        "kopi-miner-branch-b",
    )

    block_b2 = make_coinbase_block(
        block_b1.hash_hex(),
        2,
        config.timestamp + 3,
        "kopi-miner-branch-b",
    )

    peer_node.accept_block(
        block_b1,
        max_timestamp=block_b1.header.timestamp,
    )

    peer_node.accept_block(
        block_b2,
        max_timestamp=block_b2.header.timestamp,
    )

    assert block_a1.hash_hex() != block_b1.hash_hex()
    assert local_node.chain.height() == 1
    assert peer_node.chain.height() == 2
    assert peer_node.chain.chainwork() > local_node.chain.chainwork()

    local_chain_object = local_node.chain
    local_utxo_object = local_node.utxo_set

    port = free_port()

    server = P2PServerV2(
        peer_node,
        peer_id="kopi-fork-peer",
        host="127.0.0.1",
        port=port,
        timeout=3,
    )

    server.start()

    try:
        wait_for_server(port)

        accepted = sync_from_peer(
            local_node,
            "127.0.0.1",
            port,
            peer_id="kopi-fork-client",
            max_timestamp=config.timestamp + 3,
            timeout=5,
            batch_size=200,
            genesis_outputs=config.to_genesis_outputs(),
            genesis_config=config,
            persist_path=tmp_path / "winning-chain.json",
        )

        assert accepted == 1

        # Pastikan cabang peer menjadi rantai aktif.
        assert local_node.chain.tip().hash_hex() == block_b2.hash_hex()
        assert local_node.chain.height() == 2

        # Pastikan chainwork lokal sama dengan peer.
        assert local_node.chain.chainwork() == peer_node.chain.chainwork()

        # Pastikan objek aktif tetap dipertahankan.
        assert local_node.chain is local_chain_object
        assert local_node.utxo_set is local_utxo_object

        # Pastikan state UTXO hasil replay sama dengan peer.
        assert (
            local_node.utxo_set._entries
            == peer_node.utxo_set._entries
        )
        assert (
            local_node.utxo_set.issued_supply
            == peer_node.utxo_set.issued_supply
        )

        # Simulasi restart: muat chain dari disk dan replay UTXO.
        persisted_chain = load_chain(
            tmp_path / "winning-chain.json"
        )
        rebuilt_utxo = rebuild_utxo(
            persisted_chain,
            config.to_genesis_outputs(),
            network_id=config.network_id,
            max_money=config.max_money,
            genesis_config=config,
        )

        assert persisted_chain.tip().hash_hex() == block_b2.hash_hex()
        assert persisted_chain.chainwork() == local_node.chain.chainwork()
        assert rebuilt_utxo._entries == local_node.utxo_set._entries
        assert rebuilt_utxo.issued_supply == local_node.utxo_set.issued_supply

        print("Restart persistence: PASS")
        print("Local branch A height:", 1)
        print("Peer branch B height:", 2)
        print("Reorganization accepted:", accepted)
        print("Winning tip:", local_node.chain.tip().hash_hex())
        print("Winning chainwork:", local_node.chain.chainwork())
        print("UTXO entries:", len(local_node.utxo_set._entries))
        print("TCP fork reorganization: PASS")

    finally:
        server.close()
