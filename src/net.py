"""Сеть DRAVCOIN CORE: ноды обмениваются блоками, переводами и адресами.

Нода за «серым» IP подключается сама и в том же соединении и скачивает, и отдаёт.
"""
import ipaddress
import json
import os
import random
import socket
import sqlite3
import threading
import time
import uuid

from block import Block
from config import (MAIN_PORT, MAX_INBOUND, MAX_OUTBOUND, MAX_PER_IP, NETWORK_MAGIC, P2P_HOST, P2P_PORT, PEERS_PATH,
                    PROTOCOL_VERSION, SEEDS, UPLOAD_BYTES_PER_SECOND)

MAX_MESSAGE = 2_000_000
BATCH = 500
BATCH_BYTES = 1_200_000
MAX_BRANCH_BYTES = 20_000_000      # сколько блоков чужой ветки держим в памяти
MAX_KNOWN = 1000
TIMEOUT = 20
IDLE = 90
POLL = 1.0


class Misbehaving(ValueError):
    """Узел прислал то, что честная нода прислать не может."""


def send_msg(sock, obj):
    raw = json.dumps(obj, separators=(",", ":")).encode("utf-8")
    if len(raw) > MAX_MESSAGE:
        raise ValueError("Сообщение слишком большое")
    sock.sendall(len(raw).to_bytes(4, "big") + raw)
    return len(raw)


def _exact(sock, size):
    parts = []
    while size:
        chunk = sock.recv(min(size, 65536))
        if not chunk:
            raise ConnectionError("Соединение закрыто")
        parts.append(chunk)
        size -= len(chunk)
    return b"".join(parts)


def recv_msg(sock):
    size = int.from_bytes(_exact(sock, 4), "big")
    if not 1 <= size <= MAX_MESSAGE:
        raise ValueError("Недопустимый размер сообщения")
    msg = json.loads(_exact(sock, size).decode("utf-8"))
    if not isinstance(msg, dict):
        raise ValueError("Неверное сообщение")
    return msg


def clean_host(host):
    """IPv4 внутри IPv6 (::ffff:1.2.3.4) показываем как обычный IPv4."""
    return host[7:] if host.startswith("::ffff:") and "." in host else host


def is_public(host):
    try:
        return ipaddress.ip_address(host).is_global
    except ValueError:
        return True          # доменное имя


def parse_address(text, default_port=MAIN_PORT):
    """'host', 'host:port', '[ipv6]:port' -> (host, port)."""
    text = text.strip()
    if text.startswith("["):
        host, _, rest = text[1:].partition("]")
        port = rest.lstrip(":")
    elif text.count(":") == 1:
        host, port = text.split(":")
    else:
        host, port = text, ""
    port = int(port) if port else default_port
    if not host or not 0 < port < 65536:
        raise ValueError("Неверный адрес ноды")
    return host, port


def blocks_from(storage, start):
    blocks, size = [], 0
    for height in range(max(1, start), max(1, start) + BATCH):
        block = storage.get_block(height)
        if not block:
            break
        raw = block.to_dict()
        size += len(json.dumps(raw)) + 2
        if blocks and size > BATCH_BYTES:
            break
        blocks.append(raw)
    return blocks


class Branch:
    """Копит блоки чужой ветки, пока в ней не станет больше работы, чем у нас."""
    def __init__(self, storage):
        self.storage, self.blocks, self.size = storage, [], 0

    def add(self, raws):
        if not isinstance(raws, list) or len(raws) > BATCH:
            raise Misbehaving("Неверный список блоков")
        try:
            blocks = [Block.from_dict(raw) for raw in raws]
        except (ValueError, TypeError) as exc:
            raise Misbehaving(str(exc))
        for a, b in zip(blocks, blocks[1:]):
            if b.height != a.height + 1 or b.prev_hash != a.hash:
                raise Misbehaving("Блоки идут не по порядку")
        last = self.blocks[-1] if self.blocks else None
        if blocks and last and (blocks[0].height != last.height + 1 or blocks[0].prev_hash != last.hash):
            self.blocks, self.size = [], 0          # отправитель начал заново
        for block in blocks:
            self.blocks.append(block)
            self.size += len(block.payload) + 300
        if self.size > MAX_BRANCH_BYTES:
            raise ValueError("Слишком длинная боковая ветка")
        if not self.blocks:
            return 0, "ok"
        added, result = self.storage.receive(self.blocks)
        if result == "invalid":
            raise Misbehaving("Блок не прошёл проверку")
        if result != "lighter":
            self.blocks, self.size = [], 0
        return added, result


