import os, sqlite3, json, threading, time
from block import Block
from config import MAX_BLOCK_TXS, MAX_PAYLOAD_BYTES, MAX_MEMPOOL, MIN_FEE_RATE, DUST_LIMIT, MAX_FUTURE_SECONDS
from consensus import validate_block
from crypto import block_work, hash_hex
from transactions import parse_payload, make_payload
from transfer import check_transfer, vsize


class Storage:
    """Одно соединение SQLite на все потоки, поэтому каждый доступ под self.lock."""
    def __init__(self, path):
        os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
        self.path = path
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA synchronous=NORMAL')
        self.db.execute('''CREATE TABLE IF NOT EXISTS blocks(height INTEGER PRIMARY KEY, block_hash TEXT UNIQUE NOT NULL, block_json TEXT NOT NULL)''')
        self.db.execute('''CREATE TABLE IF NOT EXISTS utxos(txid TEXT NOT NULL, output_index INTEGER NOT NULL, address TEXT NOT NULL, pubkey_hash TEXT NOT NULL, amount INTEGER NOT NULL, height INTEGER NOT NULL, PRIMARY KEY(txid,output_index))''')
        # Потраченные выходы хранятся для истории и отката веток.
        self.db.execute('''CREATE TABLE IF NOT EXISTS spent(txid TEXT NOT NULL, output_index INTEGER NOT NULL, address TEXT NOT NULL, pubkey_hash TEXT NOT NULL, amount INTEGER NOT NULL, height INTEGER NOT NULL, spent_height INTEGER NOT NULL, PRIMARY KEY(txid,output_index))''')
        self.db.execute('CREATE TABLE IF NOT EXISTS mempool(txid TEXT PRIMARY KEY, tx_json TEXT NOT NULL, fee INTEGER NOT NULL, size INTEGER NOT NULL, added INTEGER NOT NULL)')
        self.db.execute('CREATE INDEX IF NOT EXISTS idx_utxo_address ON utxos(address)')
        self.db.execute('CREATE INDEX IF NOT EXISTS idx_spent_height ON spent(spent_height)')
        self.db.commit()

    def _all(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def _one(self, sql, args=()):
        rows = self._all(sql, args)
        return rows[0] if rows else None

    def count(self): return self._one('SELECT COUNT(*) FROM blocks')[0]
    def utxo_count(self): return self._one('SELECT COUNT(*) FROM utxos')[0]
    def mempool_count(self): return self._one('SELECT COUNT(*) FROM mempool')[0]
    def balance(self, address):
        return self._one('SELECT COALESCE(SUM(amount),0) FROM utxos WHERE address=?', (address,))[0]

    def tip(self):
        row = self._one('SELECT block_json FROM blocks ORDER BY height DESC LIMIT 1')
        return Block.from_dict(json.loads(row[0])) if row else None

    def get_block(self, height):
        row = self._one('SELECT block_json FROM blocks WHERE height=?', (height,))
        return Block.from_dict(json.loads(row[0])) if row else None

    def get_utxo(self, txid, index):
        row = self._one('SELECT address,pubkey_hash,amount,height FROM utxos WHERE txid=? AND output_index=?', (txid, index))
        if not row:
            return None
        coinbase = self._one('SELECT 1 FROM blocks WHERE block_hash=?', (txid,)) is not None
        return {'address': row[0], 'pubkey_hash': row[1], 'amount': row[2], 'height': row[3], 'coinbase': coinbase}

    def block_changes(self, height):
        """Что блок создал и потратил — для сайта (кошелёк, эксплорер, статистика)."""
        block = self.get_block(height)
        result = {'height': height, 'hash': block.hash, 'prev': block.prev_hash, 'time': block.timestamp,
                  'bits': block.bits, 'miner': '', 'reward': 0, 'fees': 0, 'add': [], 'del': [], 'txs': []}
        if height == 0:
            return result
        for tx in parse_payload(block.payload):
            coinbase = tx['type'] == 'coinbase'
            sources, fee, size = [], 0, 0
            if coinbase:
                txid = block.hash
                result['miner'] = tx['outputs'][0]['address']
                result['reward'] = sum(o['amount'] for o in tx['outputs'])
            else:
                lines = ['DRAVCOIN-tx-v1']
                for item in tx['inputs']:
                    address, amount = self._one('SELECT address,amount FROM spent WHERE txid=? AND output_index=?',
                                                (item['txid'], item['index']))
                    lines.append(f"in:{item['txid']}:{item['index']}:{amount}")
                    sources.append([address, amount])
                    result['del'].append([item['txid'], item['index']])
                lines += [f"out:{o['address']}:{o['amount']}" for o in tx['outputs']]
                txid = hash_hex('\n'.join(lines).encode('utf-8'))
                fee = sum(a for _, a in sources) - sum(o['amount'] for o in tx['outputs'])
                size = vsize(len(tx['inputs']), len(tx['outputs']))
                result['fees'] += fee
            for i, out in enumerate(tx['outputs']):
                result['add'].append([txid, i, out['address'], out['amount'], height, int(coinbase)])
            result['txs'].append({'txid': txid, 'coinbase': int(coinbase), 'from': sources,
                                  'to': [[o['address'], o['amount']] for o in tx['outputs']],
                                  'fee': fee, 'size': size})
        return result

    # --- запись блоков ---
    def _apply(self, block):
        if block.height:
            for tx in parse_payload(block.payload):
                if tx['type'] == 'coinbase':
                    txid, outputs = block.hash, tx['outputs']
                else:
                    info = check_transfer(tx, self.get_utxo, block.height, set())
                    txid, outputs = info['txid'], info['outputs']
                    for prev, index, _ in info['inputs']:
                        self.db.execute('INSERT INTO spent SELECT txid,output_index,address,pubkey_hash,amount,height,? FROM utxos WHERE txid=? AND output_index=?',
                                        (block.height, prev, index))
                        self.db.execute('DELETE FROM utxos WHERE txid=? AND output_index=?', (prev, index))
                for i, out in enumerate(outputs):
                    self.db.execute('INSERT INTO utxos VALUES(?,?,?,?,?,?)',
                                    (txid, i, out['address'], out['pubkey_hash'], out['amount'], block.height))
        self.db.execute('INSERT INTO blocks VALUES(?,?,?)',
                        (block.height, block.hash, json.dumps(block.to_dict(), sort_keys=True)))

    def _prune_mempool(self):
        for txid, raw in self.db.execute('SELECT txid,tx_json FROM mempool').fetchall():
            tx = json.loads(raw)
            if any(self.get_utxo(i['txid'], i['index']) is None for i in tx['inputs']):
                self.db.execute('DELETE FROM mempool WHERE txid=?', (txid,))

    def add_block(self, block):
        """Записывает уже проверенный блок."""
        with self.lock, self.db:
            self._apply(block)
            self._prune_mempool()

    def accept(self, block):
        """Проверка и запись одним неделимым действием."""
        with self.lock:
            existing = self.get_block(block.height)
            if existing and existing.hash == block.hash:
                return True, 'OK'
            ok, reason = validate_block(block, self)
            if ok:
                self.add_block(block)
            return ok, reason

    def reorg(self, fork_height, blocks):
        """Переходит на другую ветку, только если суммарная работа на ней больше.

        Всё в одной транзакции: при любой ошибке база остаётся как была.
        """
        with self.lock:
            if fork_height < 0 or self.get_block(fork_height) is None:
                raise ValueError('Нет общей точки с цепочкой удалённого узла')
            old = [json.loads(r[0]) for r in self._all('SELECT block_json FROM blocks WHERE height>?', (fork_height,))]
            if sum(block_work(b.bits) for b in blocks) <= sum(block_work(b['bits']) for b in old):
                return False
            with self.db:
                self.db.execute('DELETE FROM utxos WHERE height>?', (fork_height,))
                self.db.execute('INSERT INTO utxos SELECT txid,output_index,address,pubkey_hash,amount,height FROM spent WHERE spent_height>? AND height<=?',
                                (fork_height, fork_height))
                self.db.execute('DELETE FROM spent WHERE spent_height>?', (fork_height,))
                self.db.execute('DELETE FROM blocks WHERE height>?', (fork_height,))
                for block in blocks:
                    ok, reason = validate_block(block, self)
                    if not ok:
                        raise ValueError(f'Блок {block.height} отклонён: {reason}')
                    self._apply(block)
                self._prune_mempool()
            for raw in old:  # переводы из отброшенной ветки возвращаются в очередь
                for tx in parse_payload(raw['payload'])[1:]:
                    try: self.add_tx(tx)
                    except ValueError: pass
            return True

    # --- блоки из сети ---
    def total_work(self):
        """Суммарная работа всей цепи: по ней ноды решают, чья цепь главная."""
        with self.lock:
            height, tip = self._one('SELECT height,block_hash FROM blocks ORDER BY height DESC LIMIT 1')
            known_height, known_hash, work = getattr(self, '_work', (-1, '', 0))
            row = self._one('SELECT block_hash FROM blocks WHERE height=?', (known_height,))
            if not row or row[0] != known_hash:
                known_height, work = -1, 0          # ветка сменилась: считаем заново
            for (raw,) in self._all('SELECT block_json FROM blocks WHERE height>? ORDER BY height', (known_height,)):
                work += block_work(json.loads(raw)['bits'])
            self._work = (height, tip, work)
            return work

    def receive(self, blocks):
        """Принимает идущие подряд блоки из сети. Возвращает (сколько добавлено, итог).

        Итог: ok; lighter (чужая ветка пока не тяжелее нашей); invalid; disconnected (не к чему приставить).
        """
        # Блок «из будущего» не повод считать соседа нарушителем: возможно, отстают наши часы.
        latest = int(time.time()) + MAX_FUTURE_SECONDS
        if any(block.timestamp > latest for block in blocks):
            return 0, 'disconnected'
        with self.lock:
            index = 0
            while index < len(blocks):
                mine = self.get_block(blocks[index].height)
                if not mine or mine.hash != blocks[index].hash:
                    break
                index += 1
            rest = blocks[index:]
            if not rest:
                return 0, 'ok'
            parent = self.get_block(rest[0].height - 1) if rest[0].height > 0 else None
            if parent is None or parent.hash != rest[0].prev_hash:
                return 0, 'disconnected'
            if parent.height == self.tip().height:
                for added, block in enumerate(rest):
                    if not self.accept(block)[0]:
                        return added, 'invalid'
                return len(rest), 'ok'
            try:
                if not self.reorg(parent.height, rest):
                    return 0, 'lighter'
            except ValueError:
                return 0, 'invalid'
            return len(rest), 'ok'

    # --- mempool ---
    def add_tx(self, tx):
        """Принимает перевод в очередь. Возвращает сведения о нём или бросает ValueError."""
        with self.lock:
            taken = set()
            for (raw,) in self._all('SELECT tx_json FROM mempool'):
                taken.update((i['txid'], i['index']) for i in json.loads(raw)['inputs'])
            try:
                info = check_transfer(tx, self.get_utxo, self.tip().height + 1, set())
            except (TypeError, KeyError) as exc:
                raise ValueError('Некорректный перевод') from exc
            if self._one('SELECT 1 FROM mempool WHERE txid=?', (info['txid'],)):
                return info
            if any((t, i) in taken for t, i, _ in info['inputs']):
                raise ValueError('Эти монеты уже отправляются другим переводом')
            if info['fee'] < info['size'] * MIN_FEE_RATE:
                raise ValueError(f"Комиссия меньше минимальной: {info['size'] * MIN_FEE_RATE} сатоши")
            if any(o['amount'] < DUST_LIMIT for o in info['outputs']):
                raise ValueError(f'Сумма выхода меньше {DUST_LIMIT} сатоши')
            if self.mempool_count() >= MAX_MEMPOOL:
                raise ValueError('Очередь переводов переполнена')
            with self.db:
                self.db.execute('INSERT INTO mempool VALUES(?,?,?,?,?)',
                                (info['txid'], json.dumps(tx, sort_keys=True, separators=(',', ':')),
                                 info['fee'], info['size'], int(time.time())))
            return info

    def mempool_txs(self):
        """Сначала самая высокая комиссия за байт, как выбирают майнеры Bitcoin."""
        return self._all('SELECT txid,tx_json,fee,size FROM mempool ORDER BY CAST(fee AS REAL)/size DESC, added')

    def block_template(self):
        """(список JSON-строк переводов для блока, сумма комиссий)."""
        chosen, fees, size = [], 0, 1000
        for _, raw, fee, _ in self.mempool_txs():
            if len(chosen) < MAX_BLOCK_TXS - 1 and size + len(raw) + 1 <= MAX_PAYLOAD_BYTES:
                chosen.append(raw)
                fees += fee
                size += len(raw) + 1
        return chosen, fees

    def close(self):
        with self.lock:
            self.db.close()
