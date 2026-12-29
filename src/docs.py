"""Документация внутри кошелька: о монете и о программе, на русском и английском."""
import tkinter as tk
from tkinter import ttk

from config import (COINBASE_MATURITY, DUST_LIMIT, HALVING_INTERVAL, MAIN_PORT, MAX_TX_IO, MIN_FEE_RATE,
                    RETARGET_INTERVAL, SHARE_SPACING, TARGET_BLOCK_SECONDS, TEST_MODE)

RU = (
    ("Что такое Dravcoin", """Dravcoin (DRVC) — цифровая монета, устроенная по образцу Биткоина.

У монеты нет банка и главного сервера. Каждый кошелёк DRAVCOIN CORE — это нода: он хранит свою копию всех блоков, сам проверяет каждый из них и обменивается ими с другими нодами.

1 DRVC = 100 000 000 сатоши.
Всего будет не больше 21 000 000 DRVC. Монеты, выпущенной заранее для кого-то, нет: все появляются только за найденные блоки.

Сайт: dravcoin.com

Сейчас это бета-версия: программа новая и независимо не проверялась. При серьёзной ошибке правила или цепь, возможно, придётся изменить."""),
    ("Правила монеты", """Блок: в среднем раз в {minutes} минут.
Награда за блок: 50 DRVC. Каждые {halving} блоков она уменьшается вдвое.
Сложность: пересчитывается каждые {retarget} блоков, не более чем в 4 раза за раз. Начальная и наименьшая сложность — 1, как в Биткоине.
Расчёт блока: двойной SHA-256.
Награду за майнинг можно потратить после {maturity} блоков.
Комиссия: не меньше {fee} сатоши за байт перевода. Она добавляется к награде за этот блок.
Самая маленькая сумма в переводе: {dust} сатоши.
Адреса начинаются с DRV1."""),
    ("Первый запуск", """1. Нажмите «Создать новый кошелёк».
2. Запишите 12 слов на бумагу по порядку.
3. Придумайте пароль (не короче 6 знаков) или оставьте поля пустыми.
4. Дождитесь конца синхронизации: кошелёк скачивает блоки и проверяет их.

Если кошелёк у вас уже был, нажмите «Восстановить по 12 словам»."""),
    ("12 слов и пароль", """12 слов — это и есть ваш кошелёк. Кто их знает, тот может забрать монеты с любого компьютера. Не показывайте их никому и не храните в переписке или на фотографии.

Пароль защищает файл кошелька только на этом компьютере. Он не обязателен, но без него монеты может забрать любой, кто получил доступ к компьютеру или файлу.

Забыли пароль — восстановите кошелёк по 12 словам и задайте новый. Если нет ни слов, ни пароля, вернуть монеты нельзя: никакого «сброса пароля» не существует.

Сменить, поставить или убрать пароль: Настройки → Сменить пароль."""),
    ("Резервная копия", """Файл → Резервная копия кошелька.

Копия содержит 12 слов, зашифрованные вашим паролем. Если пароля нет, копия ничем не защищена.

После смены пароля старые копии открываются прежним паролем — сделайте новую."""),
    ("Получить и отправить", """Получить: откройте вкладку «Получить» и передайте отправителю адрес или QR-код. Адрес можно показывать всем.

Отправить: вставьте адрес получателя, введите сумму и нажмите «Отправить». Проверьте адрес: перевод отменить нельзя. Самому себе отправить нельзя.

Перевод сначала «ждёт блока», а после попадания в блок получает подтверждения. Чем их больше, тем надёжнее."""),
    ("Мелкие монеты", """Баланс состоит из отдельных «кусочков»: каждая награда и каждое поступление — свой. В один перевод входит не больше {max_io}.

Когда кусочков накопилось больше {max_io}, на вкладке «Отправить» появляется кнопка «Объединить мелкие монеты». Кошелёк соберёт самые мелкие в один. Это стоит небольшую комиссию, и до подтверждения эти монеты недоступны."""),
    ("Транзакции", """Здесь все поступления и отправки. Их можно отобрать по виду, найти по адресу и выгрузить в таблицу (CSV). Двойной щелчок по строке показывает подробности.

Значки: серые часы — ждёт блока; золотые часы — награда ещё созревает; монета — награда созрела; стрелки — отправлено или получено."""),
    ("Майнинг", """Вкладка «Майнинг» → «Начать майнинг». Ползунком выберите, сколько ядер процессора отдать.

Общий котёл (включён по умолчанию). Участники присылают «доли» — доказательства своей работы. Во всей сети доля появляется примерно раз в {share} сек. Когда кто-то находит блок, награда делится по числу неоплаченных долей каждого. Один блок платит не больше 100 адресам; остальные получат свою часть позже. Доли помнятся ограниченное время (около суток).

В одиночку. Снимите галочку «Общий котёл»: вся награда за найденный вами блок ваша, но найти его одному может быть очень долго.

Майнинг нагружает процессор: компьютер греется и расходует больше электричества."""),
    ("Синхронизация и сеть", """Пока идёт синхронизация, баланс может быть неполным. Ход виден внизу окна; Окно → Ход синхронизации показывает подробности.

Окно → Узел и сеть: с какими нодами вы соединены.

Белый IP-адрес не нужен: кошелёк сам подключается к другим нодам. Если к вашему компьютеру можно подключиться из интернета (порт {port}), вы помогаете сети больше."""),
    ("Если что-то не так", """Нет связи с сетью: проверьте интернет и не блокирует ли программу антивирус или брандмауэр. Ноду можно добавить вручную: Окно → Узел и сеть.

Перевод долго ждёт: он подтвердится, когда будет найден следующий блок.

Награда не тратится: ещё не прошло {maturity} блоков.

«Уже открыта другая программа»: закройте второй кошелёк или ноду на этом компьютере."""),
)

