import time
from config import POW_LIMIT_BITS, RETARGET_INTERVAL, TARGET_BLOCK_SECONDS, MAX_FUTURE_SECONDS, MAX_BLOCK_BYTES, MAX_PAYLOAD_BYTES, MAX_BLOCK_TXS, MEDIAN_TIME_SPAN, MAX_TIMEWARP
from crypto import check_pow, compact_to_target
from transactions import validate_coinbase, parse_payload
from transfer import check_transfer

def target_to_compact(target):
    size=(target.bit_length()+7)//8
    compact=target << (8*(3-size)) if size<=3 else target >> (8*(size-3))
    if compact & 0x00800000: compact >>= 8; size += 1
    return (size<<24)|(compact & 0x007fffff)
def expected_bits(storage,height):
    tip=storage.tip()
    if tip is None or height==0: return POW_LIMIT_BITS
    if height % RETARGET_INTERVAL: return tip.bits
    first=storage.get_block(height-RETARGET_INTERVAL)
    if first is None: raise ValueError('Нет блока для пересчёта сложности')
    expected=RETARGET_INTERVAL*TARGET_BLOCK_SECONDS
    actual=max(expected//4,min(tip.timestamp-first.timestamp,expected*4))
    target=compact_to_target(tip.bits)*actual//expected
    return target_to_compact(min(target,compact_to_target(POW_LIMIT_BITS)))
def median_time_past(storage,height):
    """Медиана времени последних 11 блоков перед высотой height."""
    times=sorted(storage.get_block(h).timestamp for h in range(max(0,height-MEDIAN_TIME_SPAN),height))
    return times[len(times)//2]
def min_timestamp(storage,height):
    """Самое раннее допустимое время блока на этой высоте."""
    earliest=median_time_past(storage,height)+1
    if height % RETARGET_INTERVAL == 0:
        earliest=max(earliest,storage.tip().timestamp-MAX_TIMEWARP)
    return earliest
def validate_block(block,storage,check_work=True):
    tip=storage.tip(); height=0 if tip is None else tip.height+1
    if block.height != height: return False,f'Ожидалась высота {height}'
    prev='0'*64 if tip is None else tip.hash
    if block.prev_hash != prev: return False,'Неверный предыдущий хеш'
    if block.version not in (1,2,3): return False,'Неподдерживаемая версия'
    if block.height == 0:
        from genesis import create_genesis
        expected_genesis = create_genesis()
        same = block.to_dict() == expected_genesis.to_dict()
        return (same, 'OK' if same else 'Неверный genesis-блок')
    if block.timestamp > int(time.time())+MAX_FUTURE_SECONDS: return False,'Время блока слишком далеко в будущем'
    if block.timestamp < min_timestamp(storage,block.height): return False,'Время блока слишком раннее'
    bits=expected_bits(storage,block.height)
    if block.bits != bits: return False,'Неверная сложность'
    if len(block.payload.encode('utf-8')) > MAX_PAYLOAD_BYTES or len(block.to_dict()['payload']) > MAX_BLOCK_BYTES:
        return False,'Блок слишком большой'
    try:
        if check_work and not check_pow(block.hash,block.bits): return False,'Proof of Work не пройден'
        check_transactions(block,storage)
    except (ValueError, TypeError, RecursionError) as exc: return False,str(exc)
    return True,'OK'

def check_transactions(block,storage):
    txs=parse_payload(block.payload)
    if not 1 <= len(txs) <= MAX_BLOCK_TXS: raise ValueError('Неверное число транзакций')
    # version 1: только coinbase, version 2: есть переводы
    # version 3: блок пула, награда на несколько адресов, переводы по желанию
    if block.version != 3 and (block.version == 2) != (len(txs) > 1): raise ValueError('Версия блока не соответствует содержимому')
    created, spent, fees = {}, set(), 0
    def get_utxo(txid,index): return created.get((txid,index)) or storage.get_utxo(txid,index)
    for tx in txs[1:]:
        info=check_transfer(tx,get_utxo,block.height,spent)
        fees+=info['fee']
        for i,out in enumerate(info['outputs']):
            created[(info['txid'],i)]=dict(out,height=block.height,coinbase=False)
    validate_coinbase(txs[0],block.height,fees,block.version)
