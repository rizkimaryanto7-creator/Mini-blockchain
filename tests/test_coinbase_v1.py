import hashlib
import pytest

from src.coinbase_v1 import (
    CoinbaseOutputV1,
    CoinbaseV1,
    decode_compact_size,
    encode_compact_size,
)


def make_coinbase(height=1, nonce=b"\x01\x02", amount=5_000_000_000):
    return CoinbaseV1(
        block_height=height,
        extra_nonce=nonce,
        outputs=(CoinbaseOutputV1(amount, b"\x11" * 20),),
    )


@pytest.mark.parametrize("value", [0, 1, 252, 253, 254, 255, 65535, 65536,
                                  0xFFFFFFFF, 0x100000000, (1 << 64) - 1])
def test_compact_size_round_trip(value):
    encoded = encode_compact_size(value)
    decoded, end = decode_compact_size(encoded)
    assert decoded == value
    assert end == len(encoded)


@pytest.mark.parametrize("encoded", [
    b"\xfd\xfc\x00",
    b"\xfe\xff\xff\x00\x00",
    b"\xff\xff\xff\xff\xff\x00\x00\x00\x00",
    b"\xfd",
    b"\xfe\x00",
    b"\xff\x00",
])
def test_compact_size_rejects_nonminimal_or_truncated(encoded):
    with pytest.raises(ValueError):
        decode_compact_size(encoded)


def test_coinbase_binary_encoding_and_txid():
    tx = make_coinbase()
    raw = tx.serialize()

    assert raw[0] == 0x01
    assert raw[1:5] == b"\x01\x00\x00\x00"
    assert raw[5:13] == (1).to_bytes(8, "little")
    assert raw[13:14] == b"\x02"
    assert raw[14:16] == b"\x01\x02"
    assert raw[16:17] == b"\x01"
    assert raw[17:25] == (5_000_000_000).to_bytes(8, "little")
    assert raw[25:] == b"\x11" * 20

    expected = hashlib.sha256(hashlib.sha256(raw).digest()).digest()
    assert tx.txid_bytes() == expected
    assert tx.txid() == expected.hex()


def test_extra_nonce_changes_txid():
    assert make_coinbase(nonce=b"\x01").txid() != make_coinbase(nonce=b"\x02").txid()


@pytest.mark.parametrize("height", [0, -1, 1.5, True, "1"])
def test_invalid_height_rejected(height):
    with pytest.raises(ValueError):
        make_coinbase(height=height).serialize()


def test_output_requires_20_byte_hash():
    with pytest.raises(ValueError):
        CoinbaseOutputV1(10, b"\x01" * 19).serialize()


def test_output_amount_must_fit_uint64():
    with pytest.raises(ValueError):
        CoinbaseOutputV1(1 << 64, b"\x01" * 20).serialize()


def test_coinbase_output_count_limit():
    output = CoinbaseOutputV1(1, b"\x22" * 20)
    with pytest.raises(ValueError):
        CoinbaseV1(1, b"", (output,) * 101).serialize()


def test_coinbase_extra_nonce_limit():
    with pytest.raises(ValueError):
        make_coinbase(nonce=b"\x00" * 101).serialize()


def test_genesis_coinbase_rejected():
    with pytest.raises(ValueError):
        make_coinbase(height=0).serialize()


def test_empty_extra_nonce_is_allowed():
    tx = make_coinbase(nonce=b"")
    assert tx.serialize()[13:14] == b"\x00"


def test_coinbase_decode_round_trip():
    from src.coinbase_v1 import decode_coinbase_v1

    original = CoinbaseV1(
        block_height=123,
        extra_nonce=b"nonce-test",
        outputs=(
            CoinbaseOutputV1(12345, b"\x01" * 20),
            CoinbaseOutputV1(67890, b"\x02" * 20),
        ),
    )
    raw = original.serialize()
    decoded = decode_coinbase_v1(raw)

    assert decoded == original
    assert decoded.serialize() == raw
    assert decoded.txid() == original.txid()


@pytest.mark.parametrize("mutation", [
    lambda raw: raw + b"\x00",                 # trailing byte
    lambda raw: b"\x00" + raw[1:],             # jenis salah
    lambda raw: raw[:4],                       # field terpotong
    lambda raw: raw[:13] + b"\xfd\x01\x00" + raw[14:],  # nonce length nonminimal
    lambda raw: raw[:13] + b"\x65" + raw[14:], # nonce length 101
    lambda raw: raw[:16] + b"\x00" + raw[17:], # output count 0
])
def test_coinbase_decoder_rejects_malformed_data(mutation):
    from src.coinbase_v1 import decode_coinbase_v1

    raw = make_coinbase().serialize()
    with pytest.raises(ValueError):
        decode_coinbase_v1(mutation(raw))


def test_coinbase_decoder_rejects_truncated_output():
    from src.coinbase_v1 import decode_coinbase_v1

    raw = make_coinbase().serialize()
    with pytest.raises(ValueError):
        decode_coinbase_v1(raw[:-1])


def test_coinbase_decoder_rejects_non_bytes():
    from src.coinbase_v1 import decode_coinbase_v1

    with pytest.raises(ValueError):
        decode_coinbase_v1("not bytes")
