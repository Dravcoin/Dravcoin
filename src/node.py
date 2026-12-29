"""DRAVCOIN CORE: нода без окна.

    python node.py             нода с майнингом
    python node.py --no-mine   только хранить цепь и раздавать её другим (для сервера)
    python node.py --test      проверочный режим
    --connect адрес            подключиться ещё и к этой ноде
    --solo                     майнить в одиночку, без общего котла
"""
import os
import sys

if "--test" in sys.argv:
    os.environ["DRAVCOIN_TEST"] = "1"      # до импорта config; дочерние процессы получают то же

import multiprocessing
import signal
import time

from address import decode_address
from config import ADDRESS_PATH, COIN, COINBASE_MATURITY, DATABASE_PATH, NETWORK_NAME, SHARES_PATH, TEST_MODE
from crypto import compact_to_target
from genesis import open_chain
from miner import Miner, single_instance
from net import Network
from sharechain import ShareChain

def reward_address():
    try:
        with open(ADDRESS_PATH, encoding="utf-8") as fh:
            address = fh.read().strip()
        decode_address(address)
        return address
    except (OSError, ValueError):
        pass
    while True:
        address = input("Вставьте ваш адрес DRV1... для наград и нажмите Enter: ").strip()
        try:
            decode_address(address)
            break
        except ValueError:
            print("Неверный адрес. Скопируйте его целиком из веб-кошелька.")
    with open(ADDRESS_PATH, "w", encoding="utf-8") as fh:
        fh.write(address)
    return address


def duration(seconds):
    if seconds < 90:
        return f"{seconds:.0f} сек"
    if seconds < 5400:
        return f"{seconds / 60:.0f} мин"
    return f"{seconds / 3600:.1f} ч"


def difficulty(bits):
    return compact_to_target(0x1d00ffff) / compact_to_target(bits)


def status(storage, address):
    tip = storage.tip()
    total = storage.balance(address)
    mature = storage._one("SELECT COALESCE(SUM(amount),0) FROM utxos u WHERE address=? AND "
                          "(height<=? OR NOT EXISTS(SELECT 1 FROM blocks b WHERE b.block_hash=u.txid))",
                          (address, tip.height + 1 - COINBASE_MATURITY))[0]
    print(f"Высота {tip.height} | сложность {difficulty(tip.bits):.6g} | баланс {total / COIN:.8f} DRVC, "
          f"из них созрело {mature / COIN:.8f}")


def main():
    signal.signal(signal.SIGINT, signal.default_int_handler)
    lock = single_instance()
    if lock is None:
        sys.exit("Уже открыта другая программа DRAVCOIN CORE. Закройте её и запустите снова.")
    try:
        storage = open_chain()
    except ValueError as exc:
        sys.exit(str(exc))
    print(f"{NETWORK_NAME} CORE. Первый блок: {storage.get_block(0).hash}")
    print(f"База: {DATABASE_PATH}")
    address = None
    if "--no-mine" not in sys.argv:
        address = reward_address()
        print(f"Награды идут на {address}")
    shares = ShareChain(storage, SHARES_PATH)
    net = Network(storage, on_log=print, shares=shares)
    for i, arg in enumerate(sys.argv[:-1]):
        if arg == "--connect":
            net.add_node(sys.argv[i + 1])
    net.start()
    miner = None
    if address:
        def found(block):
            print(f"{time.strftime('%H:%M:%S')} Найден блок #{block.height}: {block.hash}")
            status(storage, address)
            net.poke()

        miner = Miner(storage, address, on_block=found, ready=lambda: not net.behind(),
                      shares=None if "--solo" in sys.argv else shares, on_share=lambda share: net.poke())
        print(f"Майнинг на {miner.workers} ядрах.")
        status(storage, address)
        miner.start()
    print("Остановить: Ctrl+C.")
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    shown, seen = 0.0, None
    try:
        while miner is None or miner.is_alive():
            time.sleep(0.5)
            if miner and miner.speed != shown:
                shown = miner.speed
                print(f"Скорость {shown / 1e6:.2f} MH/s, блок в среднем раз в "
                      f"{duration((1 << 256) / (miner.target + 1) / shown)}")
            now = (net.peer_count(), storage.tip().height if not net.syncing else -1)
            if now != seen and now[1] >= 0:
                seen = now
                print(f"Высота {now[1]}, подключено нод: {now[0]}")
    except KeyboardInterrupt:
        print("Остановлено.")
    finally:
        signal.signal(signal.SIGINT, signal.SIG_IGN)     # повторный Ctrl+C не должен прерывать закрытие
        if miner:
            miner.stop()
            miner.join(10)
        net.stop()
        shares.close()
        storage.close()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
