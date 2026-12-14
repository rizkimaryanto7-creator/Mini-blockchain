import unittest

from src.coinbase_v2 import CoinbaseV2, MAX_MONEY


NETWORK = "kopi-testnet-1"


def sample_coinbase(**changes):
    values = {
        "network_id": NETWORK,
        "height": 1,
        "miner_address": "kopi-testnet-miner",
        "subsidy": 50 * 100_000_000,
        "fees": 2_000,
    }
    values.update(changes)
    return CoinbaseV2(**values)


class CoinbaseV2Tests(unittest.TestCase):
    def test_valid_coinbase(self):
        tx = sample_coinbase()
        tx.validate()
        self.assertEqual(tx.payout, 50 * 100_000_000 + 2_000)

    def test_txid_is_deterministic(self):
        tx = sample_coinbase()
        self.assertEqual(tx.txid(), tx.txid())

    def test_txid_binds_network_height_and_payout(self):
        original = sample_coinbase()
        variants = [
            sample_coinbase(network_id="kopi-mainnet-1"),
            sample_coinbase(height=2),
            sample_coinbase(miner_address="another-miner"),
            sample_coinbase(subsidy=49 * 100_000_000),
            sample_coinbase(fees=2_001),
        ]
        for other in variants:
            with self.subTest(other=other):
                self.assertNotEqual(original.txid(), other.txid())

    def test_serialization_has_explicit_type(self):
        self.assertEqual(sample_coinbase().to_dict()["type"], "coinbase")

    def test_reject_unknown_network(self):
        with self.assertRaises(ValueError):
            sample_coinbase(network_id="unknown-network").validate()

    def test_reject_invalid_height(self):
        for height in (0, -1, True, 1.5):
            with self.subTest(height=height):
                with self.assertRaises(ValueError):
                    sample_coinbase(height=height).validate()

    def test_reject_invalid_subsidy_or_fees(self):
        for field, value in (
            ("subsidy", -1),
            ("subsidy", True),
            ("subsidy", 1.5),
            ("fees", -1),
            ("fees", True),
            ("fees", 1.5),
        ):
            with self.subTest(field=field, value=value):
                with self.assertRaises(ValueError):
                    sample_coinbase(**{field: value}).validate()

    def test_reject_payout_over_limit(self):
        with self.assertRaises(ValueError):
            sample_coinbase(subsidy=MAX_MONEY, fees=1).validate()

    def test_reject_invalid_miner_address(self):
        for address in ("", "bad\naddress", "x" * 129):
            with self.subTest(address=address):
                with self.assertRaises(ValueError):
                    sample_coinbase(miner_address=address).validate()


if __name__ == "__main__":
    unittest.main()
