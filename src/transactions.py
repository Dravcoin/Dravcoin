import json
from address import decode_address
from config import COIN, INITIAL_SUBSIDY, HALVING_INTERVAL

def subsidy(height):
    halvings = height // HALVING_INTERVAL
    if halvings >= 64: return 0
    return (INITIAL_SUBSIDY * COIN) >> halvings

def parse_payload(payload):
    try: obj = json.loads(payload)
    except Exception as exc: raise ValueError('Некорректный payload транзакций') from exc
    if not isinstance(obj, dict) or set(obj) != {'transactions'} or not isinstance(obj['transactions'], list):
        raise ValueError('Неверная структура payload')
    return obj['transactions']

def make_coinbase(height, address, fees=0):
    pubkey_hash = decode_address(address)
    return {'type':'coinbase','height':height,'outputs':[{'address':address,'pubkey_hash':pubkey_hash.hex(),'amount':subsidy(height)+fees}]}

def make_payload(transactions):
    return json.dumps({'transactions':transactions}, sort_keys=True, separators=(',',':'))

MAX_COINBASE_OUTPUTS = 100   # блок пула (версия 3): столько участников в одной награде

def make_pool_coinbase(height, outputs, extra):
    return {'type':'coinbase','height':height,'extra':extra,
            'outputs':[{'address':a,'pubkey_hash':decode_address(a).hex(),'amount':v} for a, v in outputs]}

def validate_coinbase(tx, height, fees, version=1):
    keys = {'type','height','outputs'} | ({'extra'} if version == 3 else set())
    if not isinstance(tx, dict) or set(tx) != keys or tx['type'] != 'coinbase' or type(tx['height']) is not int or tx['height'] != height:
        raise ValueError('Неверная coinbase-транзакция')
    if version == 3 and (type(tx['extra']) is not str or len(tx['extra']) > 32 or any(c not in '0123456789abcdef' for c in tx['extra'])):
        raise ValueError('Неверное поле extra')
    limit = MAX_COINBASE_OUTPUTS if version == 3 else 1
    if not isinstance(tx['outputs'], list) or not 1 <= len(tx['outputs']) <= limit:
        raise ValueError('Неверный список coinbase outputs')
    total, seen = 0, set()
    for out in tx['outputs']:
        if not isinstance(out, dict) or set(out) != {'address','pubkey_hash','amount'}: raise ValueError('Неверный coinbase output')
        h = decode_address(out['address'])
        if h.hex() != out['pubkey_hash']: raise ValueError('Хеш адреса не совпадает')
        if type(out['amount']) is not int or out['amount'] < 0 or out['address'] in seen: raise ValueError('Неверный coinbase output')
        if len(tx['outputs']) > 1 and out['amount'] <= 0: raise ValueError('Пустой выход награды')
        seen.add(out['address'])
        total += out['amount']
    if total != subsidy(height) + fees: raise ValueError('Неверная награда блока')
