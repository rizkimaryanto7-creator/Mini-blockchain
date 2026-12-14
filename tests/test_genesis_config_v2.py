import pytest

from src.genesis_config_v2 import GenesisAllocation, GenesisConfig
from src.consensus_v2 import TEST_POW_LIMIT_BITS


def make_config(
    *,
    network_id="kopi-mainnet-1",
    timestamp=100,
    pow_limit_bits=TEST_POW_LIMIT_BITS,
    initial_bits=TEST_POW_LIMIT_BITS,
    max_money=1000,
    allocations=None,
):
    if allocations is None:
        allocations = (
            GenesisAllocation("alice", 600),
            GenesisAllocation("bob", 400),
        )

    return GenesisConfig(
        network_id=network_id,
        timestamp=timestamp,
        pow_limit_bits=pow_limit_bits,
        initial_bits=initial_bits,
        max_money=max_money,
        allocations=allocations,
    )


def test_valid_config_has_stable_hash():
    config = make_config()

    config.validate()

    assert config.config_hash() == config.config_hash()
    assert len(config.config_hash()) == 64


def test_allocation_order_does_not_change_config_hash():
    first = make_config(
        allocations=(
            GenesisAllocation("alice", 600),
            GenesisAllocation("bob", 400),
        )
    )
    second = make_config(
        allocations=(
            GenesisAllocation("bob", 400),
            GenesisAllocation("alice", 600),
        )
    )

    assert first.canonical_bytes() == second.canonical_bytes()
    assert first.config_hash() == second.config_hash()


@pytest.mark.parametrize(
    "changes",
    [
        {"network_id": "kopi-testnet-1"},
        {"timestamp": 101},
        {"max_money": 1001},
        {"allocations": (
            GenesisAllocation("alice", 599),
            GenesisAllocation("bob", 401),
        )},
    ],
)
def test_config_hash_changes_when_configuration_changes(changes):
    original = make_config()
    changed = make_config(**changes)

    assert original.config_hash() != changed.config_hash()


def test_duplicate_allocation_addresses_are_rejected():
    config = make_config(
        allocations=(
            GenesisAllocation("alice", 500),
            GenesisAllocation("alice", 500),
        )
    )

    with pytest.raises(ValueError, match="duplikat"):
        config.config_hash()


def test_allocation_total_cannot_exceed_max_money():
    config = make_config(
        allocations=(
            GenesisAllocation("alice", 600),
            GenesisAllocation("bob", 401),
        )
    )

    with pytest.raises(ValueError, match="melebihi max_money"):
        config.validate()


def test_unsupported_network_is_rejected():
    config = make_config(network_id="unknown-network-1")

    with pytest.raises(ValueError, match="Network ID"):
        config.validate()


def test_invalid_timestamp_is_rejected():
    config = make_config(timestamp=-1)

    with pytest.raises(ValueError, match="Timestamp genesis"):
        config.validate()


def test_genesis_txid_is_deterministic():
    first = make_config()
    second = make_config()

    assert first.genesis_txid() == second.genesis_txid()
    assert len(first.genesis_txid()) == 64


def test_genesis_outputs_are_sorted_and_deterministic():
    from src.transaction_v2 import OutPoint

    first = make_config(
        allocations=(
            GenesisAllocation("bob", 400),
            GenesisAllocation("alice", 600),
        )
    )
    second = make_config()

    outputs_a = first.to_genesis_outputs()
    outputs_b = second.to_genesis_outputs()

    assert outputs_a == outputs_b
    assert outputs_a[0] == (
        OutPoint(first.genesis_txid(), 0), 600, "alice"
    )
    assert outputs_a[1] == (
        OutPoint(first.genesis_txid(), 1), 400, "bob"
    )


def test_genesis_output_identity_changes_with_network():
    mainnet = make_config(network_id="kopi-mainnet-1")
    testnet = make_config(network_id="kopi-testnet-1")

    assert mainnet.genesis_txid() != testnet.genesis_txid()


def test_genesis_outputs_can_initialize_utxo_for_replay():
    from src.utxo_v2 import UTXOSet

    config = make_config()
    utxos = UTXOSet(max_money=config.max_money)

    for outpoint, amount, address in config.to_genesis_outputs():
        utxos.add_genesis_output(outpoint, amount, address)

    assert len(utxos) == 2
    assert sum(entry.amount for entry in utxos._entries.values()) == 1000
def test_genesis_config_integrates_with_state_replay():
    from src.chain_v2 import ChainV2, ZERO_HASH
    from src.consensus_v2 import BlockHeader, merkle_root
    from src.block_v2 import BlockV2
    from src.state_replay_v2 import rebuild_utxo
    from src.utxo_v2 import UTXOSet

    config = make_config()
    chain = ChainV2(
        pow_limit_bits=config.pow_limit_bits,
        initial_bits=config.initial_bits,
    )

    txids = [config.genesis_txid()]
    header = BlockHeader(
        version=1,
        previous_hash=ZERO_HASH,
        merkle_root_hash=merkle_root(txids),
        timestamp=config.timestamp,
        bits=config.initial_bits,
        nonce=0,
    )
    assert header.mine(config.pow_limit_bits, max_nonce=100_000)

    genesis = BlockV2(
        height=0,
        header=header,
        txids=txids,
        transactions=None,
    )
    chain.add_block(genesis, max_timestamp=config.timestamp)

    rebuilt = rebuild_utxo(
        chain,
        config.to_genesis_outputs(),
        network_id=config.network_id,
        max_money=config.max_money,
        genesis_config=config,
    )

    assert isinstance(rebuilt, UTXOSet)
    assert len(rebuilt) == 2
    assert rebuilt.max_money == config.max_money

    entries = [
        rebuilt.get(outpoint)
        for outpoint, _, _ in config.to_genesis_outputs()
    ]
    assert [entry.amount for entry in entries] == [600, 400]
    assert [entry.recipient_address for entry in entries] == [
        "alice", "bob"
    ]


def test_genesis_replay_rejects_wrong_genesis_txid():
    from src.chain_v2 import ChainV2, ZERO_HASH
    from src.consensus_v2 import BlockHeader, merkle_root
    from src.block_v2 import BlockV2
    from src.state_replay_v2 import rebuild_utxo

    config = make_config()
    chain = ChainV2(
        pow_limit_bits=config.pow_limit_bits,
        initial_bits=config.initial_bits,
    )
    txids = ["00" * 32]
    header = BlockHeader(
        version=1,
        previous_hash=ZERO_HASH,
        merkle_root_hash=merkle_root(txids),
        timestamp=config.timestamp,
        bits=config.initial_bits,
        nonce=0,
    )
    assert header.mine(config.pow_limit_bits, max_nonce=100_000)
    chain.add_block(
        BlockV2(0, header, txids, transactions=None),
        max_timestamp=config.timestamp,
    )

    with pytest.raises(ValueError, match="TXID blok genesis"):
        rebuild_utxo(
            chain,
            config.to_genesis_outputs(),
            network_id=config.network_id,
            max_money=config.max_money,
            genesis_config=config,
        )


def test_genesis_config_replay_rejects_wrong_network():
    from src.chain_v2 import ChainV2
    from src.state_replay_v2 import rebuild_utxo

    config = make_config(network_id="kopi-mainnet-1")
    chain = ChainV2(
        pow_limit_bits=config.pow_limit_bits,
        initial_bits=config.initial_bits,
    )

    with pytest.raises(ValueError, match="Network ID"):
        rebuild_utxo(
            chain,
            config.to_genesis_outputs(),
            network_id="unknown-network-1",
            max_money=config.max_money,
        )
