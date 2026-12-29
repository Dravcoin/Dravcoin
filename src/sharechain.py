"""Общий котёл CORE без сервера в середине.

Доля — это заготовка настоящего блока, у которой хеш прошёл более лёгкую проверку.
Доли ссылаются друг на друга. Список выплат зашит в саму заготовку ещё до перебора:
если доля окажется блоком, награда разойдётся по числу долей, и переписать её нельзя.
"""
import hashlib
import json
import os
import sqlite3
import threading
import time

from address import decode_address
from block import Block
from config import (MAX_FUTURE_SECONDS, SHARE_MIN_HASHES, SHARE_SPACING, SHARE_WINDOW, TEST_MODE)
from consensus import expected_bits, min_timestamp, target_to_compact, validate_block
from crypto import compact_to_target
from transactions import make_payload, make_pool_coinbase, parse_payload, subsidy

MAX_RECIPIENTS = 100
ADJUST_OVER = 30          # по скольким долям подбирается их сложность
MAX_ORPHANS = 500
MAX_UNCLES = 8            # столько опоздавших долей может подхватить одна новая
UNCLE_DEPTH = 12          # и только если они не старше этого числа долей
MAX_TARGET = (1 << 256) // SHARE_MIN_HASHES


def commitment(prev, miner, bits, number, uncles=()):
    text = f"DRAVCOIN-share|{prev}|{miner}|{bits}|{number}|{','.join(uncles)}"
    return hashlib.sha256(text.encode()).hexdigest()[:32]


