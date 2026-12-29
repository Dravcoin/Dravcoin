"""DRAVCOIN CORE: кошелёк с окном, своя копия цепи и майнинг.

    python wallet.py           настоящие правила
    python wallet.py --test    проверочный режим, блок за несколько секунд
"""
import os
import sys

if "--test" in sys.argv:
    os.environ["DRAVCOIN_TEST"] = "1"      # до импорта config; дочерние процессы получают то же
if "--second" in sys.argv:
    os.environ["DRAVCOIN_SECOND"] = "1"

import collections
import csv
import json
import multiprocessing
import shutil
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import docs
import keys
import lang
import qr
from address import decode_address
from config import (COINBASE_MATURITY, DATA_DIR, DUST_LIMIT, MAX_TX_IO, MIN_FEE_RATE, NETWORK_NAME, SECOND, SHARES_PATH,
                    TEST_MODE, VERSION)
from crypto import compact_to_target
from genesis import create_genesis, open_chain
from icons import Icons
from lang import tr
from miner import Miner, default_workers, single_instance
from net import Network
from upnp import PortOpener
from sharechain import ShareChain
from storage import Storage
from transfer import vsize
from wallet_core import View, format_amount, parse_amount

WALLETS = os.path.join(DATA_DIR, "wallets")
SETTINGS = os.path.join(DATA_DIR, "settings.json")
CORES = os.cpu_count() or 1
MIN_PASSWORD = 6


def load_settings():
    """Что было выбрано в прошлый раз: ядра, общий котёл или в одиночку, язык."""
    settings = {"workers": default_workers(), "pool": True, "lang": "ru"}
    try:
        with open(SETTINGS, encoding="utf-8") as fh:
            saved = json.load(fh)
        settings["pool"] = bool(saved.get("pool", True))
        settings["lang"] = "en" if saved.get("lang") == "en" else "ru"
        settings["workers"] = min(CORES, max(1, int(saved["workers"])))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return settings


def save_settings(**changes):
    settings = load_settings()
    settings.update(changes)
    try:
        with open(SETTINGS, "w", encoding="utf-8") as fh:
            json.dump(settings, fh)
    except OSError:
        pass            # настройка не критична


def difficulty(bits):
    return compact_to_target(0x1d00ffff) / compact_to_target(bits)


def duration(seconds):
    if seconds < 90:
        return tr("{n:.0f} сек").format(n=seconds)
    if seconds < 5400:
        return tr("{n:.0f} мин").format(n=seconds / 60)
    return tr("{n:.1f} ч").format(n=seconds / 3600)


def ago(timestamp):
    seconds = max(0, time.time() - timestamp)
    if seconds < 90:
        return tr("только что")
    if seconds < 5400:
        return tr("{n:.0f} мин назад").format(n=seconds / 60)
    if seconds < 172800:
        return tr("{n:.0f} ч назад").format(n=seconds / 3600)
    return tr("{n:.0f} дн. назад").format(n=seconds / 86400)


def number(value):
    return f"{value:,}".replace(",", " ")


class Sync:
    """Насколько мы догнали сеть. Состояния: connecting, offline, syncing, synced."""
    def __init__(self, storage, net):
        self.storage, self.net = storage, net
        self.started = time.time()
        self.samples = collections.deque()      # (когда, высота) за последние полминуты

    def read(self):
        tip = self.storage.tip()
        now = time.time()
        target = max(tip.height, self.net.best_height())
        left = target - tip.height
        self.samples.append((now, tip.height))
        while now - self.samples[0][0] > 30:
            self.samples.popleft()
        passed, done = now - self.samples[0][0], tip.height - self.samples[0][1]
        speed = done / passed if passed >= 2 and done > 0 else 0
        if not self.net.peer_count():
            state = "connecting" if now - self.started < 20 else "offline"
        elif left > 2 or (left and self.net.syncing):
            state = "syncing"
        else:
            state = "synced"
        percent = 100.0 if state == "synced" else min(99.9, tip.height * 100 / max(1, target))
        return {"state": state, "height": tip.height, "target": target, "left": left, "percent": percent,
                "speed": speed, "eta": left / speed if speed else 0, "time": tip.timestamp}


class Tip:
    """Подсказка при наведении мыши."""
    def __init__(self, widget):
        self.widget, self.text, self.window = widget, "", None
        widget.bind("<Enter>", self.show)
        widget.bind("<Leave>", self.hide)

    def show(self, _=None):
        self.hide()
        if not self.text:
            return
        self.window = tk.Toplevel(self.widget)
        self.window.wm_overrideredirect(True)
        tk.Label(self.window, text=self.text, bg="#ffffe0", relief="solid", borderwidth=1, justify="left",
                 padx=6, pady=3).pack()
        self.window.update_idletasks()
        x = self.widget.winfo_rootx() + self.widget.winfo_width() - self.window.winfo_width()
        y = self.widget.winfo_rooty() - self.window.winfo_height() - 4
        self.window.wm_geometry(f"+{max(0, x)}+{y}")

    def hide(self, _=None):
        if self.window:
            self.window.destroy()
            self.window = None


def edit_keys(root):
    """Копирование и вставка: меню по правой кнопке и Ctrl+C/V при русской раскладке."""
    menu = tk.Menu(root, tearoff=False)

    def popup(event):
        widget = event.widget
        widget.focus_set()
        menu.delete(0, "end")
        for label, name in ((tr("Вырезать"), "<<Cut>>"), (tr("Копировать"), "<<Copy>>"), (tr("Вставить"), "<<Paste>>")):
            menu.add_command(label=label, command=lambda n=name: widget.event_generate(n))
        menu.tk_popup(event.x_root, event.y_root)

    def control(event):
        # На Windows коды клавиш не зависят от раскладки; латинские буквы Tk обрабатывает сам.
        name = {86: "<<Paste>>", 67: "<<Copy>>", 88: "<<Cut>>"}.get(event.keycode)
        if os.name == "nt" and name and event.keysym.lower() not in ("v", "c", "x"):
            event.widget.event_generate(name)
            return "break"

    for cls in ("TEntry", "Entry", "Text", "TSpinbox"):
        root.bind_class(cls, "<Button-3>", popup)
        root.bind_class(cls, "<Control-KeyPress>", control, add="+")


