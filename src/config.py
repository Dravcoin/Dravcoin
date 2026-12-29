"""Правила цепи Dravcoin (DRVC)."""
import os

# Проверочный режим: отдельная сеть с лёгкой сложностью, чтобы быстро всё посмотреть.
TEST_MODE = os.environ.get("DRAVCOIN_TEST") == "1"
# Второй кошелёк на том же компьютере (для проверки общего котла): своя папка и свой порт.
SECOND = os.environ.get("DRAVCOIN_SECOND") == "1"

NETWORK_NAME = "DRAVCOIN TEST" if TEST_MODE else "DRAVCOIN"
NETWORK_MAGIC = "DRVT" if TEST_MODE else "DRVC"     # по этой метке ноды узнают свою сеть
PROTOCOL_VERSION = 1
VERSION = "1.0 beta"                        # версия программы (на сеть не влияет)
P2P_HOST = os.environ.get("DRAVCOIN_P2P_HOST", "0.0.0.0")
MAIN_PORT = 17334 if TEST_MODE else 17333
P2P_PORT = MAIN_PORT + 2 if SECOND else MAIN_PORT

if os.name == "nt":
    _data_root = os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))
else:
    _data_root = os.path.join(os.path.expanduser("~"), ".local", "share")
DATA_DIR = os.environ.get("DRAVCOIN_DATA") or os.path.join(_data_root, "DRAVCOIN-CORE", ("test" if TEST_MODE else "main") + ("-2" if SECOND else ""))
DATABASE_PATH = os.path.join(DATA_DIR, "chain.sqlite3")
ADDRESS_PATH = os.path.join(DATA_DIR, "reward-address.txt")
PEERS_PATH = os.path.join(DATA_DIR, "peers.json")
SHARES_PATH = os.path.join(DATA_DIR, "shares2.sqlite3")

# Общий котёл
SHARE_SPACING = 1 if TEST_MODE else 5                  # как часто во всей сети появляется доля, сек
SHARE_MIN_HASHES = 50_000 if TEST_MODE else 2_000_000  # самая лёгкая доля
SHARE_WINDOW = 17_280                                  # столько долей помнится (сутки при доле раз в 5 сек)

# Точки входа в сеть. Свои можно добавить в кошельке или переменной DRAVCOIN_SEEDS (через запятую).
SEEDS = [s for s in os.environ.get("DRAVCOIN_SEEDS", "node.dravcoin.com").split(",") if s.strip()]
if SECOND:
    SEEDS.append(f"127.0.0.1:{MAIN_PORT}")      # первый кошелёк на этом же компьютере
MAX_OUTBOUND = 8
MAX_INBOUND = 128
MAX_PER_IP = 16          # у каждой ноды до двух соединений; за одним роутером их может быть несколько
UPLOAD_BYTES_PER_SECOND = 1_000_000

COIN = 100_000_000
INITIAL_SUBSIDY = 50
HALVING_INTERVAL = 210_000
MAX_MONEY = 21_000_000 * COIN

# Сложность и время блока — как в Биткоине
TARGET_BLOCK_SECONDS = 600
RETARGET_INTERVAL = 2016
# 0x1d00ffff — сложность 1, стартовая и минимальная. В проверочном режиме около 33 миллионов хешей на блок:
# несколько секунд на обычном ПК, и за это время успевают набраться доли разных участников.
POW_LIMIT_BITS = 0x1d7fffff if TEST_MODE else 0x1d00ffff
MAX_FUTURE_SECONDS = 2 * 60 * 60
MEDIAN_TIME_SPAN = 11          # время блока должно быть больше среднего (медианы) из 11 предыдущих
MAX_TIMEWARP = 600             # защита от искажения времени на границе пересчёта (BIP94)

MAX_BLOCK_BYTES = 1_000_000
COINBASE_MATURITY = 100
MIN_FEE_RATE = 1
DUST_LIMIT = 546
MAX_TX_IO = 100
MAX_BLOCK_TXS = 500
MAX_PAYLOAD_BYTES = 200_000
MAX_MEMPOOL = 5000