EN = (
    ("What Dravcoin is", """Dravcoin (DRVC) is a digital coin built on the model of Bitcoin.

There is no bank and no central server. Every DRAVCOIN CORE wallet is a node: it keeps its own copy of all blocks, checks each one itself and exchanges them with other nodes.

1 DRVC = 100,000,000 satoshi.
There will never be more than 21,000,000 DRVC. Nothing was issued in advance to anyone: coins appear only as rewards for found blocks.

Website: dravcoin.com

This is a beta version: the program is new and has not been independently reviewed. A serious bug may require changing the rules or the chain."""),
    ("Coin rules", """Block: every {minutes} minutes on average.
Block reward: 50 DRVC, halved every {halving} blocks.
Difficulty: recalculated every {retarget} blocks, by at most 4 times at once. The starting and lowest difficulty is 1, as in Bitcoin.
Block hashing: double SHA-256.
A mining reward can be spent after {maturity} blocks.
Fee: at least {fee} satoshi per byte of a transfer. It is added to the reward of that block.
The smallest amount in a transfer: {dust} satoshi.
Addresses start with DRV1."""),
    ("First start", """1. Press "Create a new wallet".
2. Write the 12 words on paper, in order.
3. Choose a password (at least 6 characters) or leave the fields empty.
4. Wait for synchronization to finish: the wallet downloads the blocks and checks them.

If you already had a wallet, press "Restore from 12 words"."""),
    ("12 words and password", """The 12 words are your wallet. Whoever knows them can take the coins from any computer. Show them to no one and do not keep them in messages or photos.

The password protects the wallet file on this computer only. It is optional, but without it anyone with access to the computer or the file can take the coins.

Forgot the password? Restore the wallet from the 12 words and set a new one. Without both the words and the password the coins cannot be recovered: there is no "password reset".

To change, set or remove the password: Settings → Change password."""),
    ("Backup", """File → Back up wallet.

The backup holds the 12 words encrypted with your password. Without a password the backup is not protected at all.

After changing the password, old backups still open with the old one, so make a new backup."""),
    ("Receiving and sending", """Receive: open the "Receive" tab and give the sender your address or QR code. The address is safe to show.

Send: paste the recipient's address, enter the amount and press "Send". Check the address: a transfer cannot be cancelled. You cannot send to yourself.

A transfer first waits for a block; once it is in a block it gains confirmations. The more, the safer."""),
    ("Small coins", """A balance consists of separate pieces: every reward and every incoming transfer is one. A transfer takes at most {max_io} of them.

Once you have more than {max_io} pieces, a "Merge small coins" button appears on the "Send" tab. The wallet gathers the smallest ones into one. This costs a small fee, and the coins are unavailable until confirmed."""),
    ("Transactions", """All incoming and outgoing transfers. You can filter them by type, search by address and export them to a table (CSV). Double-click a row for details.

Icons: grey clock — waiting for a block; gold clock — reward still maturing; coin — reward matured; arrows — sent or received."""),
    ("Mining", """Open the "Mining" tab and press "Start mining". The slider sets how many processor cores to use.

Shared pot (on by default). Participants send "shares", proofs of their work. Across the whole network a share appears about every {share} sec. When someone finds a block, the reward is split by the number of unpaid shares each one has. A block pays at most 100 addresses; the rest get their part later. Shares are remembered for a limited time (about a day).

Solo. Untick "Shared pot": the whole reward of a block you find is yours, but finding one alone may take a very long time.

Mining loads the processor: the computer gets warm and uses more electricity."""),
    ("Synchronization and network", """While synchronizing, the balance may be incomplete. Progress is shown at the bottom of the window; Window → Synchronization progress shows details.

Window → Node and network: the nodes you are connected to.

A public IP address is not needed: the wallet connects to other nodes itself. If your computer can be reached from the internet (port {port}), you help the network more."""),
    ("Troubleshooting", """No connection: check the internet and whether an antivirus or firewall blocks the program. A node can be added by hand: Window → Node and network.

A transfer waits long: it is confirmed when the next block is found.

A reward cannot be spent: {maturity} blocks have not passed yet.

"Another program is already open": close the second wallet or node on this computer."""),
)

