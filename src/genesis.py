import os

from block import Block
from config import DATABASE_PATH, PEERS_PATH, POW_LIMIT_BITS, SHARES_PATH, TEST_MODE
from storage import Storage

TIMESTAMP = 1798370048      # 27.12.2026
TEXT = "Dravcoin 2026-12-27 dravcoin.com"
NONCE = 128873094           # найден перебором: сложность 1
TEST_NONCE = 868873


def create_genesis():
    if TEST_MODE:
        return Block(1, 0, "0" * 64, TIMESTAMP, POW_LIMIT_BITS, TEST_NONCE, TEXT + " (local)")
    return Block(1, 0, "0" * 64, TIMESTAMP, POW_LIMIT_BITS, NONCE, TEXT)


def open_chain():
    """Открывает базу цепи. Старая проверочная цепь заменяется новой, настоящая никогда не стирается."""
    os.makedirs(os.path.dirname(DATABASE_PATH), exist_ok=True)
    storage = Storage(DATABASE_PATH)
    if storage.tip() is not None and storage.get_block(0).hash != create_genesis().hash:
        storage.close()
        if not TEST_MODE:
            raise ValueError(f"В папке лежит другая цепь: {DATABASE_PATH}")
        for path in (DATABASE_PATH, SHARES_PATH, PEERS_PATH):
            for name in (path, path + "-wal", path + "-shm"):
                if os.path.exists(name):
                    os.remove(name)
        storage = Storage(DATABASE_PATH)
    if storage.tip() is None:
        storage.add_block(create_genesis())
    return storage
