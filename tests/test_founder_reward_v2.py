import pytest

from src.crypto_v2 import address_from_public_key, public_key_from_private_key
from src.coinbase_v2 import CoinbaseV2
from src.subsidy_v1 import block_subsidy
from src.transaction_v2 import OutPoint
from src.utxo_v2 import UTXOSet

NETWORK = "kopi-mainnet-1"

FOUNDER = address_from_public_key(
    public_key_from_private_key("11".zfill(64)), hrp="kopi"
)
OTHER_FOUNDER = address_from_public_key(
    public_key_from_private_key("33".zfill(64)), hrp="kopi"
)
MINER = address_from_public_key(
    public_key_from_private_key("22".zfill(64)), hrp="kopi"
)


def make_coinbase(height=1, founder=FOUNDER, fees=0):
    return CoinbaseV2(
        network_id=NETWORK,
        height=height,
        miner_address=MINER,
        subsidy=block_subsidy(height),
        fees=fees,
        founder_address=founder,
    )


def apply_founder_block(utxos, coinbase, founder=FOUNDER):
    return utxos.apply_block_atomically(
        coinbase,
        [],
        block_height=coinbase.height,
        expected_network_id=NETWORK,
        founder_address=founder,
        founder_activation_height=1,
    )


def test_founder_receives_five_percent_and_miner_receives_remainder():
    utxos = UTXOSet()
    coinbase = make_coinbase(fees=0)

    apply_founder_block(utxos, coinbase)

    founder_reward = coinbase.subsidy * 5 // 100
    miner_reward = coinbase.subsidy - founder_reward

    miner_output = utxos.get(OutPoint(coinbase.txid(), 0))
    founder_output = utxos.get(OutPoint(coinbase.txid(), 1))

    assert miner_output.amount == miner_reward
    assert miner_output.recipient_address == MINER
    assert founder_output.amount == founder_reward
    assert founder_output.recipient_address == FOUNDER
    assert utxos.issued_supply == coinbase.subsidy
    assert len(utxos) == 2


def test_wrong_founder_address_is_rejected_atomically():
    utxos = UTXOSet()
    coinbase = make_coinbase(founder=OTHER_FOUNDER)

    before_supply = utxos.issued_supply
    before_count = len(utxos)

    with pytest.raises(ValueError, match="Alamat founder Coinbase"):
        apply_founder_block(utxos, coinbase)

    assert utxos.issued_supply == before_supply
    assert len(utxos) == before_count


def test_legacy_coinbase_works_without_founder_configuration():
    utxos = UTXOSet()
    coinbase = CoinbaseV2(
        network_id=NETWORK,
        height=1,
        miner_address=MINER,
        subsidy=block_subsidy(1),
        fees=0,
    )

    utxos.apply_block_atomically(
        coinbase,
        [],
        block_height=1,
        expected_network_id=NETWORK,
    )

    output = utxos.get(OutPoint(coinbase.txid(), 0))
    assert output is not None
    assert output.amount == coinbase.subsidy
    assert output.recipient_address == MINER
    assert utxos.issued_supply == coinbase.subsidy
    assert len(utxos) == 1


def test_wrong_network_hrp_is_rejected():
    testnet_address = address_from_public_key(
        public_key_from_private_key("11".zfill(64)), hrp="tkopi"
    )

    with pytest.raises(ValueError, match="founder address"):
        make_coinbase(founder=testnet_address).validate()