TEST_NOTE = {
    "ru": ("Проверочный режим", "Сейчас запущен проверочный режим: отдельная сеть с лёгкой сложностью. Эти монеты "
                                "ничего не стоят, а цепь могут начать заново."),
    "en": ("Test mode", "You are running test mode: a separate network with low difficulty. These coins are worth "
                        "nothing and the chain may be restarted."),
}


def sections(language):
    values = dict(minutes=TARGET_BLOCK_SECONDS // 60, halving=f"{HALVING_INTERVAL:,}".replace(",", " "),
                  retarget=RETARGET_INTERVAL, maturity=COINBASE_MATURITY, fee=MIN_FEE_RATE, dust=DUST_LIMIT,
                  max_io=MAX_TX_IO, share=SHARE_SPACING, port=MAIN_PORT)
    result = [(title, body.format(**values)) for title, body in (EN if language == "en" else RU)]
    if TEST_MODE:
        result.insert(0, TEST_NOTE[language])
    return result


def window(root, language):
    """Окно с разделами слева и текстом справа."""
    top = tk.Toplevel(root)
    top.title("Documentation" if language == "en" else "Документация")
    top.geometry("760x500")
    pages = sections(language)
    menu = tk.Listbox(top, width=28, activestyle="none", exportselection=False, borderwidth=0, font=("Segoe UI", 10))
    menu.pack(side="left", fill="y", padx=(8, 0), pady=8)
    scroll = ttk.Scrollbar(top)
    scroll.pack(side="right", fill="y")
    text = tk.Text(top, wrap="word", padx=16, pady=12, borderwidth=0, font=("Segoe UI", 10), yscrollcommand=scroll.set)
    text.pack(side="left", fill="both", expand=True, pady=8, padx=(8, 0))
    scroll.configure(command=text.yview)
    text.tag_configure("title", font=("Segoe UI", 14, "bold"), spacing3=10)

    def show(_=None):
        chosen = menu.curselection()
        if not chosen:
            return
        title, body = pages[chosen[0]]
        text.configure(state="normal")
        text.delete("1.0", "end")
        text.insert("end", title + "\n", "title")
        text.insert("end", body)
        text.configure(state="disabled")

    for title, _ in pages:
        menu.insert("end", title)
    menu.bind("<<ListboxSelect>>", show)
    menu.selection_set(0)
    show()
    top.menu, top.text = menu, text
    return top