class App:
    PAGES = (("overview", "Обзор"), ("send", "Отправить"), ("receive", "Получить"), ("history", "Транзакции"),
             ("mining", "Майнинг"))

    def __init__(self, root, storage, net, opener=None):
        self.root, self.storage = root, storage
        self.net, self.opener = net, opener
        self.shares = net.shares
        self.miner, self.found, self.error = None, 0, ""
        saved = load_settings()
        self.workers, self.pool_on = saved["workers"], saved["pool"]
        lang.LANG = saved["lang"]
        self.protected = False
        self.current = None                 # как перерисовать нынешний экран после смены языка
        self.shares_found, self.pool_shown = 0, None
        self.address = self.public = self.view = None
        self.frame = self.node_window = self.docs_window = None
        self.icons = Icons(root)
        self.sync = Sync(storage, net)
        self.state = self.sync.read()
        self.dismissed, self.spin = False, 0
        self.was_synced = self.sync_forced = False
        root.geometry("900x640")
        root.minsize(820, 580)
        root.iconphoto(True, self.icons("coin", 48))
        edit_keys(root)
        style = ttk.Style(root)
        style.configure("Big.TLabel", font=("Segoe UI", 22, "bold"))
        style.configure("Title.TLabel", font=("Segoe UI", 14, "bold"))
        style.configure("Bold.TLabel", font=("Segoe UI", 10, "bold"))
        style.configure("Warn.TLabel", foreground="#b35c00")
        style.configure("Tool.Toolbutton", padding=(10, 6))
        style.configure("Treeview", rowheight=24)
        self.banner = self.status_bar = self.separator = None
        self.build_chrome()
        root.protocol("WM_DELETE_WINDOW", self.quit)
        root.bind("<F1>", lambda _: self.show_docs())
        self.show_start()
        self.tick()

    def build_chrome(self):
        """Заголовок, полоса проверочного режима и строка состояния: всё, что есть на любом экране."""
        for widget in (self.banner, self.status_bar, self.separator):
            if widget:
                widget.destroy()
        self.root.title("DRAVCOIN CORE" + (" №2" if SECOND else "") + (tr(" — проверочный режим") if TEST_MODE else ""))
        if TEST_MODE:
            self.banner = tk.Label(self.root, text=tr("ПРОВЕРОЧНЫЙ РЕЖИМ: эти монеты ничего не стоят"), bg="#f9dca4")
            self.banner.pack(fill="x", side="top", before=self.frame) if self.frame else self.banner.pack(fill="x")
        self.build_status_bar()

    def set_language(self, code):
        if code == lang.LANG:
            return
        lang.LANG = code
        save_settings(lang=code)
        if self.frame:
            self.frame.destroy()
            self.frame = None
        for window in (self.node_window, self.docs_window):
            if window and window.winfo_exists():
                window.destroy()
        self.build_chrome()
        self.current()

    def screen(self, padding=16):
        if self.frame:
            self.frame.destroy()
        self.overlay = None
        self.frame = ttk.Frame(self.root, padding=padding)
        self.frame.pack(fill="both", expand=True)
        return self.frame

    # --- строка состояния внизу (видна и до открытия кошелька) ---
    def build_status_bar(self):
        bar = self.status_bar = ttk.Frame(self.root, padding=(8, 4))
        self.separator = ttk.Separator(self.root)
        before = {"before": self.frame} if self.frame else {}
        bar.pack(side="bottom", fill="x", **before)
        self.separator.pack(side="bottom", fill="x", **before)

        def indicator(command=None):
            label = ttk.Label(bar, cursor="hand2" if command else "")
            label.pack(side="right", padx=(6, 0))
            if command:
                label.bind("<Button-1>", lambda _: command())
            return label, Tip(label)

        self.sync_icon, self.sync_tip = indicator(self.show_sync)
        self.net_icon, self.net_tip = indicator(self.show_node)
        self.mine_icon, self.mine_tip = indicator(lambda: self.view and self.select("mining"))
        self.lock_icon, self.lock_tip = indicator()
        ttk.Label(bar, text="DRVC").pack(side="right", padx=(6, 4))
        self.status = ttk.Label(bar, anchor="w")
        self.status.pack(side="left")
        self.bar = ttk.Progressbar(bar, maximum=100, length=260, cursor="hand2")
        self.bar.bind("<Button-1>", lambda _: self.show_sync())

    def refresh_status(self):
        info = self.state = self.sync.read()
        state = info["state"]
        self.spin = (self.spin + 1) % 8
        count = self.net.peer_count()
        if state == "synced":
            text = tr("Синхронизировано  ·  блоков: {n}").format(n=number(info["height"]))
        elif state == "syncing":
            text = tr("Синхронизация: {p:.1f}%  ·  осталось {n} бл.").format(p=info["percent"], n=number(info["left"]))
        elif state == "connecting":
            text = tr("Подключение к сети…")
        else:
            text = tr("Нет связи с сетью")
        if self.view and self.view.progress() < 1:
            text += tr("  ·  читаю историю кошелька: {p:.0f}%").format(p=self.view.progress() * 100)
        self.status.configure(text=text)
        if state == "synced":
            self.bar.pack_forget()
        else:
            self.bar.pack(side="left", padx=10)
            self.bar.configure(value=info["percent"] if state == "syncing" else 0)
        icon = "synced" if state == "synced" else "offline" if state == "offline" else f"sync{self.spin}"
        self.sync_icon.configure(image=self.icons(icon, 18))
        self.sync_tip.text = tr("{text}\nПоследний блок: {ago}").format(text=text, ago=ago(info["time"]))
        bars = 0 if not count else 1 if count < 2 else 2 if count < 4 else 3 if count < 8 else 4
        self.net_icon.configure(image=self.icons(f"net{bars}", 18))
        self.net_tip.text = tr("Подключено нод: {n}. Нажмите, чтобы посмотреть.").format(n=count)
        mining = self.miner and self.miner.is_alive()
        self.mine_icon.configure(image=self.icons("mining", 18) if mining else "")
        self.mine_tip.text = tr("Майнинг включён") if mining else ""
        self.lock_icon.configure(image=self.icons("lock" if self.protected else "unlock", 18) if self.view else "")
        self.lock_tip.text = "" if not self.view else tr("Кошелёк зашифрован паролем") if self.protected \
            else tr("Кошелёк без пароля")

    # --- ход синхронизации ---
    def build_overlay(self, parent):
        self.overlay = ttk.Frame(parent, padding=24, relief="solid", borderwidth=1)
        head = ttk.Frame(self.overlay)
        head.pack(fill="x")
        ttk.Label(head, image=self.icons("coin", 48)).pack(side="left")
        self.sync_title = ttk.Label(head, style="Title.TLabel")
        self.sync_title.pack(side="left", padx=12)
        ttk.Label(self.overlay, style="Warn.TLabel", wraplength=640, justify="left",
                  text=tr("Пока она не закончится, баланс и список переводов могут быть неполными, а только что "
                       "присланные вам монеты могут ещё не появиться.")).pack(anchor="w", pady=(14, 14))
        grid = ttk.Frame(self.overlay)
        grid.pack(anchor="w")
        self.sync_values = {}
        rows = (("left", tr("Осталось блоков")), ("have", tr("Уже скачано")), ("last", tr("Последний ваш блок")),
                ("percent", tr("Выполнено")), ("speed", tr("Скорость")), ("eta", tr("Осталось времени")))
        for row, (key, title) in enumerate(rows):
            ttk.Label(grid, text=title, style="Bold.TLabel").grid(row=row, column=0, sticky="w", pady=3)
            self.sync_values[key] = ttk.Label(grid)
            self.sync_values[key].grid(row=row, column=1, sticky="w", padx=20)
        self.sync_bar = ttk.Progressbar(self.overlay, maximum=100)
        self.sync_bar.pack(fill="x", pady=(18, 6))
        ttk.Button(self.overlay, text=tr("Скрыть"), command=self.hide_sync).pack(anchor="e")

    def show_sync(self):
        if not self.overlay:
            return
        self.dismissed = False
        self.sync_forced = True
        self.refresh_overlay()

    def hide_sync(self):
        self.dismissed, self.sync_forced = True, False
        self.overlay.place_forget()

    def refresh_overlay(self):
        if not self.overlay:
            return
        info, state = self.state, self.state["state"]
        if state == "synced":
            self.was_synced = True
            if not self.sync_forced:
                self.dismissed = False
        # Сам экран всплывает при запуске и при большом отставании; мелкие перебои видны в строке внизу.
        behind = state != "synced" and (not self.was_synced or (state == "syncing" and info["left"] > 20))
        if not (self.sync_forced or (behind and not self.dismissed)):
            self.overlay.place_forget()
            return
        known = state in ("syncing", "synced")
        if state == "synced":
            eta, speed = tr("готово"), "—"
        elif state == "syncing":
            speed = tr("{n:.0f} блоков в секунду").format(n=info["speed"]) if info["speed"] else tr("измеряется")
            eta = duration(info["eta"]) if info["eta"] else tr("измеряется")
        else:
            eta = speed = "—"
        values = {"left": number(info["left"]) if known else
                  (tr("узнаём…") if state == "connecting" else tr("неизвестно: нет связи с сетью")),
                  "have": f"{number(info['height'])}" + (tr(" из {n}").format(n=number(info["target"])) if known else ""),
                  "last": time.strftime("%d.%m.%Y %H:%M", time.localtime(info["time"])) + f"  ({ago(info['time'])})",
                  "percent": f"{info['percent']:.1f}%" if known else "—", "speed": speed, "eta": eta}
        self.sync_title.configure(text={"synced": tr("Синхронизация завершена"), "syncing": tr("Идёт синхронизация с сетью"),
                                        "connecting": tr("Подключение к сети…"), "offline": tr("Нет связи с сетью")}[state])
        for key, value in values.items():
            self.sync_values[key].configure(text=value)
        self.sync_bar.configure(value=info["percent"] if known else 0)
        self.overlay.place(relx=0.5, rely=0.5, anchor="center", relwidth=0.94, relheight=0.94)
        self.overlay.lift()

    # --- вход ---
    def show_start(self):
        self.stop_mining()
        self.current = self.show_start
        self.address = self.public = self.view = None
        self.protected = False
        self.root.configure(menu=self.build_menu())
        frame = self.screen()
        ttk.Label(frame, image=self.icons("coin", 64)).pack(pady=(6, 0))
        ttk.Label(frame, text="DRAVCOIN CORE", style="Big.TLabel").pack(pady=(4, 10))
        wallets = keys.list_wallets(WALLETS)
        if wallets:
            box = ttk.LabelFrame(frame, text=tr("Открыть кошелёк"), padding=10)
            box.pack(fill="x", pady=6)
            choice = tk.StringVar(value=wallets[0])
            ttk.Combobox(box, textvariable=choice, values=wallets, state="readonly", width=48).pack()
            ttk.Label(box, text=tr("Пароль (если установлен)")).pack(pady=(6, 0))
            password = ttk.Entry(box, show="•", width=30)
            password.pack()
            password.focus_set()

            def enter(_=None):
                try:
                    phrase = keys.open_wallet(WALLETS, choice.get(), password.get())
                except (OSError, ValueError, KeyError) as exc:
                    messagebox.showerror(tr("Не открыт"), lang.error(exc))
                    return
                self.open(phrase)

            password.bind("<Return>", enter)
            ttk.Button(box, text=tr("Открыть"), command=enter).pack(pady=(8, 0))
        ttk.Button(frame, text=tr("Создать новый кошелёк"), command=lambda: self.show_new(keys.new_phrase())).pack(pady=(16, 4))
        ttk.Button(frame, text=tr("Восстановить по 12 словам"), command=self.show_restore).pack(pady=4)

    def password_fields(self, frame):
        ttk.Label(frame, text=tr("Пароль для этого компьютера — по желанию, не короче 6 знаков")).pack(pady=(10, 2))
        first = ttk.Entry(frame, show="•", width=30)
        first.pack()
        ttk.Label(frame, text=tr("Повторите пароль")).pack(pady=(6, 2))
        second = ttk.Entry(frame, show="•", width=30)
        second.pack()
        return lambda: self.check_password(first.get(), second.get())

    def check_password(self, first, second):
        """Пароль или пустая строка («без пароля», после согласия). None — человек передумал."""
        if first != second:
            raise ValueError("Пароли не совпадают")
        if first and len(first) < MIN_PASSWORD:
            raise ValueError("Пароль короче 6 знаков")
        if not first and not messagebox.askyesno(tr("Кошелёк без пароля"), tr("Без пароля любой, кто сядет за этот компьютер "
                                                 "или скопирует файл кошелька, сможет забрать монеты.\n\n"
                                                 "Продолжить без пароля?")):
            return None
        return first

    def save(self, phrase, password):
        try:
            secret_phrase = keys.normalize(phrase)
            chosen = password()
            if chosen is None:
                return
            keys.save_wallet(WALLETS, secret_phrase, chosen)
        except (OSError, ValueError) as exc:
            messagebox.showerror(tr("Не получилось"), lang.error(exc))
            return
        self.open(secret_phrase)

    def show_new(self, phrase):
        self.current = lambda: self.show_new(phrase)
        frame = self.screen()
        ttk.Label(frame, text=tr("Запишите эти 12 слов на бумагу по порядку"), style="Title.TLabel").pack()
        ttk.Label(frame, text=tr("Только по ним можно вернуть монеты. Никому их не показывайте.")).pack(pady=4)
        grid = ttk.Frame(frame)
        grid.pack(pady=8)
        for i, word in enumerate(phrase.split()):
            ttk.Label(grid, text=f"{i + 1}. {word}", width=16, font=("Consolas", 12)).grid(row=i % 4, column=i // 4, sticky="w")
        password = self.password_fields(frame)
        ttk.Button(frame, text=tr("Слова записаны, создать"), command=lambda: self.save(phrase, password)).pack(pady=(12, 4))
        ttk.Button(frame, text=tr("Назад"), command=self.show_start).pack()

    def show_restore(self):
        self.current = self.show_restore
        frame = self.screen()
        ttk.Label(frame, text=tr("Введите 12 слов через пробел"), style="Title.TLabel").pack()
        words = tk.Text(frame, height=3, width=60, wrap="word", font=("Consolas", 12))
        words.pack(pady=8)
        words.focus_set()
        password = self.password_fields(frame)
        ttk.Button(frame, text=tr("Восстановить"),
                   command=lambda: self.save(words.get("1.0", "end"), password)).pack(pady=(12, 4))
        ttk.Button(frame, text=tr("Назад"), command=self.show_start).pack()

    # --- меню ---
    def build_menu(self):
        menu = tk.Menu(self.root)

        def add(title, items):
            sub = tk.Menu(menu, tearoff=False)
            for item in items:
                if item is None:
                    sub.add_separator()
                else:
                    sub.add_command(label=item[0], command=item[1])
            menu.add_cascade(label=title, menu=sub)

        opened = self.address is not None
        files = [(tr("Другой кошелёк…"), self.show_start), (tr("Резервная копия кошелька…"), self.backup), None] if opened else []
        add(tr("Файл"), files + [(tr("Выход"), self.quit)])
        settings = tk.Menu(menu, tearoff=False)
        if opened:
            settings.add_command(label=tr("Сменить пароль…") if self.protected else tr("Установить пароль…"),
                                 command=self.change_password)
            settings.add_command(label=tr("Показать 12 слов…"), command=self.show_words)
            settings.add_separator()
        languages = tk.Menu(settings, tearoff=False)
        self.lang_var = tk.StringVar(value=lang.LANG)
        for code, title in (("ru", tr("Русский")), ("en", "English")):
            languages.add_radiobutton(label=title, value=code, variable=self.lang_var,
                                      command=lambda c=code: self.set_language(c))
        settings.add_cascade(label=tr("Язык / Language"), menu=languages)
        menu.add_cascade(label=tr("Настройки"), menu=settings)
        add(tr("Окно"), [(tr("Узел и сеть"), self.show_node)] + ([(tr("Ход синхронизации"), self.show_sync)] if opened else []))
        add(tr("Справка"), [(tr("Документация  (F1)"), self.show_docs), (tr("О программе"), self.about)])
        return menu

    def show_docs(self):
        if self.docs_window and self.docs_window.winfo_exists():
            self.docs_window.lift()
            return
        self.docs_window = docs.window(self.root, lang.LANG)

    def about(self):
        window = tk.Toplevel(self.root)
        window.title(tr("О программе"))
        window.transient(self.root)
        window.resizable(False, False)
        ttk.Label(window, image=self.icons("coin", 64), padding=(0, 14, 0, 4)).pack()
        ttk.Label(window, text="DRAVCOIN CORE", style="Title.TLabel").pack()
        ttk.Label(window, justify="center", padding=14,
                  text=tr("Версия {v}  ·  сеть {net}\nВаша нода хранит всю цепь и сама проверяет каждый блок.\n\n{dir}")
                  .format(v=VERSION, net=NETWORK_NAME, dir=DATA_DIR)).pack()
        line = ttk.Frame(window, padding=(0, 0, 0, 14))
        line.pack()
        ttk.Button(line, text=tr("Документация"), command=lambda: (window.destroy(), self.show_docs())).pack(side="left", padx=4)
        ttk.Button(line, text=tr("Закрыть"), command=window.destroy).pack(side="left", padx=4)

    def change_password(self):
        window = tk.Toplevel(self.root)
        window.title(tr("Сменить пароль") if self.protected else tr("Установить пароль"))
        window.transient(self.root)
        frame = ttk.Frame(window, padding=16)
        frame.pack()
        fields = []
        titles = ([tr("Нынешний пароль")] if self.protected else []) + [tr("Новый пароль (не короче 6 знаков)"), tr("Повторите новый пароль")]
        for title in titles:
            ttk.Label(frame, text=tr(title)).pack(anchor="w", pady=(6, 2))
            fields.append(ttk.Entry(frame, show="•", width=34))
            fields[-1].pack()
        if self.protected:
            ttk.Label(frame, text=tr("Оставьте новый пароль пустым, чтобы убрать пароль.")).pack(anchor="w", pady=(8, 0))

        def done(_=None):
            try:
                if not self.protected and not fields[0].get():
                    raise ValueError("Введите новый пароль")
                phrase = keys.open_wallet(WALLETS, self.address, fields[0].get() if self.protected else "")
                new = self.check_password(fields[-2].get(), fields[-1].get())
                if new is None:
                    return
                keys.save_wallet(WALLETS, phrase, new)
            except (OSError, ValueError, KeyError) as exc:
                messagebox.showerror(tr("Не получилось"), lang.error(exc), parent=window)
                return
            window.destroy()
            self.protected = bool(new)
            self.root.configure(menu=self.build_menu())
            messagebox.showinfo(tr("Готово"), tr("Пароль сохранён. Старые резервные копии открываются только прежним паролем, "
                                          "поэтому сделайте новую копию.") if new else
                                          tr("Пароль убран. Монеты теперь защищает только доступ к этому компьютеру."))

        window.bind("<Return>", done)
        ttk.Button(frame, text=tr("Сохранить"), command=done).pack(pady=(14, 0))
        fields[0].focus_set()
        window.wait_visibility()
        window.grab_set()
        return window

    def unlock(self):
        """12 слов кошелька; пароль спрашивается, только если он есть. None — отмена."""
        password = ""
        if self.protected:
            password = self.ask_password()
            if password is None:
                return None
        try:
            return keys.open_wallet(WALLETS, self.address, password)
        except (OSError, KeyError):
            raise ValueError("Файл кошелька не читается")

    def backup(self):
        path = filedialog.asksaveasfilename(title=tr("Куда сохранить копию"), defaultextension=".json",
                                            initialfile=f"dravcoin-{self.address[:12]}.json")
        if not path:
            return
        try:
            shutil.copyfile(os.path.join(WALLETS, self.address + ".json"), path)
        except OSError as exc:
            messagebox.showerror(tr("Не получилось"), lang.error(exc))
            return
        text = tr("Это файл с вашими 12 словами, зашифрованными паролем кошелька. Без пароля он бесполезен.") \
            if self.protected else tr("У кошелька нет пароля: кто получит этот файл, получит и монеты. Храните его надёжно.")
        messagebox.showinfo(tr("Копия сохранена"), text + tr("\n\nЧтобы вернуть кошелёк, положите файл в папку\n{dir}\n"
                                                        "и назовите его {name}").format(dir=WALLETS, name=self.address + ".json"))

    # --- кошелёк ---
    def open(self, phrase):
        _, self.public, self.address = keys.account(phrase)
        try:
            keys.open_wallet(WALLETS, self.address, "")
            self.protected = False
        except (OSError, ValueError, KeyError):
            self.protected = True
        self.view = View(self.storage, self.address)
        self.found, self.error, self.shown = 0, "", None
        self.shares_found, self.pool_shown = 0, None
        self.dismissed = self.sync_forced = False
        self.was_synced = False
        self.build_main()

    def build_main(self, page="overview"):
        """Главное окно открытого кошелька (строится заново и при смене языка)."""
        self.current = lambda: self.build_main(self.page.get())
        self.shown = self.pool_shown = None
        self.root.configure(menu=self.build_menu())
        frame = self.screen(padding=0)

        toolbar = ttk.Frame(frame, padding=(8, 6))
        toolbar.pack(fill="x")
        self.page = tk.StringVar(value=page)
        for name, title in self.PAGES:
            ttk.Radiobutton(toolbar, text=tr(title), image=self.icons(name, 20), compound="left", value=name,
                            variable=self.page, style="Tool.Toolbutton",
                            command=lambda n=name: self.select(n)).pack(side="left", padx=2)
        ttk.Separator(frame).pack(fill="x")
        body = ttk.Frame(frame)
        body.pack(fill="both", expand=True)
        self.pages = {name: ttk.Frame(body, padding=14) for name, _ in self.PAGES}
        self.build_overview(self.pages["overview"])
        self.build_send(self.pages["send"])
        self.build_receive(self.pages["receive"])
        self.build_history(self.pages["history"])
        self.build_mining(self.pages["mining"])
        self.build_overlay(body)
        self.select(page)
        if self.miner:
            self.mine_button.configure(text=tr("Остановить майнинг"))
        self.refresh()

    def select(self, name):
        self.page.set(name)
        for key, page in self.pages.items():
            if key == name:
                page.pack(fill="both", expand=True)
            else:
                page.pack_forget()

    def table_with_scroll(self, parent, columns, **options):
        box = ttk.Frame(parent)
        box.pack(fill="both", expand=True)
        table = ttk.Treeview(box, columns=[c[0] for c in columns], **options)
        for name, title, width, anchor in columns:
            table.heading(name, text=title, anchor=anchor)
            table.column(name, width=width, anchor=anchor, stretch=name == "peer")
        scroll = ttk.Scrollbar(box, command=table.yview)
        table.configure(yscrollcommand=scroll.set)
        table.pack(side="left", fill="both", expand=True)
        scroll.pack(side="left", fill="y")
        return table

    def build_overview(self, page):
        left = ttk.LabelFrame(page, text=tr("Баланс"), padding=12)
        left.pack(side="left", fill="y")
        self.balances = {}
        for row, (key, title) in enumerate((("free", tr("Доступно")), ("immature", tr("Созревает (майнинг)")),
                                            ("sending", tr("Отправляется")), ("total", tr("Всего")))):
            if key == "total":
                ttk.Separator(left).grid(row=row, column=0, columnspan=2, sticky="ew", pady=6)
                row += 1
            ttk.Label(left, text=title).grid(row=row, column=0, sticky="w", pady=3)
            self.balances[key] = ttk.Label(left, style="Bold.TLabel")
            self.balances[key].grid(row=row, column=1, sticky="e", padx=(16, 0))
        self.balance_note = ttk.Label(left, style="Warn.TLabel", wraplength=230)
        self.balance_note.grid(row=6, column=0, columnspan=2, sticky="w", pady=(12, 0))
        right = ttk.LabelFrame(page, text=tr("Последние транзакции"), padding=8)
        right.pack(side="left", fill="both", expand=True, padx=(12, 0))
        self.recent_table = ttk.Treeview(right, columns=("amount",), height=8)
        self.recent_table.heading("#0", text=tr("Транзакция"), anchor="w")
        self.recent_table.heading("amount", text="DRVC", anchor="e")
        self.recent_table.column("#0", width=300)
        self.recent_table.column("amount", width=140, anchor="e", stretch=False)
        self.recent_table.pack(fill="both", expand=True)
        self.recent_table.bind("<Double-1>", lambda e: self.details(self.recent_table))

    def build_send(self, page):
        form = ttk.Frame(page)
        form.pack(anchor="nw", fill="x")
        ttk.Label(form, text=tr("Кому (адрес)")).grid(row=0, column=0, sticky="w", pady=6)
        self.to = ttk.Entry(form, width=50, font=("Consolas", 11))
        self.to.grid(row=0, column=1, columnspan=2, sticky="w", padx=10)
        ttk.Button(form, text=tr("Вставить"), command=self.paste_to).grid(row=0, column=3)
        ttk.Label(form, text=tr("Сумма, DRVC")).grid(row=1, column=0, sticky="w", pady=6)
        self.amount = ttk.Entry(form, width=24)
        self.amount.grid(row=1, column=1, sticky="w", padx=10)
        ttk.Button(form, text=tr("Всё доступное"), command=self.send_all).grid(row=1, column=2, sticky="w")
        ttk.Label(form, text=tr("Комиссия, сатоши за байт")).grid(row=2, column=0, sticky="w", pady=6)
        self.rate = ttk.Entry(form, width=8)
        self.rate.insert(0, "1")
        self.rate.grid(row=2, column=1, sticky="w", padx=10)
        self.available = ttk.Label(form, style="Bold.TLabel")
        self.available.grid(row=3, column=1, columnspan=2, sticky="w", padx=10, pady=(10, 0))
        buttons = ttk.Frame(page)
        buttons.pack(anchor="w", pady=(18, 0))
        ttk.Button(buttons, text=tr("Отправить"), image=self.icons("send", 16), compound="left",
                   command=self.send).pack(side="left")
        # появляется, только когда монет больше, чем входит в один перевод (см. refresh)
        self.merge_button = ttk.Button(buttons, text=tr("Объединить мелкие монеты"), image=self.icons("merge", 16),
                                       compound="left", command=self.merge)
        ttk.Label(page, text=tr("Перевод подтверждается, когда попадает в найденный блок. Отменить его нельзя."),
                  wraplength=640, justify="left").pack(anchor="w", pady=(10, 0))
        self.coin_count = ttk.Label(page, wraplength=640, justify="left")
        self.coin_count.pack(anchor="w", pady=(14, 0))

    def build_receive(self, page):
        ttk.Label(page, text=tr("Ваш адрес для получения монет"), style="Title.TLabel").pack(anchor="w")
        line = ttk.Frame(page)
        line.pack(fill="x", pady=(10, 0))
        entry = ttk.Entry(line, font=("Consolas", 12))
        entry.insert(0, self.address)
        entry.configure(state="readonly")
        entry.pack(side="left", fill="x", expand=True)
        ttk.Button(line, text=tr("Скопировать"), command=self.copy_address).pack(side="left", padx=(8, 0))
        grid = qr.matrix(self.address)
        cell, border = 7, 4
        size = (len(grid) + 2 * border) * cell
        canvas = tk.Canvas(page, width=size, height=size, bg="white", highlightthickness=0)
        canvas.pack(pady=18)
        for r, row in enumerate(grid):
            for c, black in enumerate(row):
                if black:
                    x, y = (c + border) * cell, (r + border) * cell
                    canvas.create_rectangle(x, y, x + cell, y + cell, fill="black", width=0)
        ttk.Label(page, text=tr("Отправитель может скопировать адрес или считать этот QR-код телефоном.")).pack()

    def build_history(self, page):
        line = ttk.Frame(page)
        line.pack(fill="x", pady=(0, 8))
        self.filter = tk.StringVar(value=tr("Все"))
        box = ttk.Combobox(line, textvariable=self.filter, state="readonly", width=14,
                           values=(tr("Все"), tr("Получено"), tr("Отправлено"), tr("Объединение"), tr("Майнинг")))
        box.pack(side="left")
        ttk.Label(line, text=tr("Поиск по адресу:")).pack(side="left", padx=(12, 4))
        self.search = tk.StringVar()
        ttk.Entry(line, textvariable=self.search, width=34).pack(side="left")
        ttk.Button(line, text=tr("Экспорт в CSV…"), command=self.export).pack(side="right")
        self.filter.trace_add("write", lambda *_: self.refresh())
        self.search.trace_add("write", lambda *_: self.refresh())
        self.table = self.table_with_scroll(page, (("when", tr("Когда"), 130, "w"), ("kind", tr("Тип"), 120, "w"),
                                                   ("peer", tr("Кому / от кого"), 320, "w"),
                                                   ("amount", tr("Сумма, DRVC"), 140, "e")))
        self.table.column("#0", width=40, stretch=False)
        self.table.bind("<Double-1>", lambda e: self.details(self.table))
        ttk.Label(page, text=tr("Двойной щелчок по строке — подробности.")).pack(anchor="w", pady=(6, 0))

    def build_mining(self, mining):
        self.mine_button = ttk.Button(mining, text=tr("Начать майнинг"), command=self.toggle_mining)
        self.mine_button.pack(anchor="w")
        ttk.Label(mining, text=tr("Мощность майнинга")).pack(anchor="w", pady=(14, 0))
        self.power_text = ttk.Label(mining)
        self.power = tk.Scale(mining, from_=1, to=max(CORES, 2), orient="horizontal", resolution=1, length=360,
                              showvalue=False, command=self.show_power)
        self.power.set(self.workers)
        self.power.pack(anchor="w")
        self.power_text.pack(anchor="w")
        # применяется, когда ползунок отпустили, а не на каждом шаге
        for event in ("<ButtonRelease-1>", "<KeyRelease>"):
            self.power.bind(event, self.apply_power)
        self.show_power()
        self.pool_var = tk.BooleanVar(value=self.pool_on)
        ttk.Checkbutton(mining, text=tr("Общий котёл: награда делится по долям всех участников"), variable=self.pool_var,
                        command=self.switch_pool).pack(anchor="w", pady=(10, 0))
        self.mine_info = ttk.Label(mining, justify="left", font=("Segoe UI", 11))
        self.mine_info.pack(anchor="w", pady=(12, 0))


    # --- окно «Узел и сеть» ---
    def show_node(self):
        if self.node_window and self.node_window.winfo_exists():
            self.node_window.lift()
            return
        window = self.node_window = tk.Toplevel(self.root)
        window.title(tr("Узел и сеть"))
        window.geometry("640x430")
        frame = ttk.Frame(window, padding=12)
        frame.pack(fill="both", expand=True)
        self.net_info = ttk.Label(frame, justify="left")
        self.net_info.pack(anchor="w")
        self.peer_table = ttk.Treeview(frame, columns=("host", "way", "height"), show="headings", height=10)
        for name, title, width in (("host", tr("Нода"), 300), ("way", tr("Соединение"), 160), ("height", tr("Высота цепи"), 110)):
            self.peer_table.heading(name, text=title)
            self.peer_table.column(name, width=width)
        self.peer_table.pack(fill="both", expand=True, pady=8)
        line = ttk.Frame(frame)
        line.pack(fill="x")
        ttk.Label(line, text=tr("Добавить ноду (адрес):")).pack(side="left")
        self.node_entry = ttk.Entry(line, width=30)
        self.node_entry.pack(side="left", padx=8)
        ttk.Button(line, text=tr("Подключиться"), command=self.add_node).pack(side="left")
        self.shown_peers = None
        self.refresh_network()

    def add_node(self):
        try:
            self.net.add_node(self.node_entry.get())
        except ValueError:
            messagebox.showerror(tr("Не получилось"), tr("Введите адрес ноды, например node.dom-worka.top"))
            return
        self.node_entry.delete(0, "end")

    def refresh_network(self):
        if not (self.node_window and self.node_window.winfo_exists()):
            return
        peers = self.net.peers()
        rows = [(p["host"], tr("в обе стороны" if p["out"] and p["in"] else "мы к ней" if p["out"] else "она к нам"),
                 p["height"]) for p in peers]
        if rows != self.shown_peers:
            self.shown_peers = rows
            self.peer_table.delete(*self.peer_table.get_children())
            for row in rows:
                self.peer_table.insert("", "end", values=row)
        if not self.net.listening:
            incoming = "входящие подключения выключены (порт занят)"
        elif self.net.reached:
            incoming = "к вам можно подключиться из интернета"
        elif self.opener and self.opener.result:
            incoming = "роутер открыл порт, ждём первого входящего подключения"
        elif self.opener and self.opener.result is None:
            incoming = "пробуем открыть порт на роутере"
        else:
            incoming = "из интернета к вам пока не подключались (для работы это не нужно)"
        tip = self.storage.tip()
        self.net_info.configure(text=tr("Сеть: {net}  ·  блоков: {blocks}  ·  последний: {last}\n"
                                        "Сложность: {diff}  ·  переводов в очереди: {queue}\n"
                                        "Подключено нод: {peers}  ·  известно адресов: {known}\n"
                                        "Ваш порт {port}: {incoming}").format(
            net=NETWORK_NAME, blocks=number(tip.height), last=ago(tip.timestamp), diff=f"{difficulty(tip.bits):.6g}",
            queue=self.storage.mempool_count(), peers=self.net.peer_count(), known=len(self.net.known),
            port=self.net.port, incoming=tr(incoming)))

    def copy_address(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.address)

    def paste_to(self):
        try:
            text = self.root.clipboard_get().strip()
        except tk.TclError:
            return
        self.to.delete(0, "end")
        self.to.insert(0, text[:80])

    def send_all(self):
        coins = self.view.coins()[0][:100]
        rate = self.rate.get().strip()
        rest = sum(c["amount"] for c in coins) - vsize(len(coins), 1) * (int(rate) if rate.isdigit() else 1)
        self.amount.delete(0, "end")
        if coins and rest > 0:
            self.amount.insert(0, format_amount(rest))

    def ask_password(self):
        window = tk.Toplevel(self.root)
        window.title(tr("Пароль"))
        window.transient(self.root)
        ttk.Label(window, text=tr("Пароль кошелька"), padding=8).pack()
        entry = ttk.Entry(window, show="•", width=30)
        entry.pack(padx=20)
        entry.focus_set()
        result = []

        def done(_=None):
            result.append(entry.get())
            window.destroy()

        entry.bind("<Return>", done)
        ttk.Button(window, text=tr("ОК"), command=done).pack(pady=10)
        window.wait_visibility()
        window.grab_set()
        self.root.wait_window(window)
        return result[0] if result else None

    def show_words(self):
        try:
            phrase = self.unlock()
        except ValueError as exc:
            messagebox.showerror(tr("Не получилось"), lang.error(exc))
            return
        if phrase:
            messagebox.showinfo(tr("12 слов — никому не показывайте"),
                                "\n".join(f"{i + 1}. {w}" for i, w in enumerate(phrase.split())))

    def send(self):
        try:
            to = self.to.get().strip()
            try:
                decode_address(to)
            except ValueError:
                raise ValueError("Неверный адрес получателя")
            if to == self.address:
                raise ValueError("Это ваш собственный адрес: отправить самому себе нельзя")
            amount = parse_amount(self.amount.get())
            if not self.rate.get().strip().isdigit():
                raise ValueError("Комиссия должна быть целым числом")
            plan = self.view.plan(amount, int(self.rate.get()))
            text = tr("Получатель: {to}\nСумма: {amount} DRVC\nКомиссия: {fee} DRVC\nВсего спишется: {total} DRVC\n\n"
                      "Отправить?").format(to=to, amount=format_amount(amount), fee=format_amount(plan["fee"]),
                                           total=format_amount(amount + plan["fee"]))
            if not self.confirm(tr("Проверьте перевод"), text) or not self.sign_and_send(to, amount, plan):
                return
        except ValueError as exc:
            messagebox.showerror(tr("Не отправлено"), lang.error(exc))
            return
        self.to.delete(0, "end")
        self.amount.delete(0, "end")
        self.sent()

    def merge(self):
        """Много мелких монет — в одну крупную. Единственный перевод самому себе."""
        try:
            coins = sorted(self.view.coins()[0], key=lambda c: c["amount"])[:MAX_TX_IO]
            if len(coins) < 2:
                raise ValueError("Объединять нечего: свободных монет меньше двух")
            rate = self.rate.get().strip()
            if not rate.isdigit() or not MIN_FEE_RATE <= int(rate) <= 1000:
                raise ValueError("Комиссия: от 1 до 1000 сатоши за байт")
            fee = vsize(len(coins), 1) * int(rate)
            rest = sum(c["amount"] for c in coins) - fee
            if rest < DUST_LIMIT:
                raise ValueError("Эти монеты меньше комиссии за их объединение")
            text = tr("Объединить мелкие монеты ({n} шт.) в одну на {amount} DRVC?\nКомиссия: {fee} DRVC\n\n"
                      "Пока перевод ждёт блока, эти монеты будут недоступны.").format(
                          n=len(coins), amount=format_amount(rest), fee=format_amount(fee))
            if not self.confirm(tr("Объединение монет"), text) or \
                    not self.sign_and_send(self.address, rest, {"coins": coins, "fee": fee, "change": 0}):
                return
        except ValueError as exc:
            messagebox.showerror(tr("Не отправлено"), lang.error(exc))
            return
        self.sent()

    def confirm(self, title, text):
        if self.state["state"] != "synced":
            text = tr("Внимание: синхронизация не закончена, перевод может уйти не сразу.\n\n") + text
        return messagebox.askyesno(title, text)

    def sign_and_send(self, to, amount, plan):
        phrase = self.unlock()
        if phrase is None:
            return False
        self.view.send(keys.private_key(phrase), self.public, to, amount, plan)
        self.net.poke()
        return True

    def sent(self):
        if self.miner:
            self.miner.dirty.set()
        messagebox.showinfo(tr("Принято"), tr("Перевод ждёт блока. Он подтвердится, когда блок будет найден."))
        self.shown = None
        self.refresh()

    # --- транзакции ---
    def rows(self):
        """Переводы кошелька, новые сверху: ждущие блока, затем записанные в цепь."""
        height = self.storage.tip().height
        result = []
        for item in self.view.pending():
            kind = self.kind(item)[0]
            result.append(dict(item, kind=kind, icon="pending", when="ждёт блока", height=None, confirmations=0))
        for item in self.view.operations(limit=3000):
            confirmations = height - item["height"] + 1
            if item["coinbase"]:
                kind = "Майнинг"
                icon = "immature" if confirmations < COINBASE_MATURITY else "mined"
            else:
                kind, icon = self.kind(item)
            result.append(dict(item, kind=kind, icon=icon, confirmations=confirmations,
                               when=time.strftime("%d.%m %H:%M", time.localtime(item["time"]))))
        return result

    def kind(self, item):
        if item["delta"] <= 0 and item["peer"] in ("", self.address):
            return "Объединение", "merge"
        return ("Отправлено", "send") if item["delta"] < 0 else ("Получено", "receive")

    def filtered(self, rows):
        kind, text = self.filter.get(), self.search.get().strip().lower()
        return [r for r in rows if (kind == tr("Все") or tr(r["kind"]) == kind) and text in r["peer"].lower()]

    def fill_tables(self, rows):
        self.table.configure(show="tree headings")
        self.row_data = {}
        for table, items in ((self.table, self.filtered(rows)[:1000]), (self.recent_table, rows[:8])):
            chosen = table.selection()
            table.delete(*table.get_children())
            for item in items:
                key = item["txid"] + item["kind"]
                self.row_data[key] = item
                amount = ("+" if item["delta"] > 0 else "") + format_amount(item["delta"])
                image = self.icons(item["icon"], 16)
                if table is self.table:
                    table.insert("", "end", iid=key, image=image,
                                 values=(tr(item["when"]), tr(item["kind"]), item["peer"], amount))
                else:
                    table.insert("", "end", iid=key, image=image, text=f" {tr(item['when'])}  ·  {tr(item['kind'])}",
                                 values=(amount,))
            table.selection_set([k for k in chosen if table.exists(k)])

    def details(self, table):
        selected = table.selection()
        item = selected and self.row_data.get(selected[0])
        if not item:
            return
        window = tk.Toplevel(self.root)
        window.title(tr("Подробности транзакции"))
        window.transient(self.root)
        text = tk.Text(window, width=84, height=12, font=("Consolas", 10), padx=10, pady=10, borderwidth=0)
        text.pack()
        def row(title, value):
            return f"{tr(title) + ':':<18}{value}"

        lines = [row("Тип", tr(item["kind"])), row("Сумма", f"{format_amount(item['delta'])} DRVC")]
        if item["height"] is None:
            lines.append(row("Состояние", tr("ждёт блока")))
        else:
            block = self.storage.get_block(item["height"])
            lines += [row("Время", time.strftime('%d.%m.%Y %H:%M:%S', time.localtime(item['time']))),
                      row("Подтверждений", item['confirmations']), row("Номер блока", item['height']),
                      row("Хеш блока", block.hash)]
            if item["coinbase"] and item["confirmations"] < COINBASE_MATURITY:
                lines.append(tr("Можно потратить через {n} блоков").format(n=COINBASE_MATURITY - item["confirmations"]))
        if item["peer"] and item["kind"] != "Объединение":
            lines.append(row("Кому / от кого", item["peer"]))
        lines.append(row("Номер перевода", item["txid"]))
        text.insert("1.0", "\n".join(lines))
        text.configure(state="disabled")
        ttk.Button(window, text=tr("Закрыть"), command=window.destroy).pack(pady=(0, 10))

    def export(self):
        path = filedialog.asksaveasfilename(title=tr("Сохранить транзакции"), defaultextension=".csv",
                                            initialfile="dravcoin-transactions.csv")
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as fh:     # так русский открывается в Excel
                out = csv.writer(fh, delimiter=";")
                out.writerow([tr(t) for t in ("Когда", "Тип", "Адрес", "Сумма DRVC", "Подтверждений", "Номер перевода")])
                for r in self.filtered(self.rows()):
                    out.writerow([tr(r["when"]), tr(r["kind"]), r["peer"], format_amount(r["delta"]), r["confirmations"], r["txid"]])
        except OSError as exc:
            messagebox.showerror(tr("Не получилось"), str(exc))

    # --- майнинг ---
    def on_block(self, block):          # вызывается из потока майнинга: окно здесь не трогаем
        self.found += 1
        self.net.poke()                 # сразу разослать найденный блок

    def on_error(self, text):
        self.error = text

    def toggle_mining(self):
        if self.miner:
            self.stop_mining()
        else:
            self.error = ""
            self.start_miner()
        self.refresh()

    def start_miner(self):
        self.miner = Miner(self.storage, self.address, on_block=self.on_block, on_error=self.on_error,
                           workers=self.workers, ready=lambda: not self.net.behind(),
                           shares=self.shares if self.pool_on else None, on_share=self.on_share)
        self.miner.start()

    def switch_pool(self):
        self.pool_on = bool(self.pool_var.get())
        save_settings(pool=self.pool_on)
        if self.miner:
            self.stop_mining()
            self.start_miner()
        self.refresh()

    def on_share(self, share):          # из потока майнинга
        self.shares_found += 1
        self.net.poke()

    def show_power(self, _=None):
        count = min(CORES, int(self.power.get()))
        self.power_text.configure(text=tr("{n} из {total} ядер ({p}%)").format(n=count, total=CORES, p=count * 100 // CORES))

    def apply_power(self, _=None):
        count = min(CORES, int(self.power.get()))
        if count == self.workers:
            return
        self.workers = count
        save_settings(workers=count)
        if self.miner:
            self.stop_mining()
            self.start_miner()
        self.refresh()

    def stop_mining(self):
        if self.miner:
            self.miner.stop()
            self.miner.join(10)
            self.miner = None

    # --- обновление ---
    def refresh(self):
        self.refresh_status()
        self.refresh_network()
        if not self.view:
            return
        free, total, immature, sending = self.view.coins()
        tip = self.storage.tip()
        available = sum(c["amount"] for c in free)
        for key, value in (("free", available), ("immature", immature), ("sending", sending), ("total", total)):
            self.balances[key].configure(text=f"{format_amount(value)} DRVC")
        synced = self.state["state"] == "synced"
        self.balance_note.configure(text="" if synced else tr("Не синхронизировано: баланс может быть неполным."))
        self.available.configure(text=tr("Доступно: {v} DRVC").format(v=format_amount(available)))
        if len(free) > MAX_TX_IO:
            self.merge_button.pack(side="left", padx=(10, 0))
            self.coin_count.configure(text=tr("Свободных монет-кусочков: {n}. За один перевод уходит не больше {max}.")
                                      .format(n=len(free), max=MAX_TX_IO))
        else:
            self.merge_button.pack_forget()
            self.coin_count.configure(text="")
        rows = self.rows()
        state = (tip.hash, len(rows), tuple(r["txid"] for r in rows[:20] if r["height"] is None),
                 self.filter.get(), self.search.get())
        if state != self.shown:          # не перерисовываем без нужды, чтобы список не прыгал
            self.shown = state
            self.fill_tables(rows)
        mining = "выключен"
        if self.miner and not self.miner.is_alive():
            self.miner = None
        if self.miner:
            mining = f"{self.miner.speed / 1e6:.2f} MH/s" if self.miner.speed else "запускается"
            if self.miner.paused:
                mining = "пауза, скачиваются блоки"
        info = [tr("Майнинг: {v}").format(v=tr(mining)), tr("Высота цепи: {n}").format(n=tip.height),
                tr("Сложность: {v}").format(v=f"{difficulty(tip.bits):.6g}"),
                tr("Блоков, найденных этим компьютером: {n}").format(n=self.found)]
        if self.miner and self.miner.speed:
            info.append(tr("Блок в среднем раз в {t}").format(t=duration((1 << 256) / (self.miner.target + 1) / self.miner.speed)))
        if self.pool_on and self.state["state"] == "syncing":
            info += ["", tr("Общий котёл: сведения появятся после синхронизации")]
        elif self.pool_on:
            if not self.pool_shown or self.pool_shown[0] != (self.shares.version, tip.hash):
                self.pool_shown = (self.shares.version, tip.hash), self.shares.summary(self.address)
            pot = self.pool_shown[1]
            percent = pot["mine"] * 100 / pot["total"] if pot["total"] else 0
            info += ["", tr("Общий котёл: участников {m}, неоплаченных долей {t}").format(m=pot["miners"], t=pot["total"]),
                     tr("Ваших долей {m} ({p:.1f}%), найдено в этом запуске: {f}").format(
                         m=pot["mine"], p=percent, f=self.shares_found),
                     tr("Если блок найдут сейчас, вы получите {v} DRVC").format(v=format_amount(pot["amount"]))]
        if self.error:
            info.append(self.error)
        self.mine_info.configure(text="\n".join(info))
        self.mine_button.configure(text=tr("Остановить майнинг") if self.miner else tr("Начать майнинг"))
        self.refresh_overlay()

    def tick(self):
        try:
            self.refresh()
        finally:
            self.root.after(1000, self.tick)

    def quit(self):
        self.stop_mining()
        self.root.destroy()


def main():
    lang.LANG = load_settings()["lang"]
    lock = single_instance()
    root = tk.Tk()
    if lock is None:
        root.withdraw()
        messagebox.showerror("DRAVCOIN CORE", tr("Уже открыта другая программа DRAVCOIN CORE. Закройте её и запустите снова."))
        return
    try:
        storage = open_chain()
    except ValueError as exc:
        root.withdraw()
        messagebox.showerror("DRAVCOIN CORE", str(exc))
        return
    shares = ShareChain(storage, SHARES_PATH)
    net = Network(storage, shares=shares)
    net.start()
    opener = None
    if net.listening:
        opener = PortOpener(net.port)
        opener.start()
    App(root, storage, net, opener)
    try:
        root.mainloop()
    finally:
        net.stop()
        shares.close()
        storage.close()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
