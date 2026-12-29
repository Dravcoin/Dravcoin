"""Ключи кошелька: 12 слов (BIP39), вывод ключа (BIP32), подпись, файл кошелька.

Всё на стандартной библиотеке. Путь ключа m/44'/7333'/0'/0/0.
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import unicodedata

from address import ALPHABET
from secp import G, N, P, _add, _double, hash160

WORDS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "english.txt")
with open(WORDS_PATH, encoding="utf-8") as _fh:
    WORDS = _fh.read().split()
PATH = (44 + 0x80000000, 7333 + 0x80000000, 0x80000000, 0, 0)


def new_phrase():
    entropy = secrets.token_bytes(16)
    bits = int.from_bytes(entropy, "big") << 4 | hashlib.sha256(entropy).digest()[0] >> 4
    return " ".join(WORDS[bits >> (11 * i) & 2047] for i in range(11, -1, -1))


def normalize(phrase):
    """Приводит введённые слова к обычному виду и проверяет их. Ошибка — ValueError с пояснением."""
    words = unicodedata.normalize("NFKD", phrase).lower().split()
    if len(words) not in (12, 15, 18, 21, 24):
        raise ValueError(f"Нужно 12 слов, а введено {len(words)}")
    unknown = [w for w in words if w not in WORDS]
    if unknown:
        raise ValueError("Таких слов нет в списке: " + ", ".join(unknown[:5]))
    bits = 0
    for word in words:
        bits = bits << 11 | WORDS.index(word)
    check = len(words) // 3
    entropy = (bits >> check).to_bytes(len(words) * 4 // 3, "big")
    if hashlib.sha256(entropy).digest()[0] >> (8 - check) != bits & ((1 << check) - 1):
        raise ValueError("Слова не сходятся: проверьте порядок и написание")
    return " ".join(words)


def _public(secret):
    acc, base = (0, 1, 0), (G[0], G[1], 1)
    for bit in range(255, -1, -1):
        acc = _double(acc)
        if secret >> bit & 1:
            acc = _add(acc, base)
    zi = pow(acc[2], -1, P)
    x, y = acc[0] * zi * zi % P, acc[1] * zi * zi * zi % P
    return bytes([2 + (y & 1)]) + x.to_bytes(32, "big")


def private_key(phrase):
    seed = hashlib.pbkdf2_hmac("sha512", unicodedata.normalize("NFKD", phrase).encode(), b"mnemonic", 2048)
    node = hmac.new(b"Bitcoin seed", seed, hashlib.sha512).digest()
    key, chain = int.from_bytes(node[:32], "big"), node[32:]
    for index in PATH:
        data = (b"\0" + key.to_bytes(32, "big")) if index & 0x80000000 else _public(key)
        node = hmac.new(chain, data + index.to_bytes(4, "big"), hashlib.sha512).digest()
        key, chain = (int.from_bytes(node[:32], "big") + key) % N, node[32:]
    return key


def address_of(pubkey):
    payload = b"\x1e" + hash160(pubkey)
    raw = payload + hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
    number, text = int.from_bytes(raw, "big"), ""
    while number:
        number, rest = divmod(number, 58)
        text = ALPHABET[rest] + text
    return "DRV1" + text


def account(phrase):
    """(секретный ключ, публичный ключ, адрес)."""
    secret = private_key(phrase)
    public = _public(secret)
    return secret, public, address_of(public)


def sign(secret, digest):
    """ECDSA с предсказуемым k (RFC 6979) и low-S, 64 байта r||s."""
    x = secret.to_bytes(32, "big")
    h = (int.from_bytes(digest, "big") % N).to_bytes(32, "big")
    v, k = b"\x01" * 32, b"\0" * 32
    for mark in (b"\0", b"\x01"):
        k = hmac.new(k, v + mark + x + h, hashlib.sha256).digest()
        v = hmac.new(k, v, hashlib.sha256).digest()
    while True:
        v = hmac.new(k, v, hashlib.sha256).digest()
        nonce = int.from_bytes(v, "big")
        if 0 < nonce < N:
            r = int.from_bytes(_public(nonce)[1:], "big") % N
            s = pow(nonce, -1, N) * (int.from_bytes(digest, "big") + r * secret) % N
            if r and s:
                return r.to_bytes(32, "big") + min(s, N - s).to_bytes(32, "big")
        k = hmac.new(k, v + b"\0", hashlib.sha256).digest()
        v = hmac.new(k, v, hashlib.sha256).digest()


# --- файл кошелька: слова зашифрованы паролем ---
def _derive(password, salt):
    key = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2 ** 14, r=8, p=1, dklen=64)
    return key[:32], key[32:]


def _stream(key, data):
    out = bytearray()
    for i in range(0, len(data), 32):
        pad = hashlib.sha256(key + i.to_bytes(8, "big")).digest()
        out += bytes(a ^ b for a, b in zip(data[i:i + 32], pad))
    return bytes(out)


def save_wallet(folder, phrase, password):
    address = account(phrase)[2]
    salt = secrets.token_bytes(16)
    enc, mac = _derive(password, salt)
    cipher = _stream(enc, phrase.encode("utf-8"))
    data = {"address": address, "salt": base64.b64encode(salt).decode(), "cipher": base64.b64encode(cipher).decode(),
            "check": hmac.new(mac, salt + cipher, hashlib.sha256).hexdigest()}
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, address + ".json")
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(path + ".tmp", path)
    return address


def open_wallet(folder, address, password):
    """Возвращает 12 слов или бросает ValueError при неверном пароле."""
    with open(os.path.join(folder, address + ".json"), encoding="utf-8") as fh:
        data = json.load(fh)
    salt, cipher = base64.b64decode(data["salt"]), base64.b64decode(data["cipher"])
    enc, mac = _derive(password, salt)
    if not hmac.compare_digest(hmac.new(mac, salt + cipher, hashlib.sha256).hexdigest(), data["check"]):
        raise ValueError("Неверный пароль")
    return _stream(enc, cipher).decode("utf-8")


def list_wallets(folder):
    try:
        return sorted(name[:-5] for name in os.listdir(folder) if name.endswith(".json"))
    except OSError:
        return []
