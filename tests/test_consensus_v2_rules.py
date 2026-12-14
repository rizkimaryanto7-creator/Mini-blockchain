import pytest

from src.coinbase_v2 import CoinbaseV2
from src.subsidy_v1 import block_subsidy, MAX_MONEY
from src.transaction_v2 import OutPoint
from src.utxo_v2 import UTXOSet


NETWORK = "kopi-mainnet-1"
MINER = "kopi-test-miner"


def test_subsidy_schedule():
    assert block_subsidy(0) == 0
    assert block_subsidy(1) == 50 * 100_000_000
    assert block_subsidy(210_000) == 50 * 100_000_000
    assert block_subsidy(210_001) == 25 * 100_000_000


def test_coinbase_rejects_wrong_subsidy():
    utxos = UTXOSet()
    coinbase = CoinbaseV2(
        network_id=NETWORK,
        height=1,
        miner_address=MINER,
        subsidy=1,
        fees=0,
    )

    with pytest.raises(ValueError):
        utxos.apply_block_atomically(
            coinbase,
            (),
            block_height=1,
            expected_network_id=NETWORK,
            network_id=NETWORK,
        )

    assert len(utxos) == 0
    assert utxos.issued_supply == 0


def test_coinbase_rejects_wrong_network():
    utxos = UTXOSet()
    coinbase = CoinbaseV2(
        network_id="kopi-testnet-1",
        height=1,
        miner_address=MINER,
        subsidy=block_subsidy(1),
        fees=0,
    )

    with pytest.raises(ValueError):
        utxos.apply_block_atomically(
            coinbase,
            (),
            block_height=1,
            expected_network_id=NETWORK,
            network_id=NETWORK,
        )

    assert len(utxos) == 0
    assert utxos.issued_supply == 0


def test_genesis_historical_issuance_limit():
    utxos = UTXOSet(max_money=100)
    utxos.add_genesis_output(
        OutPoint("a" * 64, 0), 80, "genesis-owner"
    )

    with pytest.raises(ValueError):
        utxos.add_genesis_output(
            OutPoint("b" * 64, 0), 21, "another-owner"
        )

    assert utxos.issued_supply == 80
    assert len(utxos) == 1


def test_failed_coinbase_does_not_change_existing_state():
    utxos = UTXOSet()
    utxos.add_genesis_output(
        OutPoint("a" * 64, 0), 100, "genesis-owner"
    )
    before_entries = utxos._entries.copy()
    before_supply = utxos.issued_supply

    bad = CoinbaseV2(
        network_id=NETWORK,
        height=1,
        miner_address=MINER,
        subsidy=1,
        fees=0,
    )

    with pytest.raises(ValueError):
        utxos.apply_block_atomically(
            bad,
            (),
            block_height=1,
            expected_network_id=NETWORK,
            network_id=NETWORK,
        )

    assert utxos._entries == before_entries
    assert utxos.issued_supply == before_supply


def test_default_money_cap_is_21_million_coins():
    assert UTXOSet().max_money == MAX_MONEY
