"""Проверка подписей secp256k1 (как в Bitcoin) и RIPEMD-160 без сторонних библиотек."""
import hashlib
from functools import lru_cache

P = 2**256 - 2**32 - 977
N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
G = (0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
     0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8)


def _double(p):
    x, y, z = p
    if not y or not z:
        return (0, 1, 0)
    a = y * y % P
    s = 4 * x * a % P
    m = 3 * x * x % P
    x3 = (m * m - 2 * s) % P
    return (x3, (m * (s - x3) - 8 * a * a) % P, 2 * y * z % P)


def _add(p, q):
    if not p[2]:
        return q
    if not q[2]:
        return p
    x1, y1, z1 = p
    x2, y2, z2 = q
    z1s, z2s = z1 * z1 % P, z2 * z2 % P
    u1, u2 = x1 * z2s % P, x2 * z1s % P
    s1, s2 = y1 * z2s * z2 % P, y2 * z1s * z1 % P
    if u1 == u2:
        return _double(p) if s1 == s2 else (0, 1, 0)
    h, r = (u2 - u1) % P, (s2 - s1) % P
    h2 = h * h % P
    h3, v = h * h2 % P, u1 * h2 % P
    x3 = (r * r - h3 - 2 * v) % P
    return (x3, (r * (v - x3) - s1 * h3) % P, h * z1 * z2 % P)


def _decompress(pubkey):
    if len(pubkey) != 33 or pubkey[0] not in (2, 3):
        raise ValueError("Некорректный публичный ключ")
    x = int.from_bytes(pubkey[1:], "big")
    y = pow((x * x * x + 7) % P, (P + 1) // 4, P)
    if x >= P or y * y % P != (x * x * x + 7) % P:
        raise ValueError("Ключ не лежит на кривой")
    if y & 1 != pubkey[0] & 1:
        y = P - y
    return (x, y, 1)


@lru_cache(maxsize=20000)
def verify(pubkey: bytes, digest: bytes, signature: bytes) -> bool:
    """signature = r||s (64 байта); принимается только low-S, как в Bitcoin."""
    if len(signature) != 64:
        return False
    r, s = int.from_bytes(signature[:32], "big"), int.from_bytes(signature[32:], "big")
    if not (0 < r < N and 0 < s <= N // 2):
        return False
    q = _decompress(pubkey)
    w = pow(s, -1, N)
    u1, u2 = int.from_bytes(digest, "big") * w % N, r * w % N
    g = (G[0], G[1], 1)
    both, acc = _add(g, q), (0, 1, 0)
    for bit in range(255, -1, -1):
        acc = _double(acc)
        a, b = u1 >> bit & 1, u2 >> bit & 1
        if a or b:
            acc = _add(acc, both if a and b else g if a else q)
    if not acc[2]:
        return False
    zi = pow(acc[2], -1, P)
    return acc[0] * zi * zi % P % N == r


_RL = [0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,7,4,13,1,10,6,15,3,12,0,9,5,2,14,11,8,3,10,14,4,9,15,8,1,2,7,0,6,13,11,5,12,
       1,9,11,10,0,8,12,4,13,3,7,15,14,5,6,2,4,0,5,9,7,12,2,10,14,1,3,8,11,6,15,13]
_RR = [5,14,7,0,9,2,11,4,13,6,15,8,1,10,3,12,6,11,3,7,0,13,5,10,14,15,8,12,4,9,1,2,15,5,1,3,7,14,6,9,11,8,12,2,10,0,4,13,
       8,6,4,1,3,11,15,0,5,12,2,13,9,7,10,14,12,15,10,4,1,5,8,7,6,2,13,14,0,3,9,11]
_SL = [11,14,15,12,5,8,7,9,11,13,14,15,6,7,9,8,7,6,8,13,11,9,7,15,7,12,15,9,11,7,13,12,11,13,6,7,14,9,13,15,14,8,13,6,5,12,7,5,
       11,12,14,15,14,15,9,8,9,14,5,6,8,6,5,12,9,15,5,11,6,8,13,12,5,12,13,14,11,8,5,6]
_SR = [8,9,9,11,13,15,15,5,7,7,8,11,14,14,12,6,9,13,15,7,12,8,9,11,7,7,12,7,6,15,13,11,9,7,15,11,8,6,6,14,12,13,5,14,13,13,7,5,
       15,5,8,11,14,14,6,14,6,9,12,9,12,5,15,8,8,5,12,9,12,5,14,6,8,13,6,5,15,13,11,11]


def ripemd160(data: bytes) -> bytes:
    # Своя реализация: hashlib на части сборок Python не содержит ripemd160.
    mask = 0xffffffff
    rol = lambda x, n: ((x << n) | (x >> (32 - n))) & mask
    f = [lambda x, y, z: x ^ y ^ z, lambda x, y, z: (x & y) | (~x & z), lambda x, y, z: (x | ~y) ^ z,
         lambda x, y, z: (x & z) | (y & ~z), lambda x, y, z: x ^ (y | ~z)]
    kl = [0, 0x5a827999, 0x6ed9eba1, 0x8f1bbcdc, 0xa953fd4e]
    kr = [0x50a28be6, 0x5c4dd124, 0x6d703ef3, 0x7a6d76e9, 0]
    h = [0x67452301, 0xefcdab89, 0x98badcfe, 0x10325476, 0xc3d2e1f0]
    msg = data + b"\x80" + b"\0" * ((55 - len(data)) % 64) + (8 * len(data)).to_bytes(8, "little")
    for off in range(0, len(msg), 64):
        x = [int.from_bytes(msg[off + 4 * i:off + 4 * i + 4], "little") for i in range(16)]
        a, b, c, d, e = h
        aa, bb, cc, dd, ee = h
        for j in range(80):
            t = (rol((a + f[j // 16](b, c, d) + x[_RL[j]] + kl[j // 16]) & mask, _SL[j]) + e) & mask
            a, e, d, c, b = e, d, rol(c, 10), b, t
            t = (rol((aa + f[4 - j // 16](bb, cc, dd) + x[_RR[j]] + kr[j // 16]) & mask, _SR[j]) + ee) & mask
            aa, ee, dd, cc, bb = ee, dd, rol(cc, 10), bb, t
        h = [(h[1] + c + dd) & mask, (h[2] + d + ee) & mask, (h[3] + e + aa) & mask,
             (h[4] + a + bb) & mask, (h[0] + b + cc) & mask]
    return b"".join(v.to_bytes(4, "little") for v in h)


def hash160(data: bytes) -> bytes:
    return ripemd160(hashlib.sha256(data).digest())
