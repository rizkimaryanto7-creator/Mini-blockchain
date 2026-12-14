"""Pengelolaan peer dan deduplikasi inventory P2P V2."""

import re
import threading
from collections import OrderedDict

_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_MAX_PEER_ID = 128
_MAX_SEEN_LIMIT = 100_000

class PeerManagerV2:
    """Registry peer aktif dan cache inventory berbatas."""

    def __init__(
        self,
        *,
        local_peer_id,
        max_peers=32,
        max_seen=10_000,
    ):
        if (
            not isinstance(local_peer_id, str)
            or not local_peer_id
            or len(local_peer_id) > _MAX_PEER_ID
        ):
            raise ValueError("local_peer_id tidak valid")

        if type(max_peers) is not int or not 1 <= max_peers <= 1024:
            raise ValueError("max_peers harus antara 1 dan 1024")

        if type(max_seen) is not int or not 1 <= max_seen <= _MAX_SEEN_LIMIT:
            raise ValueError("max_seen tidak valid")

        self.local_peer_id = local_peer_id
        self.max_peers = max_peers
        self.max_seen = max_seen

        self._lock = threading.RLock()
        self._peers = {}
        self._seen = OrderedDict()

    @staticmethod
    def _validate_item(kind, item_hash):
        if kind not in ("block", "transaction"):
            raise ValueError("Jenis inventory tidak valid")
        if (
            not isinstance(item_hash, str)
            or not _HASH_RE.fullmatch(item_hash)
        ):
            raise ValueError("Hash inventory tidak valid")

    def register(self, peer_id, transport):
        """Daftarkan transport peer yang sudah melalui handshake."""
        if (
            not isinstance(peer_id, str)
            or not peer_id
            or len(peer_id) > _MAX_PEER_ID
            or not peer_id.isprintable()
        ):
            raise ValueError("peer_id tidak valid")

        if peer_id == self.local_peer_id:
            raise ValueError("Tidak boleh mendaftarkan diri sendiri")

        if not callable(getattr(transport, "send", None)):
            raise TypeError("Transport harus menyediakan send()")

        with self._lock:
            if peer_id in self._peers:
                raise ValueError("Peer sudah terdaftar")

            if len(self._peers) >= self.max_peers:
                raise ValueError("Kapasitas peer penuh")

            self._peers[peer_id] = transport

    def unregister(self, peer_id, transport=None):
        """Hapus peer; transport opsional mencegah penghapusan sesi baru."""
        with self._lock:
            current = self._peers.get(peer_id)

            if current is None:
                return False

            if transport is not None and current is not transport:
                return False

            del self._peers[peer_id]
            return True

    def peer_ids(self):
        with self._lock:
            return tuple(self._peers.keys())

    def mark_seen(self, kind, item_hash):
        """True jika inventory baru; cache lama dibuang saat kapasitas penuh."""
        self._validate_item(kind, item_hash)
        key = (kind, item_hash)

        with self._lock:
            if key in self._seen:
                self._seen.move_to_end(key)
                return False

            self._seen[key] = None

            while len(self._seen) > self.max_seen:
                self._seen.popitem(last=False)

            return True

    def forget_seen(self, kind, item_hash):
        """Hapus penanda seen agar item yang gagal dapat dicoba ulang."""
        self._validate_item(kind, item_hash)
        key = (kind, item_hash)

        with self._lock:
            if key not in self._seen:
                return False

            del self._seen[key]
            return True

    def unknown_items(self, items, has_item):
        """Kembalikan item baru yang belum dimiliki node lokal."""
        if not isinstance(items, list):
            raise TypeError("items harus berupa list")
        if len(items) > 500:
            raise ValueError("Inventory melebihi batas protokol")
        if not callable(has_item):
            raise TypeError("has_item harus callable")

        result = []
        for item in items:
            if not isinstance(item, dict) or set(item) != {"kind", "hash"}:
                raise ValueError("Item inventory tidak valid")

            kind = item["kind"]
            item_hash = item["hash"]
            self._validate_item(kind, item_hash)

            if not self.mark_seen(kind, item_hash):
                continue

            if not has_item(kind, item_hash):
                result.append({"kind": kind, "hash": item_hash})

        return result

    def broadcast_inventory(self, items, *, exclude_peer=None):
        """Relay inventory ke peer lain; hapus koneksi yang gagal."""
        if not isinstance(items, list):
            raise TypeError("items harus berupa list")
        if len(items) > 500:
            raise ValueError("Inventory melebihi batas protokol")

        for item in items:
            if not isinstance(item, dict) or set(item) != {"kind", "hash"}:
                raise ValueError("Item inventory tidak valid")
            self._validate_item(item["kind"], item["hash"])

        with self._lock:
            peers = tuple(self._peers.items())

        message = {
            "version": 1,
            "type": "inventory",
            "items": [dict(item) for item in items],
        }

        sent = []
        failed = []

        for peer_id, transport in peers:
            if peer_id == exclude_peer:
                continue

            try:
                transport.send(message)
                sent.append(peer_id)
            except (OSError, ConnectionError, ValueError):
                failed.append((peer_id, transport))

        for peer_id, transport in failed:
            self.unregister(peer_id, transport)

        return tuple(sent)
