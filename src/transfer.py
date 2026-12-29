"""Обычные переводы: тратят выходы (UTXO) с подписью владельца. Комиссия = входы - выходы."""
import hashlib

from address import decode_address
from config import COINBASE_MATURITY, MAX_MONEY, MAX_TX_IO
from crypto import sha256d
from secp import hash160, verify


def vsize(n_inputs, n_outputs):
    """Размер перевода в виртуальных байтах, как у P2PKH в Bitcoin."""
    return 10 + 148 * n_inputs + 34 * n_outputs


def _hex(value, length):
    if type(value) is not str or len(value) != length or any(c not in "0123456789abcdef" for c in value):
        raise ValueError("Некорректное hex-поле перевода")
    return bytes.fromhex(value)


def check_transfer(tx, get_utxo, height, spent):
    """Проверяет перевод для блока высоты height. spent: уже занятые (txid, index), дополняется.

    Возвращает dict(txid, fee, size, inputs, outputs, message).
    """
    if not isinstance(tx, dict) or set(tx) != {"type", "inputs", "outputs"} or tx["type"] != "transfer":
        raise ValueError("Неверная структура перевода")
    for key in ("inputs", "outputs"):
        if not isinstance(tx[key], list) or not 1 <= len(tx[key]) <= MAX_TX_IO:
            raise ValueError(f"Входов и выходов должно быть от 1 до {MAX_TX_IO}")
    lines, inputs, outputs, mine = ["DRAVCOIN-tx-v1"], [], [], set()
    for item in tx["inputs"]:
        if not isinstance(item, dict) or set(item) != {"txid", "index", "pubkey", "signature"}:
            raise ValueError("Неверный вход перевода")
        _hex(item["txid"], 64)
        if type(item["index"]) is not int or not 0 <= item["index"] < MAX_TX_IO:
            raise ValueError("Неверный номер выхода")
        key = (item["txid"], item["index"])
        if key in mine or key in spent:
            raise ValueError("Двойная трата")
        utxo = get_utxo(*key)
        if utxo is None:
            raise ValueError("Вход не существует или уже потрачен")
        if utxo["coinbase"] and height - utxo["height"] < COINBASE_MATURITY:
            raise ValueError(f"Награда ещё не созрела (нужно {COINBASE_MATURITY} блоков)")
        pubkey = _hex(item["pubkey"], 66)
        if hash160(pubkey).hex() != utxo["pubkey_hash"]:
            raise ValueError("Ключ не принадлежит владельцу монет")
        mine.add(key)
        inputs.append((pubkey, _hex(item["signature"], 128), utxo))
        # Сумма входа тоже подписывается: сайт не сможет обмануть кошелёк насчёт комиссии.
        lines.append(f"in:{key[0]}:{key[1]}:{utxo['amount']}")
    for out in tx["outputs"]:
        if not isinstance(out, dict) or set(out) != {"address", "amount"}:
            raise ValueError("Неверный выход перевода")
        if type(out["amount"]) is not int or not 0 < out["amount"] <= MAX_MONEY:
            raise ValueError("Неверная сумма")
        pubkey_hash = decode_address(out["address"]).hex()
        outputs.append({"address": out["address"], "pubkey_hash": pubkey_hash, "amount": out["amount"]})
        lines.append(f"out:{out['address']}:{out['amount']}")
    fee = sum(u["amount"] for _, _, u in inputs) - sum(o["amount"] for o in outputs)
    if fee < 0:
        raise ValueError("Недостаточно средств")
    message = "\n".join(lines).encode("utf-8")
    digest = sha256d(message)
    for pubkey, signature, _ in inputs:
        if not verify(pubkey, digest, signature):
            raise ValueError("Неверная подпись")
    spent.update(mine)
    return {"txid": digest[::-1].hex(), "fee": fee, "size": vsize(len(inputs), len(outputs)),
            "inputs": [(t["txid"], t["index"], u) for t, (_, _, u) in zip(tx["inputs"], inputs)],
            "outputs": outputs}
