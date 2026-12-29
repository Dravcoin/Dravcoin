"""Что кошелёк знает из своей цепи: баланс, история, создание переводов."""
import time

from address import decode_address
from config import COIN, COINBASE_MATURITY, DUST_LIMIT, MAX_TX_IO, MIN_FEE_RATE
from crypto import sha256d
from keys import sign
from transfer import vsize


def format_amount(value):
    sign_text = "-" if value < 0 else ""
    text = f"{abs(value) // COIN}.{abs(value) % COIN:08d}".rstrip("0").rstrip(".")
    return sign_text + text


def parse_amount(text):
    text = text.strip().replace(",", ".")
    whole, _, frac = text.partition(".")
    if not (whole.isascii() and whole.isdigit() and len(whole) <= 8 and len(frac) <= 8
            and (not frac or frac.isascii() and frac.isdigit())):
        raise ValueError("Введите сумму, например 12.5 (не более 8 знаков после точки)")
    value = int(whole) * COIN + int(frac.ljust(8, "0") or 0)
    if value < DUST_LIMIT:
        raise ValueError("Минимальная сумма 0.00000546 DRVC")
    return value


class View:
    def __init__(self, storage, address):
        self.storage, self.address = storage, address
        self.history, self.scanned = [], []      # scanned: хеши уже просмотренных блоков

    def _scan(self, limit=None):
        height = self.storage.tip().height
        while self.scanned and (len(self.scanned) - 1 > height
                                or self.storage.get_block(len(self.scanned) - 1).hash != self.scanned[-1]):
            gone = len(self.scanned) - 1          # ветка сменилась: забываем отброшенные блоки
            self.scanned.pop()
            self.history = [h for h in self.history if h["height"] != gone]
        stop = height + 1 if limit is None else min(height + 1, len(self.scanned) + limit)
        for h in range(len(self.scanned), stop):
            changes = self.storage.block_changes(h)
            for tx in changes["txs"]:
                got = sum(v for a, v in tx["to"] if a == self.address)
                gave = sum(v for a, v in tx["from"] if a == self.address)
                if not got and not gave:
                    continue
                others = [a for a, _ in (tx["to"] if gave else tx["from"]) if a != self.address]
                self.history.append({"height": h, "time": changes["time"], "txid": tx["txid"], "delta": got - gave,
                                     "coinbase": tx["coinbase"], "peer": others[0] if others else ""})
            self.scanned.append(changes["hash"])

    def coins(self):
        """(доступные монеты, сумма всего, созревает, отправляется)."""
        with self.storage.lock:
            tip = self.storage.tip()
            rows = self.storage._all(
                "SELECT u.txid,u.output_index,u.amount,u.height,EXISTS(SELECT 1 FROM blocks b WHERE b.block_hash=u.txid) "
                "FROM utxos u WHERE u.address=? ORDER BY u.amount DESC", (self.address,))
            busy = {(i["txid"], i["index"]) for tx in self._pending_raw() for i in tx["inputs"]}
        free, total, immature, sending = [], 0, 0, 0
        for txid, index, amount, height, coinbase in rows:
            total += amount
            if (txid, index) in busy:
                sending += amount
            elif coinbase and tip.height + 1 - height < COINBASE_MATURITY:
                immature += amount
            else:
                free.append({"txid": txid, "index": index, "amount": amount})
        return free, total, immature, sending

    def _pending_raw(self):
        import json
        return [json.loads(row[1]) for row in self.storage.mempool_txs()]

    def pending(self):
        """Переводы этого кошелька, которые ждут блока."""
        import json
        result = []
        with self.storage.lock:
            for txid, raw, *_ in self.storage.mempool_txs():
                tx = json.loads(raw)
                mine = any(self.storage._one("SELECT 1 FROM utxos WHERE txid=? AND output_index=? AND address=?",
                                             (i["txid"], i["index"], self.address)) for i in tx["inputs"])
                others = [o for o in tx["outputs"] if o["address"] != self.address]
                if mine:
                    sent = sum(o["amount"] for o in others)
                    if not others:          # перевод самому себе: уходит только комиссия
                        spent = sum(self.storage._one("SELECT amount FROM utxos WHERE txid=? AND output_index=?",
                                                      (i["txid"], i["index"]))[0] for i in tx["inputs"])
                        sent = spent - sum(o["amount"] for o in tx["outputs"])
                    result.append({"peer": others[0]["address"] if others else self.address,
                                   "delta": -sent, "txid": txid})
                else:
                    got = sum(o["amount"] for o in tx["outputs"] if o["address"] == self.address)
                    if got:
                        result.append({"peer": "", "delta": got, "txid": txid})
        return result

    def progress(self):
        """Какая часть цепи уже просмотрена в поисках своих переводов (0..1)."""
        return min(1.0, len(self.scanned) / (self.storage.tip().height + 1))

    def operations(self, limit=None):
        """История, новые сверху. limit — сколько блоков дочитать за один раз, чтобы окно не замирало."""
        with self.storage.lock:
            self._scan(limit)
        return list(reversed(self.history))

    def plan(self, amount, rate):
        """Какие монеты потратить, сколько комиссия и сдача (как в веб-кошельке)."""
        if not MIN_FEE_RATE <= rate <= 1000:
            raise ValueError("Комиссия: от 1 до 1000 сатоши за байт")
        chosen, total = [], 0
        for coin in self.coins()[0][:MAX_TX_IO]:
            chosen.append(coin)
            total += coin["amount"]
            fee = vsize(len(chosen), 2) * rate
            if total - amount - fee >= DUST_LIMIT:
                return {"coins": chosen, "fee": fee, "change": total - amount - fee}
            if total - amount >= vsize(len(chosen), 1) * rate:
                return {"coins": chosen, "fee": total - amount, "change": 0}
        raise ValueError("Недостаточно доступных монет (с учётом комиссии)")

    def build(self, secret, public, to, amount, plan):
        decode_address(to)
        outputs = [{"address": to, "amount": amount}]
        if plan["change"]:
            outputs.append({"address": self.address, "amount": plan["change"]})
        lines = ["DRAVCOIN-tx-v1"] + [f"in:{c['txid']}:{c['index']}:{c['amount']}" for c in plan["coins"]] \
            + [f"out:{o['address']}:{o['amount']}" for o in outputs]
        signature = sign(secret, sha256d("\n".join(lines).encode("utf-8"))).hex()
        return {"type": "transfer", "outputs": outputs,
                "inputs": [{"txid": c["txid"], "index": c["index"], "pubkey": public.hex(), "signature": signature}
                           for c in plan["coins"]]}

    def send(self, secret, public, to, amount, plan):
        return self.storage.add_tx(self.build(secret, public, to, amount, plan))["txid"]