def split(counts, reward):
    """[(адрес, сумма)] — не больше 100 получателей, по числу долей; остаток первому."""
    top = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:MAX_RECIPIENTS]
    total = sum(n for _, n in top)
    amounts = [[address, reward * n // total] for address, n in top]
    amounts[0][1] += reward - sum(a for _, a in amounts)
    return [(address, amount) for address, amount in amounts if amount > 0]


class ShareChain:
    def __init__(self, storage, path):
        self.storage = storage
        self.lock = threading.RLock()
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.execute("CREATE TABLE IF NOT EXISTS shares(seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE, "
                        "meta TEXT NOT NULL, raw TEXT NOT NULL)")
        self.db.commit()
        self.meta, self.orphans, self.best = {}, {}, ""
        self.recent = {}               # последние доли: среди них ищем опоздавшие
        self.version = 0               # растёт с каждой новой долей
        for seq, share_id, meta in self.db.execute("SELECT seq,id,meta FROM shares ORDER BY seq"):
            self._index(share_id, dict(json.loads(meta), seq=seq))

    def close(self):
        with self.lock:
            self.db.close()

    # --- чтение цепочки долей ---
    def _ancestors(self, share_id):
        for _ in range(SHARE_WINDOW):
            item = self.meta.get(share_id)
            if item is None:
                return
            yield share_id, item
            share_id = item["prev"]

    def _main_chain(self):
        """{высота: хеш} последних блоков главной цепи (одним запросом: долей тысячи)."""
        low = max(0, self.storage.tip().height - SHARE_WINDOW)
        return dict(self.storage._all("SELECT height,block_hash FROM blocks WHERE height>=?", (low,)))

    def unpaid(self, parent, below_height, uncles=()):
        """Неоплаченные доли {адрес: сколько} на момент parent для блока высоты below_height.

        uncles — опоздавшие доли, которые подхватывает новая. Считаются только доли, заготовленные
        поверх блока главной цепи: другие блоком стать не могли.
        """
        counts, settled = {}, set()

        def visit(share_id, item):
            height = item["height"]
            if item["block"] and height < below_height and main.get(height) == share_id:
                settled.update(item["paid"])     # этим адресам всё до этого места уже выплачено
            if item["miner"] not in settled and height <= below_height and main.get(height - 1) == item["on"]:
                counts[item["miner"]] = counts.get(item["miner"], 0) + 1

        def late(ids):
            for share_id in ids:
                if share_id in self.meta:
                    visit(share_id, self.meta[share_id])

        with self.lock, self.storage.lock:
            main = self._main_chain()
            late(uncles)
            for share_id, item in self._ancestors(parent):
                visit(share_id, item)
                late(item["u"])
        return counts

    def _used(self, parent):
        """Доли, уже учтённые рядом с концом цепочки: сами предки и подхваченные ими."""
        used = set()
        for count, (share_id, item) in enumerate(self._ancestors(parent)):
            used.add(share_id)
            used.update(item["u"])
            if count > UNCLE_DEPTH:
                break
        return used

    def _late_shares(self, parent, number, height):
        """Опоздавшие доли, которые новая доля может подхватить (предки раньше потомков)."""
        used = self._used(parent)
        found = [(item["n"], item["seq"], share_id) for share_id, item in self.recent.items()
                 if share_id not in used and number - UNCLE_DEPTH <= item["n"] <= number and item["height"] <= height]
        return [share_id for _, _, share_id in sorted(found)[:MAX_UNCLES]]

    def target_after(self, parent, block_target):
        """Сложность следующей доли: чтобы во всей сети выходила одна доля раз в SHARE_SPACING секунд."""
        recent = []
        for _, item in self._ancestors(parent):
            recent.append(item)
            if len(recent) == ADJUST_OVER:
                break
        easiest = max(MAX_TARGET, block_target)
        if len(recent) < 2:
            target = easiest
        else:
            span = max(1, recent[0]["time"] - recent[-1]["time"])
            average = sum(compact_to_target(i["bits"]) for i in recent) // len(recent)
            done = sum(1 + len(i["u"]) for i in recent[:-1])
            target = average * span // (done * SHARE_SPACING)
            last = compact_to_target(recent[0]["bits"])
            target = max(last // 2, min(last * 2, target))         # не резче чем вдвое
        return max(block_target, min(easiest, target))             # доля не бывает труднее блока

    # --- задание для майнера ---
    def job(self, address):
        decode_address(address)
        with self.lock, self.storage.lock:
            tip = self.storage.tip()
            height, parent = tip.height + 1, self.best
            number = self.meta[parent]["n"] + 1 if parent else 0
            bits = expected_bits(self.storage, height)
            share_bits = target_to_compact(self.target_after(parent, compact_to_target(bits)))
            txs, fees = self.storage.block_template()
            uncles = self._late_shares(parent, number, height) if parent else []
            counts = self.unpaid(parent, height, uncles)
            counts[address] = counts.get(address, 0) + 1
            coinbase = make_pool_coinbase(height, split(counts, subsidy(height) + fees),
                                          commitment(parent, address, share_bits, number, uncles))
            payload = make_payload([coinbase] + [json.loads(t) for t in txs])
            timestamp = max(int(time.time()), min_timestamp(self.storage, height))
        block = Block(3, height, tip.hash, timestamp, bits, 0, payload)
        return {"block": block, "prev": parent, "miner": address, "bits": share_bits, "n": number, "u": uncles,
                "target": compact_to_target(share_bits)}

    # --- приём долей ---
    def add(self, share):
        """Проверяет и запоминает долю. Возвращает ok, known, waiting (ждём предков) или invalid."""
        try:
            block = Block.from_dict(share["block"])
            prev, miner, bits, number = share["prev"], share["miner"], share["bits"], share["n"]
            uncles = share["u"]
            if type(uncles) is not list or len(uncles) > MAX_UNCLES or len(set(uncles)) != len(uncles) \
                    or any(type(u) is not str or len(u) != 64 for u in uncles):
                return "invalid"
            if type(prev) is not str or len(prev) not in (0, 64) or type(bits) is not int or type(number) is not int \
                    or number < 0:
                return "invalid"
            decode_address(miner)
            share_target = compact_to_target(bits)
        except (KeyError, TypeError, ValueError):
            return "invalid"
        with self.lock, self.storage.lock:
            share_id = block.hash
            if share_id in self.meta:
                return "known"
            tip = self.storage.tip()
            if block.height > tip.height + 1 or block.timestamp > time.time() + MAX_FUTURE_SECONDS:
                return self._wait(share_id, share)
            if block.timestamp < time.time() - 3 * SHARE_SPACING * SHARE_WINDOW:
                return "known"              # слишком старая, уже ни на что не влияет
            parent_block = self.storage.get_block(block.height - 1)
            on_main = parent_block is not None and parent_block.hash == block.prev_hash
            recent = block.height >= tip.height - 1
            if block.version != 3 or block.height < 1 or int(share_id, 16) > share_target \
                    or share_target > max(MAX_TARGET, compact_to_target(block.bits)):
                return "invalid"
            try:
                coinbase = parse_payload(block.payload)[0]
                outputs = [(o["address"], o["amount"]) for o in coinbase["outputs"]]
                if coinbase["extra"] != commitment(prev, miner, bits, number, uncles):
                    return "invalid"
                reward = sum(a for _, a in outputs)
            except (ValueError, KeyError, TypeError, IndexError):
                return "invalid"
            if block.height == tip.height + 1 and not on_main:
                return self._wait(share_id, share)          # возможно, их блок ещё не докачан
            if prev in self.meta:
                before = self.meta[prev]
                # назад по блокам цепочка долей не ходит: иначе можно копить доли на старых блоках
                if block.height < before["height"] or number != before["n"] + 1:
                    return "invalid"
            elif prev and recent:
                return self._wait(share_id, share)
            if any(u not in self.meta for u in uncles):
                if recent:
                    return self._wait(share_id, share)
            elif uncles:
                used = self._used(prev)
                if any(u in used or not number - UNCLE_DEPTH <= self.meta[u]["n"] <= number
                       or self.meta[u]["height"] > block.height for u in uncles):
                    return "invalid"
            if recent and on_main:
                # свежая доля проверяется полностью
                block_target = compact_to_target(expected_bits(self.storage, block.height))
                counts = self.unpaid(prev, block.height, uncles)
                counts[miner] = counts.get(miner, 0) + 1
                if ((not prev and number != 0) or block.bits != expected_bits(self.storage, block.height)
                        or bits != target_to_compact(self.target_after(prev, block_target))
                        or outputs != split(counts, reward) or reward < subsidy(block.height)):
                    return "invalid"
                if block.height == tip.height + 1:
                    ok, _ = validate_block(block, self.storage, check_work=False)
                    if not ok:
                        return "invalid"
            item = {"prev": prev, "miner": miner, "bits": bits, "n": number, "time": block.timestamp,
                    "height": block.height, "on": block.prev_hash, "u": uncles,
                    "block": int(share_id, 16) <= compact_to_target(block.bits),
                    "paid": [a for a, _ in outputs]}
            with self.db:
                cursor = self.db.execute("INSERT INTO shares(id,meta,raw) VALUES(?,?,?)",
                                         (share_id, json.dumps(item), json.dumps(share, separators=(",", ":"))))
            self._index(share_id, dict(item, seq=cursor.lastrowid))
            if item["block"] and on_main:
                self.storage.accept(block)                      # доля оказалась настоящим блоком
            self._prune()
        self._retry()
        return "ok"

    def _wait(self, share_id, share):
        if len(self.orphans) >= MAX_ORPHANS:
            del self.orphans[next(iter(self.orphans))]
        self.orphans[share_id] = share
        return "waiting"

    def _retry(self):
        """Доли, которые ждали предка или блока, проверяются снова."""
        if getattr(self, "_retrying", False):
            return
        self._retrying = True
        try:
            progress = True
            while progress and self.orphans:
                progress = False
                for share_id, share in list(self.orphans.items()):
                    self.orphans.pop(share_id, None)
                    if self.add(share) == "ok":
                        progress = True
        finally:
            self._retrying = False

    def retry(self):
        if self.orphans:
            self._retry()

    def _rank(self, share_id):
        """Главная цепочка долей: с самым свежим блоком котла, затем самая длинная."""
        paid, found = 0, self.meta[share_id]["last"]
        while found in self.meta:
            item = self.meta[found]
            block = self.storage.get_block(item["height"])
            if block is not None and block.hash == found:
                paid = item["height"]
                break
            before = self.meta.get(item["prev"])
            found = before["last"] if before else ""
        return paid, self.meta[share_id]["w"]

    def _index(self, share_id, item):
        # ближайший предок (или сама доля), ставший блоком
        before = self.meta.get(item["prev"])
        item["last"] = share_id if item["block"] else before["last"] if before else ""
        item["w"] = (before["w"] if before else 0) + 1 + len(item["u"])     # долей в цепочке вместе с подхваченными
        self.meta[share_id] = item
        self.recent[share_id] = item
        if len(self.recent) > 6 * UNCLE_DEPTH:
            for old in [k for k, v in self.recent.items() if v["n"] < item["n"] - UNCLE_DEPTH]:
                del self.recent[old]
        self.version += 1
        if not self.best or self._rank(share_id) > self._rank(self.best):
            self.best = share_id

    def _prune(self):
        if len(self.meta) <= SHARE_WINDOW * 5 // 4:
            return
        limit = sorted(i["seq"] for i in self.meta.values())[-SHARE_WINDOW]
        self.meta = {k: v for k, v in self.meta.items() if v["seq"] >= limit}
        with self.db:
            self.db.execute("DELETE FROM shares WHERE seq<?", (limit,))

    # --- для сети и окна ---
    def since(self, seq, max_bytes):
        """(доли после номера seq, номер последней из них)."""
        items, size = [], 0
        with self.lock:
            for number, raw in self.db.execute("SELECT seq,raw FROM shares WHERE seq>? ORDER BY seq LIMIT 500", (seq,)):
                size += len(raw)
                if items and size > max_bytes:
                    break
                items.append(json.loads(raw))
                seq = number
        return items, seq

    def summary(self, address):
        """Что достанется адресу, если следующий блок котла найдут сейчас."""
        with self.lock, self.storage.lock:
            height = self.storage.tip().height + 1
            counts = self.unpaid(self.best, height)
            active = set()                  # кто присылал доли в последнее время
            for count, (_, item) in enumerate(self._ancestors(self.best)):
                active.add(item["miner"])
                active.update(self.meta[u]["miner"] for u in item["u"] if u in self.meta)
                if count >= 100:
                    break
            reward = subsidy(height)
            part = dict(split(counts, reward)).get(address, 0) if counts else 0
        return {"mine": counts.get(address, 0), "total": sum(counts.values()), "miners": len(active), "amount": part}