class Network:
    def __init__(self, storage, port=P2P_PORT, seeds=None, peers_path=PEERS_PATH, on_log=lambda text: None,
                 outbound=MAX_OUTBOUND, shares=None):
        self.storage, self.port, self.on_log = storage, port, on_log
        self.shares = shares
        self.seeds = [parse_address(s) for s in (SEEDS if seeds is None else seeds)]
        self.peers_path, self.outbound = peers_path, outbound
        self.node_id = uuid.uuid4().hex
        self.genesis = storage.get_block(0).hash
        self.lock = threading.Lock()
        self.known = {}          # (host, port) -> {"since": когда впервые доступна, "ok": последняя связь}
        self.out = {}            # (host, port) -> {"id", "height"}
        self.inbound = {}        # сокет -> {"host", "id", "height"}
        self.banned = {}         # host -> до какого времени
        self.tried = {}          # (host, port) -> когда пробовали
        self.probing = set()
        self.listening = False
        self.reached = 0         # сколько раз к нам подключились из интернета
        self.syncing = 0         # сколько соединений сейчас скачивают блоки
        self.sent_window = (0, 0)
        self.stopped = threading.Event()
        self.wake = threading.Condition()
        self.news = 0            # растёт с каждым новым блоком, долей или переводом
        self.server = None
        self._load()

    # --- список известных нод ---
    def _load(self):
        try:
            with open(self.peers_path, encoding="utf-8") as fh:
                for host, port, since, ok in json.load(fh):
                    self.known[(str(host), int(port))] = {"since": float(since), "ok": float(ok)}
        except (OSError, ValueError, TypeError):
            pass

    def _save(self):
        with self.lock:
            data = [[h, p, v["since"], v["ok"]] for (h, p), v in self.known.items()]
        try:
            os.makedirs(os.path.dirname(self.peers_path), exist_ok=True)
            with open(self.peers_path + ".tmp", "w", encoding="utf-8") as fh:
                json.dump(data, fh)
            os.replace(self.peers_path + ".tmp", self.peers_path)
        except OSError:
            pass

    def remember(self, address, ok=False):
        now = time.time()
        with self.lock:
            item = self.known.get(address)
            if item is None:
                if len(self.known) >= MAX_KNOWN:
                    oldest = min(self.known, key=lambda a: self.known[a]["ok"])
                    del self.known[oldest]
                item = self.known[address] = {"since": 0.0, "ok": 0.0}
            if ok:
                if now - item["ok"] > 3 * 86400 or not item["since"]:
                    item["since"] = now
                item["ok"] = now

    def add_node(self, text):
        address = parse_address(text)
        if address not in self.seeds:
            self.seeds.append(address)
        self.remember(address)

    # --- сведения для окна и статистики ---
    def peers(self):
        """По одной строке на ноду, даже если соединения есть в обе стороны."""
        with self.lock:
            found = {}
            for (h, p), v in self.out.items():
                if v["id"]:
                    found[v["id"]] = {"host": h, "port": p, "out": True, "in": False, "height": v["height"]}
            for v in self.inbound.values():
                if v["id"]:
                    item = found.setdefault(v["id"], {"host": v["host"], "port": 0, "out": False, "height": 0})
                    item["in"] = True
                    item["height"] = max(item["height"], v["height"])
        return list(found.values())

    def peer_count(self):
        return len(self.peers())

    def behind(self):
        """Идёт скачивание и мы отстали заметно: майнить пока бессмысленно."""
        return bool(self.syncing) and self.best_height() - self.storage.tip().height > 2

    def best_height(self):
        return max((p["height"] for p in self.peers()), default=0)

    # --- запуск и остановка ---
    def start(self):
        self._listen()
        threading.Thread(target=self._manage, daemon=True).start()

    def _listen(self):
        for family, host in ((socket.AF_INET6, "::"), (socket.AF_INET, P2P_HOST)):
            if family == socket.AF_INET6 and (P2P_HOST != "0.0.0.0" or not socket.has_ipv6):
                continue
            server = None
            try:
                server = socket.socket(family, socket.SOCK_STREAM)
                if os.name != "nt":
                    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                if family == socket.AF_INET6:     # один порт и для IPv6, и для IPv4
                    server.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
                server.bind((host, self.port))
                server.listen(64)
            except OSError:
                if server:              # например, на компьютере выключен IPv6
                    server.close()
                continue
            self.server, self.listening = server, True
            threading.Thread(target=self._accept, daemon=True).start()
            return
        self.on_log(f"Порт {self.port} занят: входящие подключения не принимаются")

    def stop(self):
        self.stopped.set()
        self.poke()
        if self.server:
            try: self.server.close()
            except OSError: pass
        with self.lock:
            sockets = list(self.inbound)
        for sock in sockets:
            try: sock.close()
            except OSError: pass
        self._save()

    def poke(self):
        """Появился новый блок или перевод: не ждать следующего опроса."""
        with self.wake:
            self.news += 1
            self.wake.notify_all()

    def _ban(self, host, reason):
        self.on_log(f"Нода {host} отключена на 10 минут: {reason}")
        with self.lock:
            self.banned[host] = time.time() + 600

    def _throttle(self, size):
        """Общий предел отдачи, чтобы нода не занимала весь канал."""
        with self.lock:
            second, used = self.sent_window
            now = int(time.time())
            used = used + size if second == now else size
            self.sent_window = (now, used)
        if used > UPLOAD_BYTES_PER_SECOND:
            self.stopped.wait(min(2.0, used / UPLOAD_BYTES_PER_SECOND - 1))

    # --- входящие ---
    def _accept(self):
        while not self.stopped.is_set():
            try:
                sock, address = self.server.accept()
            except OSError:
                if self.stopped.is_set():
                    return
                time.sleep(0.2)
                continue
            host = clean_host(address[0])
            with self.lock:
                same = sum(1 for v in self.inbound.values() if v["host"] == host)
                loop = host in ("127.0.0.1", "::1")
                refuse = self.banned.get(host, 0) > time.time() or (not loop and same >= MAX_PER_IP) \
                    or len(self.inbound) >= MAX_INBOUND + 8
                if not refuse:
                    self.inbound[sock] = {"host": host, "id": "", "height": 0}
            if refuse:
                sock.close()
                continue
            threading.Thread(target=self._serve, args=(sock, host), daemon=True).start()

    def _serve(self, sock, host):
        try:
            sock.settimeout(TIMEOUT)
            hello = recv_msg(sock)
            if (hello.get("type") != "hello" or hello.get("magic") != NETWORK_MAGIC
                    or hello.get("protocol") != PROTOCOL_VERSION or hello.get("genesis") != self.genesis):
                return
            node_id, port = str(hello.get("node_id", ""))[:32], hello.get("port")
            with self.lock:
                full = len(self.inbound) > MAX_INBOUND
                self.inbound[sock]["id"] = node_id
                if node_id != self.node_id and is_public(host):
                    self.reached += 1
            send_msg(sock, {"type": "hello", "node_id": self.node_id, **self._status()})
            if type(port) is int and 0 < port < 65536 and not hello.get("probe") and node_id != self.node_id:
                threading.Thread(target=self._probe, args=((host, port),), daemon=True).start()
            sock.settimeout(IDLE)
            branch = Branch(self.storage)
            while not self.stopped.is_set():
                msg = recv_msg(sock)
                if type(msg.get("height")) is int:
                    with self.lock:
                        self.inbound[sock]["height"] = msg["height"]
                if full and msg.get("type") != "get_addr":
                    return                       # мест нет: отдаём только адреса других нод
                self._throttle(send_msg(sock, self._reply(msg, branch, host)))
        except Misbehaving as exc:
            self._ban(host, exc)
        except (OSError, ValueError, KeyError, TypeError, RecursionError, sqlite3.Error):
            pass
        finally:
            try: sock.close()
            except OSError: pass
            with self.lock:
                self.inbound.pop(sock, None)

    def _probe(self, address):
        """Добавляет ноду в общий список, только если к ней действительно можно подключиться."""
        with self.lock:
            if address in self.probing or len(self.probing) >= 8 or \
                    time.time() - self.known.get(address, {}).get("ok", 0) < 600:
                return
            self.probing.add(address)
        try:
            with socket.create_connection(address, timeout=5) as sock:
                sock.settimeout(5)
                send_msg(sock, self._hello(probe=True))
                if recv_msg(sock).get("type") == "hello":
                    self.remember(address, ok=True)
        except (OSError, ValueError):
            pass
        finally:
            with self.lock:
                self.probing.discard(address)

    def _status(self):
        with self.storage.lock:
            tip = self.storage.tip()
            return {"height": tip.height, "tip": tip.hash, "work": "%x" % self.storage.total_work()}

    def _hello(self, probe=False):
        return {"type": "hello", "magic": NETWORK_MAGIC, "protocol": PROTOCOL_VERSION, "genesis": self.genesis,
                "node_id": self.node_id, "port": self.port if self.listening else 0, "probe": probe}

    def _reply(self, msg, branch, host):
        kind = msg.get("type")
        if kind == "status":
            return {"type": "status", **self._status()}
        if kind == "get_hash":
            block = self.storage.get_block(int(msg["at"]))
            return {"type": "hash", "hash": block.hash if block else None}
        if kind == "get_blocks":
            return {"type": "blocks", "blocks": blocks_from(self.storage, int(msg["start"]))}
        if kind == "put_blocks":
            added, result = branch.add(msg["blocks"])
            if added:
                self.on_log(f"От {host} получено блоков: {added}")
                self.poke()
            return {"type": "result", "result": result}
        if kind == "mempool":
            return {"type": "mempool", "ids": [row[0] for row in self.storage.mempool_txs()][:5000]}
        if kind == "get_txs":
            return {"type": "txs", "txs": self._txs(msg["ids"])}
        if kind == "put_txs":
            self._take(msg["txs"])
            return {"type": "ok"}
        if kind == "shares":
            if not self.shares:
                return {"type": "shares", "items": [], "cursor": 0}
            items, cursor = self.shares.since(int(msg["after"]), BATCH_BYTES)
            return {"type": "shares", "items": items, "cursor": cursor}
        if kind == "wait_shares":
            return self._wait_news(int(msg["after"]), msg.get("tip"))
        if kind == "put_shares":
            self._take_shares(msg["items"])
            return {"type": "ok"}
        if kind == "get_addr":
            fresh = time.time() - 86400
            with self.lock:
                good = [list(a) for a, v in self.known.items()
                        if v["ok"] > fresh and (is_public(a[0]) or not is_public(host))]
            random.shuffle(good)
            return {"type": "addr", "peers": good[:100]}
        raise Misbehaving("Неизвестная команда")

    def _wait_news(self, after, tip):
        """Отвечает сразу, как только появилась новая доля или блок (иначе через 5 секунд)."""
        end = time.time() + 5
        while True:
            seen = self.news
            items, cursor = self.shares.since(after, BATCH_BYTES) if self.shares else ([], 0)
            top = self.storage.tip().hash
            if items or top != tip or time.time() >= end or self.stopped.is_set():
                return {"type": "shares", "items": items, "cursor": cursor, "tip": top}
            with self.wake:
                if self.news == seen:
                    self.wake.wait(0.5)

    def _txs(self, ids):
        wanted = set(ids[:5000])
        txs, size = [], 0
        for txid, raw, _, _ in self.storage.mempool_txs():
            if txid in wanted:
                size += len(raw) + 2
                if size > BATCH_BYTES:
                    break
                txs.append(json.loads(raw))
        return txs

    def _take(self, txs):
        for tx in txs[:5000]:
            try:
                self.storage.add_tx(tx)
            except (ValueError, TypeError, KeyError):
                pass            # уже потрачено или не подходит: это не нарушение

    def _take_shares(self, items):
        if not self.shares:
            return
        if not isinstance(items, list) or len(items) > 500:
            raise Misbehaving("Неверный список долей")
        self.shares.retry()
        added = 0
        for item in items:
            result = self.shares.add(item)
            if result == "invalid":
                # доля могла устареть из-за смены ветки, поэтому не баним, а просто не берём
                continue
            added += result == "ok"
        if added:
            self.poke()

    @staticmethod
    def _share_id(item):
        try:
            return Block.from_dict(item["block"]).hash
        except (KeyError, TypeError, ValueError):
            raise Misbehaving("Неверная доля")

    def _stream(self, address, entry, received):
        """Второе соединение: чужие доли и известие о новом блоке приходят сразу, без очередного опроса."""
        def alive():                # пока живо основное соединение, при котором мы открылись
            return not self.stopped.is_set() and self.out.get(address) is entry

        try:
            with socket.create_connection(address, timeout=8) as sock:
                sock.settimeout(TIMEOUT)
                send_msg(sock, self._hello(probe=True))
                if recv_msg(sock).get("type") != "hello":
                    return
                cursor, tip = 0, None
                while alive():
                    send_msg(sock, {"type": "wait_shares", "after": cursor, "tip": tip,
                                    "height": self.storage.tip().height})
                    got = recv_msg(sock)
                    if got.get("type") != "shares":
                        return
                    cursor = max(cursor, int(got["cursor"]))
                    if len(received) > 20_000:
                        received.clear()
                    received.update(self._share_id(item) for item in got["items"])
                    self._take_shares(got["items"])
                    if got["tip"] != tip:
                        tip = got["tip"]
                        if self.storage.tip().hash != tip:
                            self.poke()          # у соседа другой блок: основное соединение заберёт его
        except Misbehaving as exc:
            self._ban(address[0], exc)
        except (OSError, ValueError, KeyError, TypeError, RecursionError, sqlite3.Error):
            pass

    def _sync_shares(self, ask, cursors):
        if not self.shares:
            return
        items, last = self.shares.since(cursors[1], BATCH_BYTES)
        new = [item for item in items if self._share_id(item) not in cursors[2]]   # их же не отправляем назад
        if new:
            ask({"type": "put_shares", "items": new}, "ok")
        cursors[1] = last

    # --- исходящие ---
    def _manage(self):
        last_save = time.time()
        while not self.stopped.is_set():
            now = time.time()
            with self.lock:
                free = self.outbound - len(self.out)
                busy = set(self.out)
                others = [a for a in self.known if a not in busy and a not in self.seeds]
            random.shuffle(others)
            for address in [a for a in self.seeds if a not in busy] + others:
                if free <= 0:
                    break
                if now - self.tried.get(address, 0) < 30 or self.banned.get(address[0], 0) > now:
                    continue
                self.tried[address] = now
                with self.lock:
                    self.out[address] = {"id": "", "height": 0}
                free -= 1
                threading.Thread(target=self._talk, args=(address,), daemon=True).start()
            if now - last_save > 60:
                last_save = now
                self._save()
            self.stopped.wait(1)

    def _talk(self, address):
        host = address[0]
        try:
            with socket.create_connection(address, timeout=8) as sock:
                sock.settimeout(TIMEOUT)

                def ask(msg, expected):
                    msg["height"] = self.storage.tip().height
                    self._throttle(send_msg(sock, msg))
                    response = recv_msg(sock)
                    if response.get("type") != expected:
                        raise ValueError("Неожиданный ответ узла")
                    return response

                send_msg(sock, self._hello())
                hello = recv_msg(sock)
                node_id = str(hello.get("node_id", ""))
                if hello.get("type") != "hello" or node_id == self.node_id:
                    return
                with self.lock:
                    if any(v["id"] == node_id for v in self.out.values()):
                        return              # та же нода под другим адресом
                    self.out[address] = {"id": node_id, "height": int(hello["height"])}
                self.remember(address, ok=True)
                last_addr, cursors = 0.0, [0, 0, set()]   # [1] номер отданных долей, [2] что пришло от соседа
                if self.shares:
                    threading.Thread(target=self._stream, args=(address, self.out[address], cursors[2]), daemon=True).start()
                while not self.stopped.is_set():
                    seen = self.news
                    theirs = ask({"type": "status"}, "status")
                    with self.lock:
                        self.out[address]["height"] = int(theirs["height"])
                    self._sync(ask, theirs)
                    self._sync_txs(ask)
                    self._sync_shares(ask, cursors)
                    if time.time() - last_addr > 60:
                        last_addr = time.time()
                        for item in ask({"type": "get_addr"}, "addr")["peers"][:100]:
                            found = (str(item[0])[:255], int(item[1]))
                            if 0 < found[1] < 65536 and (is_public(found[0]) or not is_public(host)):
                                self.remember(found)
                        self.remember(address, ok=True)
                    with self.wake:
                        if self.news == seen:
                            self.wake.wait(POLL)
        except Misbehaving as exc:
            self._ban(host, exc)
        except (OSError, ValueError, KeyError, TypeError, IndexError, RecursionError, sqlite3.Error):
            pass                      # нода недоступна: попробуем позже
        finally:
            with self.lock:
                self.out.pop(address, None)

    def _sync(self, ask, theirs):
        their_work, mine = int(theirs["work"], 16), self.storage.total_work()
        if their_work == mine:
            return
        # ищем последний общий блок, отступая всё большими шагами
        fork, step = min(self.storage.tip().height, int(theirs["height"])), 1
        while fork > 0:
            block = self.storage.get_block(fork)
            if block and ask({"type": "get_hash", "at": fork}, "hash")["hash"] == block.hash:
                break
            fork, step = max(0, fork - step), step * 2
        if their_work > mine:
            branch, start = Branch(self.storage), fork + 1
            with self.lock:
                self.syncing += 1
            try:
                while not self.stopped.is_set():
                    got = ask({"type": "get_blocks", "start": start}, "blocks")["blocks"]
                    if not got:
                        break
                    start += len(got)
                    added, result = branch.add(got)
                    if added:
                        if self.shares:
                            self.shares.retry()     # доли, ждавшие этот блок
                        self.poke()
                    if result == "disconnected":
                        break
            finally:
                with self.lock:
                    self.syncing -= 1
        else:
            start = fork + 1
            while not self.stopped.is_set():
                blocks = blocks_from(self.storage, start)
                if not blocks:
                    break
                start += len(blocks)
                if ask({"type": "put_blocks", "blocks": blocks}, "result")["result"] == "disconnected":
                    break

    def _sync_txs(self, ask):
        theirs = set(ask({"type": "mempool"}, "mempool")["ids"])
        mine = {row[0] for row in self.storage.mempool_txs()}
        if theirs - mine:
            self._take(ask({"type": "get_txs", "ids": list(theirs - mine)[:5000]}, "txs")["txs"])
        missing = list(mine - theirs)
        if missing:
            ask({"type": "put_txs", "txs": self._txs(missing)}, "ok")
