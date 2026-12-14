import pytest

from src.peer_manager_v2 import PeerManagerV2


class FakeTransport:
    def __init__(self, fail=False):
        self.messages = []
        self.fail = fail

    def send(self, message):
        if self.fail:
            raise ConnectionError("simulasi koneksi putus")
        self.messages.append(message)


def test_register_unregister_peer():
    manager = PeerManagerV2(local_peer_id="local")
    peer = FakeTransport()

    manager.register("peer-a", peer)
    assert manager.peer_ids() == ("peer-a",)
    assert manager.unregister("peer-a", FakeTransport()) is False
    assert manager.unregister("peer-a", peer) is True


def test_reject_self_duplicate_and_full_registry():
    manager = PeerManagerV2(local_peer_id="local", max_peers=1)
    peer = FakeTransport()

    with pytest.raises(ValueError):
        manager.register("local", peer)

    manager.register("peer-a", peer)

    with pytest.raises(ValueError):
        manager.register("peer-a", FakeTransport())

    with pytest.raises(ValueError):
        manager.register("peer-b", FakeTransport())


def test_inventory_cache_is_bounded():
    manager = PeerManagerV2(local_peer_id="local", max_seen=2)
    h1, h2, h3 = "1" * 64, "2" * 64, "3" * 64

    assert manager.mark_seen("block", h1) is True
    assert manager.mark_seen("block", h1) is False
    manager.mark_seen("block", h2)
    manager.mark_seen("block", h3)
    assert manager.mark_seen("block", h1) is True


def test_unknown_items_filters_known_and_duplicates():
    manager = PeerManagerV2(local_peer_id="local")
    h1, h2 = "a" * 64, "b" * 64

    items = [
        {"kind": "block", "hash": h1},
        {"kind": "block", "hash": h2},
        {"kind": "block", "hash": h2},
    ]

    result = manager.unknown_items(
        items,
        has_item=lambda kind, item_hash: item_hash == h1,
    )

    assert result == [{"kind": "block", "hash": h2}]


def test_broadcast_excludes_sender_and_removes_failed_peer():
    manager = PeerManagerV2(local_peer_id="local")
    sender, good, bad = FakeTransport(), FakeTransport(), FakeTransport(True)

    manager.register("sender", sender)
    manager.register("good", good)
    manager.register("bad", bad)

    items = [{"kind": "block", "hash": "c" * 64}]
    sent = manager.broadcast_inventory(items, exclude_peer="sender")

    assert sent == ("good",)
    assert len(good.messages) == 1
    assert good.messages[0]["type"] == "inventory"
    assert "bad" not in manager.peer_ids()
    assert sender.messages == []


def test_invalid_inventory_is_rejected():
    manager = PeerManagerV2(local_peer_id="local")

    with pytest.raises(ValueError):
        manager.mark_seen("invalid", "a" * 64)

    with pytest.raises(ValueError):
        manager.mark_seen("block", "not-a-hash")

    with pytest.raises(ValueError):
        manager.unknown_items(
            [{"kind": "block", "hash": "invalid"}],
            has_item=lambda kind, item_hash: False,
        )


def test_forget_seen_allows_retry_without_breaking_deduplication():
    manager = PeerManagerV2(local_peer_id="local")
    item_hash = "d" * 64

    assert manager.mark_seen("block", item_hash) is True
    assert manager.mark_seen("block", item_hash) is False

    assert manager.forget_seen("block", item_hash) is True
    assert manager.mark_seen("block", item_hash) is True

    assert manager.forget_seen("block", item_hash) is True
    assert manager.forget_seen("block", item_hash) is False
