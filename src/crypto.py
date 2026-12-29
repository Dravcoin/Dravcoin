import hashlib

def sha256d(data: bytes) -> bytes:
    return hashlib.sha256(hashlib.sha256(data).digest()).digest()

def hash_hex(data: bytes) -> str:
    return sha256d(data)[::-1].hex()

def compact_to_target(bits: int) -> int:
    exponent = bits >> 24
    mantissa = bits & 0x007fffff
    if bits & 0x00800000 or mantissa == 0:
        raise ValueError("Некорректный compact target")
    target = mantissa >> (8 * (3 - exponent)) if exponent <= 3 else mantissa << (8 * (exponent - 3))
    if target <= 0 or target >= 1 << 256:
        raise ValueError("Цель PoW вне диапазона")
    return target

def check_pow(block_hash: str, bits: int) -> bool:
    return int(block_hash, 16) <= compact_to_target(bits)

def block_work(bits: int) -> int:
    """Ожидаемое число хешей на блок; сумма по цепи определяет лучшую ветку."""
    return (1 << 256) // (compact_to_target(bits) + 1)
