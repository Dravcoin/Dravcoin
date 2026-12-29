"""QR-код для адреса: версия 3, уровень коррекции M (до 42 байт), только стандартная библиотека."""
SIZE, DATA, CHECK = 29, 44, 26

_EXP, _LOG = [0] * 512, [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _EXP[_i + 255] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D


def _mul(a, b):
    return _EXP[_LOG[a] + _LOG[b]] if a and b else 0


def _correction(data):
    """Байты Рида — Соломона."""
    divisor = [1]
    for i in range(CHECK):
        divisor = [a ^ _mul(b, _EXP[i]) for a, b in zip(divisor + [0], [0] + divisor)]
    rest = [0] * CHECK
    for byte in data:
        factor = byte ^ rest.pop(0)
        rest.append(0)
        rest = [r ^ _mul(d, factor) for r, d in zip(rest, divisor[1:])]
    return rest


def matrix(text):
    """Квадрат из True (чёрный) и False."""
    raw = text.encode("utf-8")
    if len(raw) > 42:
        raise ValueError("Слишком длинный текст для QR-кода")
    bits = "0100" + f"{len(raw):08b}" + "".join(f"{b:08b}" for b in raw)
    bits += "0" * min(4, DATA * 8 - len(bits))
    bits += "0" * (-len(bits) % 8)
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    data += [0xEC, 0x11] * DATA
    data = data[:DATA]
    stream = "".join(f"{b:08b}" for b in data + _correction(data))

    grid = [[None] * SIZE for _ in range(SIZE)]

    def put(row, col, value):
        if 0 <= row < SIZE and 0 <= col < SIZE:
            grid[row][col] = value

    for top, left in ((0, 0), (0, SIZE - 7), (SIZE - 7, 0)):        # три больших квадрата по углам
        for r in range(-1, 8):
            for c in range(-1, 8):
                ring = max(abs(r - 3), abs(c - 3))
                put(top + r, left + c, ring in (0, 1, 3))
    for i in range(8, SIZE - 8):
        put(6, i, i % 2 == 0)
        put(i, 6, i % 2 == 0)
    for r in range(-2, 3):                                          # маленький квадрат
        for c in range(-2, 3):
            put(22 + r, 22 + c, max(abs(r), abs(c)) != 1)

    # сведения о формате: уровень M, маска 0
    fmt = 0b00000 << 10
    rest = fmt
    for i in range(14, 9, -1):
        if rest >> i & 1:
            rest ^= 0x537 << (i - 10)
    fmt = (fmt | rest) ^ 0x5412
    bit = [bool(fmt >> i & 1) for i in range(15)]
    for i in range(15):
        row = i if i < 6 else i + 1 if i < 8 else SIZE - 15 + i
        put(row, 8, bit[i])
        col = SIZE - 1 - i if i < 8 else 7 if i == 8 else 14 - i
        put(8, col, bit[i])
    put(SIZE - 8, 8, True)

    index, upward = 0, True
    col = SIZE - 1
    while col > 0:
        if col == 6:
            col -= 1
        for row in (range(SIZE - 1, -1, -1) if upward else range(SIZE)):
            for c in (col, col - 1):
                if grid[row][c] is None:
                    value = index < len(stream) and stream[index] == "1"
                    grid[row][c] = value ^ ((row + c) % 2 == 0)     # маска 0
                    index += 1
        upward = not upward
        col -= 2
    return grid
