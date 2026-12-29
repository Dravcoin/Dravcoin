"""Майнинг на этом компьютере: перебор в нескольких процессах."""
import hashlib
import multiprocessing
import os
import signal
import socket
import threading
import time

from block import Block
from config import P2P_PORT
from crypto import compact_to_target
from mining import MiningJobs

CHUNK = 100_000          # хешей в одной порции на процесс
REFRESH = 20             # как часто обновлять задачу (время блока и новые переводы)


def search(task):
    """Перебирает nonce в своей порции; работает в отдельном процессе."""
    head, tail, target, start = task
    base = hashlib.sha256(head)
    limit = target.to_bytes(32, "big")
    for nonce in range(start, start + CHUNK):
        first = base.copy()
        first.update(b"%d" % nonce + tail)
        if hashlib.sha256(first.digest()).digest()[::-1] <= limit:
            return nonce
    return None


def split_block(block):
    """Делит хешируемые байты блока на часть до nonce и после него."""
    raw = Block(block.version, block.height, block.prev_hash, block.timestamp,
                block.bits, 0, block.payload).serialize()
    head, tail = raw.split(b'"nonce":0', 1)
    return head + b'"nonce":', tail


def default_workers():
    return max(1, (os.cpu_count() or 2) - 1)      # одно ядро остаётся для работы за компьютером


def single_instance():
    """Не даёт открыть две программы на одной базе. Возвращает занятый сокет или None."""
    lock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        lock.bind(("127.0.0.1", P2P_PORT + 100))
        lock.listen(1)
        return lock
    except OSError:
        lock.close()
        return None


class Miner(threading.Thread):
    def __init__(self, storage, address, on_block=lambda block: None, on_error=print, workers=None,
                 ready=lambda: True, shares=None, on_share=lambda share: None):
        super().__init__(daemon=True)
        self.storage, self.address = storage, address
        self.on_block, self.on_error = on_block, on_error
        self.workers = workers or default_workers()
        self.ready = ready                  # False, пока докачиваются блоки из сети
        self.shares, self.on_share = shares, on_share    # shares: общий котёл; None — майнить в одиночку
        self.stopped = threading.Event()
        self.dirty = threading.Event()      # появился новый перевод: взять свежую задачу
        self.speed, self.target = 0.0, 0
        self.paused = False

    def stop(self):
        self.stopped.set()

    def run(self):
        jobs = MiningJobs(self.storage)
        # процессы-майнеры не должны печатать ошибки при Ctrl+C
        pool = multiprocessing.Pool(self.workers, initializer=signal.signal, initargs=(signal.SIGINT, signal.SIG_IGN))
        hashes, since = 0, time.time()
        try:
            while not self.stopped.is_set():
                self.paused = not self.ready()
                if self.paused:
                    self.stopped.wait(1)
                    hashes, since = 0, time.time()
                    continue
                self.dirty.clear()
                if self.shares:
                    job = self.shares.job(self.address)
                    block, target = job["block"], job["target"]
                    self.target = compact_to_target(block.bits)
                else:
                    job = None
                    block = Block.from_dict(jobs.create(self.address)["block"])
                    self.target = target = compact_to_target(block.bits)
                head, tail = split_block(block)
                created, nonce, start = time.time(), None, 0
                while (nonce is None and not self.stopped.is_set() and not self.dirty.is_set()
                       and time.time() - created < REFRESH and start + CHUNK * self.workers <= 0x100000000):
                    if self.storage.tip().hash != block.prev_hash or (job and self.shares.best != job["prev"]):
                        break                   # пришёл чужой блок или доля: берём новую задачу
                    found = pool.map(search, [(head, tail, target, start + i * CHUNK) for i in range(self.workers)], 1)
                    start += CHUNK * self.workers
                    hashes += CHUNK * self.workers
                    nonce = next((n for n in found if n is not None), None)
                    now = time.time()
                    if now - since >= (60 if self.speed else 5):
                        self.speed, hashes, since = hashes / (now - since), 0, now
                if nonce is None:
                    continue
                block.nonce = nonce
                if job:
                    share = {"block": block.to_dict(), "prev": job["prev"], "miner": job["miner"],
                             "bits": job["bits"], "n": job["n"], "u": job["u"]}
                    result = self.shares.add(share)
                    if result == "ok":
                        self.on_share(share)
                        found_block = self.storage.get_block(block.height)
                        if found_block and found_block.hash == block.hash:
                            self.on_block(block)
                    elif result == "invalid":
                        self.on_error("Доля отклонена")
                    continue
                ok, reason = self.storage.accept(block)
                if ok:
                    self.on_block(block)
                else:
                    self.on_error(f"Блок отклонён: {reason}")
        except Exception as exc:
            self.on_error(f"Майнинг остановился: {exc}")
        finally:
            pool.terminate()
            pool.join()
