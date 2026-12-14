import pytest

from src.coinbase_v1 import CoinbaseOutputV1, CoinbaseV1
from src.coinbase_validation_v1 import validate_coinbase_v1
from src.subsidy_v1 import INITIAL_SUBSIDY, MAX_MONEY


def coinbase(height=1, amount=INITIAL_SUBSIDY):
    return CoinbaseV1(
        block_height=height,
        extra_nonce=b"",
        outputs=(CoinbaseOutputV1(amount, b"\x42" * 20),),
    )


def validate(tx, height=1, fees=0, supply=0):
    return validate_coinbase_v1(
        tx,
        block_height=height,
        total_fees=fees,
        current_money_supply=supply,
    )


def test_exact_initial_subsidy_is_valid():
    assert validate(coinbase()) == INITIAL_SUBSIDY


def test_coinbase_may_claim_valid_transaction_fees():
    assert validate(coinbase(amount=INITIAL_SUBSIDY + 123), fees=123) == INITIAL_SUBSIDY + 123


def test_coinbase_cannot_claim_more_than_subsidy_and_fees():
    with pytest.raises(ValueError):
        validate(coinbase(amount=INITIAL_SUBSIDY + 1))


def test_coinbase_height_must_match_block():
    with pytest.raises(ValueError):
        validate(coinbase(height=2), height=1)


def test_coinbase_cannot_exceed_max_money():
    with pytest.raises(ValueError):
        validate(coinbase(amount=MAX_MONEY + 1))


@pytest.mark.parametrize("fees", [-1, 1.5, True, "1", MAX_MONEY + 1])
def test_invalid_fee_rejected(fees):
    with pytest.raises(ValueError):
        validate(coinbase(), fees=fees)


@pytest.mark.parametrize("supply", [-1, 1.5, True, "1", MAX_MONEY + 1])
def test_invalid_supply_rejected(supply):
    with pytest.raises(ValueError):
        validate(coinbase(), supply=supply)


def test_nominal_supply_cap_is_enforced():
    with pytest.raises(ValueError):
        validate(coinbase(), supply=MAX_MONEY - INITIAL_SUBSIDY + 1)


def test_zero_subsidy_height_cannot_create_unearned_coins():
    height = 210_000 * 33 + 1
    with pytest.raises(ValueError):
        validate(coinbase(height=height, amount=1), height=height)


def test_zero_subsidy_height_can_claim_valid_fees():
    height = 210_000 * 33 + 1
    assert validate(
        coinbase(height=height, amount=1),
        height=height,
        fees=1,
    ) == 1


def test_transaction_fees_are_not_new_issuance_at_supply_cap():
    # Suplai sudah tepat pada batas nominal.
    # Subsidi 50 koin tidak dapat diterbitkan lagi,
    # tetapi Coinbase boleh mengklaim fee dari transaksi.
    fee = 123
    tx = coinbase(amount=fee)

    assert validate(
        tx,
        height=1,
        fees=fee,
        supply=MAX_MONEY,
    ) == fee


def test_custom_max_money_cap_is_enforced():
    custom_max = INITIAL_SUBSIDY
    tx = coinbase(amount=INITIAL_SUBSIDY)

    # Suplai saat ini sudah mencapai batas khusus.
    with pytest.raises(ValueError, match="Penerbitan"):
        validate_coinbase_v1(
            tx,
            block_height=1,
            total_fees=0,
            current_money_supply=custom_max,
            max_money=custom_max,
        )


@pytest.mark.parametrize("limit", [0, -1, True, 1.5, "100"])
def test_invalid_custom_max_money_is_rejected(limit):
    with pytest.raises(ValueError, match="Batas suplai"):
        validate_coinbase_v1(
            coinbase(),
            block_height=1,
            total_fees=0,
            current_money_supply=0,
            max_money=limit,
        )


def test_subsidy_is_new_issuance_even_when_fees_exist():
    # Coinbase menerima subsidi + fee.
    # Fee tidak menambah suplai, tetapi subsidi tetap dihitung.
    fee = 123
    tx = coinbase(amount=INITIAL_SUBSIDY + fee)

    with pytest.raises(ValueError):
        validate(
            tx,
            height=1,
            fees=fee,
            supply=MAX_MONEY - INITIAL_SUBSIDY + 1,
        )
