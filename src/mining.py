import json, time, secrets
from block import Block
from config import MAX_FUTURE_SECONDS
from consensus import expected_bits, min_timestamp
from crypto import compact_to_target
from transactions import make_coinbase, make_payload, subsidy


class MiningJobs:
    """Задания для майнеров, подключённых к ноде напрямую (LOCAL)."""
    def __init__(self, storage):
        self.storage = storage

    def create(self, address):
        with self.storage.lock:
            tip = self.storage.tip()
            height = 0 if tip is None else tip.height + 1
            prev = '0' * 64 if tip is None else tip.hash
            bits = expected_bits(self.storage, height)
            txs, fees = self.storage.block_template()
            now = int(time.time())
            timestamp = max(now, min_timestamp(self.storage, height))
        if timestamp > now + MAX_FUTURE_SECONDS:
            raise ValueError('Цепь ушла вперёд по времени, подождите')
        payload = make_payload([make_coinbase(height, address, fees)] + [json.loads(t) for t in txs])
        block = Block(2 if txs else 1, height, prev, timestamp, bits, 0, payload)
        return {'job_id': secrets.token_hex(12), 'block': block.to_dict(),
                'target': hex(compact_to_target(bits)), 'subsidy_drvc': (subsidy(height) + fees) / 100_000_000}
