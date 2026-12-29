import hashlib
ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
def b58decode(text):
    if not isinstance(text, str) or not text: raise ValueError("Пустой адрес")
    n = 0
    for ch in text:
        if ch not in ALPHABET: raise ValueError("Недопустимый символ Base58")
        n = n * 58 + ALPHABET.index(ch)
    raw = n.to_bytes((n.bit_length()+7)//8, 'big') if n else b''
    zeros = len(text) - len(text.lstrip('1'))
    return b'\0'*zeros + raw

def decode_address(address):
    if not isinstance(address, str) or not address.startswith('DRV1'):
        raise ValueError('Адрес должен начинаться с DRV1')
    raw = b58decode(address[4:])
    if len(raw) != 25: raise ValueError('Неверная длина адреса DRAVCOIN')
    payload, checksum = raw[:-4], raw[-4:]
    expected = hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
    if payload[0] != 0x1e or checksum != expected:
        raise ValueError('Неверная версия или контрольная сумма адреса')
    return payload[1:]
