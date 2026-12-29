import json
from dataclasses import dataclass, asdict
from crypto import hash_hex, sha256d

@dataclass
class Block:
    version: int
    height: int
    prev_hash: str
    timestamp: int
    bits: int
    nonce: int
    payload: str = ""

    def serialize(self) -> bytes:
        data = asdict(self)
        if self.version >= 2:
            # Блоки с переводами: в хеш идёт отпечаток payload, поэтому их размер не тормозит майнинг.
            data["payload"] = sha256d(self.payload.encode("utf-8")).hex()
        return json.dumps(data, sort_keys=True, separators=(",", ":")).encode("utf-8")

    @property
    def hash(self) -> str:
        return hash_hex(self.serialize())

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, obj):
        fields = {"version", "height", "prev_hash", "timestamp", "bits", "nonce", "payload"}
        if not isinstance(obj, dict) or set(obj) != fields:
            raise ValueError("Неверный формат блока")
        # type(), а не isinstance: True и 1.0 не должны проходить как 1.
        for name in ("version", "height", "timestamp", "bits", "nonce"):
            if type(obj[name]) is not int or not 0 <= obj[name] <= 0xffffffff:
                raise ValueError(f"Поле {name} должно быть целым числом в диапазоне uint32")
        for name in ("prev_hash", "payload"):
            if type(obj[name]) is not str:
                raise ValueError(f"Поле {name} должно быть строкой")
        return cls(**obj)
