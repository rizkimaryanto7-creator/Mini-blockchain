"""Protokol pesan P2P V2 dengan validasi struktur dan batas ukuran."""

import json
import re

from src.strict_json_v2 import strict_json_loads

PROTOCOL_VERSION = 1
MAX_MESSAGE_BYTES = 1_000_000
MAX_PEER_ID_LENGTH = 128
MAX_INVENTORY_ITEMS = 500
MAX_HEIGHT = 0x7FFFFFFFFFFFFFFF

# Batas chainwork: maksimal (MAX_HEIGHT + 1) blok,
# masing-masing memiliki work paling besar 2**255.
MAX_CHAINWORK = 1 << 318
MAX_CHAINWORK_DIGITS = len(str(MAX_CHAINWORK))

_HEX_256 = re.compile(r"^[0-9a-f]{64}$")


def validate_chainwork(value):
    """Validasi chainwork desimal kanonis dengan batas teoritis."""
    if (
        not isinstance(value, str)
        or not value
        or len(value) > MAX_CHAINWORK_DIGITS
        or any(char < "0" or char > "9" for char in value)
        or (len(value) > 1 and value[0] == "0")
    ):
        raise ValueError("Format chainwork tidak valid")

    result = int(value)

    if result > MAX_CHAINWORK:
        raise ValueError("Chainwork melampaui batas teoritis")

    return result

ALLOWED_TYPES = frozenset({
    "hello",
    "ping",
    "pong",
    "get_tip",
    "tip",
    "get_headers",
    "headers",
    "get_block",
    "block",
    "get_mempool",
    "inventory",
    "inventory_ack",
    "get_data",
    "transaction",
    "reject",
})


def _require_int(value, field, minimum=0, maximum=MAX_HEIGHT):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"{field} tidak valid")


def _require_hash(value, field):
    if not isinstance(value, str) or not _HEX_256.fullmatch(value):
        raise ValueError(f"{field} harus berupa hash 32-byte hex lowercase")


def validate_message(message):
    """Validasi envelope dan field dasar pesan P2P."""
    if not isinstance(message, dict):
        raise ValueError("Pesan harus berupa object JSON")

    if message.get("version") != PROTOCOL_VERSION or type(
        message.get("version")
    ) is not int:
        raise ValueError("Versi protokol tidak didukung")

    message_type = message.get("type")
    if not isinstance(message_type, str):
        raise ValueError("Jenis pesan harus berupa string")
    if message_type not in ALLOWED_TYPES:
        raise ValueError("Jenis pesan tidak dikenal")

    # Setiap tipe memiliki skema field yang ketat.
    schemas = {
        "hello": {"peer_id", "network_id", "height"},
        "ping": {"nonce"},
        "pong": {"nonce"},
        "get_tip": set(),
        "tip": {"height", "block_hash", "chainwork"},
        "get_headers": {"start_height", "count"},
        "headers": {"items"},
        "get_block": {"block_hash"},
        "block": {"block_hash", "payload"},
        "get_mempool": set(),
        "inventory": {"items"},
        "inventory_ack": {"accepted_count"},
        "get_data": {"kind", "item_hash"},
        "transaction": {"txid", "payload"},
        "reject": {"code", "reason"},
    }

    expected = {"version", "type"} | schemas[message_type]
    if set(message) != expected:
        raise ValueError("Field pesan tidak sesuai skema")

    if message_type == "hello":
        peer_id = message["peer_id"]
        network_id = message["network_id"]
        if (
            not isinstance(peer_id, str)
            or not peer_id
            or len(peer_id) > MAX_PEER_ID_LENGTH
            or not peer_id.isprintable()
        ):
            raise ValueError("peer_id tidak valid")
        if (
            not isinstance(network_id, str)
            or network_id not in ("kopi-mainnet-1", "kopi-testnet-1")
        ):
            raise ValueError("network_id tidak didukung")
        _require_int(message["height"], "height")

    elif message_type in ("ping", "pong"):
        _require_int(message["nonce"], "nonce", maximum=0xFFFFFFFFFFFFFFFF)

    elif message_type == "tip":
        _require_int(message["height"], "height")
        _require_hash(message["block_hash"], "block_hash")
        validate_chainwork(message["chainwork"])

    elif message_type == "get_headers":
        _require_int(message["start_height"], "start_height")
        _require_int(message["count"], "count", minimum=1, maximum=200)

    elif message_type == "headers":
        items = message["items"]
        if not isinstance(items, list) or len(items) > 200:
            raise ValueError("Daftar headers tidak valid")
        for item in items:
            if not isinstance(item, dict) or set(item) != {
                "height", "block_hash", "previous_hash"
            }:
                raise ValueError("Header inventory tidak valid")
            _require_int(item["height"], "header.height")
            _require_hash(item["block_hash"], "header.block_hash")
            _require_hash(item["previous_hash"], "header.previous_hash")

    elif message_type in ("get_block",):
        _require_hash(message["block_hash"], "block_hash")

    elif message_type == "block":
        _require_hash(message["block_hash"], "block_hash")
        if not isinstance(message["payload"], dict):
            raise ValueError("Payload blok harus berupa object")

    elif message_type == "inventory":
        items = message["items"]
        if not isinstance(items, list) or len(items) > MAX_INVENTORY_ITEMS:
            raise ValueError("Inventory tidak valid")
        for item in items:
            if not isinstance(item, dict) or set(item) != {"kind", "hash"}:
                raise ValueError("Item inventory tidak valid")
            if item["kind"] not in ("block", "transaction"):
                raise ValueError("Jenis inventory tidak valid")
            _require_hash(item["hash"], "inventory.hash")

    elif message_type == "inventory_ack":
        _require_int(
            message["accepted_count"],
            "accepted_count",
            maximum=MAX_INVENTORY_ITEMS,
        )

    elif message_type == "get_data":
        if message["kind"] not in ("block", "transaction"):
            raise ValueError("Jenis data tidak valid")
        _require_hash(message["item_hash"], "item_hash")

    elif message_type == "transaction":
        _require_hash(message["txid"], "txid")
        if not isinstance(message["payload"], dict):
            raise ValueError("Payload transaksi harus berupa object")

    elif message_type == "reject":
        if (
            not isinstance(message["code"], str)
            or not message["code"]
            or len(message["code"]) > 64
        ):
            raise ValueError("Kode penolakan tidak valid")
        if (
            not isinstance(message["reason"], str)
            or len(message["reason"]) > 256
            or not message["reason"].isprintable()
        ):
            raise ValueError("Alasan penolakan tidak valid")

    return message


def encode_message(message):
    """Validasi dan serialisasi pesan dengan ukuran maksimum."""
    validate_message(message)
    try:
        raw = json.dumps(
            message,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ValueError("Pesan tidak dapat diserialisasi") from exc

    if len(raw) > MAX_MESSAGE_BYTES:
        raise ValueError("Pesan melewati batas ukuran")
    return raw


def decode_message(raw):
    """Decode pesan JSON tanpa menerima payload berukuran berlebihan."""
    if not isinstance(raw, (bytes, bytearray)):
        raise ValueError("Data pesan harus berupa bytes")
    if not raw or len(raw) > MAX_MESSAGE_BYTES:
        raise ValueError("Ukuran pesan tidak valid")

    try:
        message = strict_json_loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise ValueError("JSON pesan tidak valid") from exc

    return validate_message(message)
