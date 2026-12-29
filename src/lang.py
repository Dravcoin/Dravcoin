"""Язык интерфейса. Русская строка служит ключом; для английского берётся перевод из таблицы EN."""
import re

LANG = "ru"

EN = {
    "выключен": "off", "только что": "just now", "Обзор": "Overview", "Отправить": "Send", "Получить": "Receive",
    "Транзакции": "Transactions", "Майнинг": "Mining",
    "входящие подключения выключены (порт занят)": "incoming connections are off (port is busy)",
    "{n:.1f} ч": "{n:.1f} h", "{n:.0f} дн. назад": "{n:.0f} d ago", "Майнинг включён": "Mining is on",
    "Пароли не совпадают": "The passwords do not match", "Пароль короче 6 знаков": "The password is shorter than 6 characters",
    "Файл": "File", "Окно": "Window", "Справка": "Help", "О программе": "About",
    "Это файл с вашими 12 словами, зашифрованными паролем кошелька. Без пароля он бесполезен.":
        "This file holds your 12 words, encrypted with the wallet password. It is useless without the password.",
    "У кошелька нет пароля: кто получит этот файл, получит и монеты. Храните его надёжно.":
        "The wallet has no password: whoever gets this file gets the coins. Keep it safe.",
    "Копия сохранена": "Backup saved", "Узел и сеть": "Node and network",
    "к вам можно подключиться из интернета": "you can be reached from the internet",
    "Пароль": "Password", "Принято": "Accepted",
    "Перевод ждёт блока. Он подтвердится, когда блок будет найден.":
        "The transfer is waiting for a block. It is confirmed when a block is found.",
    "Объединение": "Merge", "Отправлено": "Sent", "Получено": "Received",
    "Подробности транзакции": "Transaction details", "Тип": "Type", "Сумма": "Amount", "Номер перевода": "Transfer ID",
    "запускается": "starting", "пауза, скачиваются блоки": "paused, downloading blocks",
    "Уже открыта другая программа DRAVCOIN CORE. Закройте её и запустите снова.":
        "Another DRAVCOIN CORE program is already open. Close it and start again.",
    "{n:.0f} сек": "{n:.0f} sec", "{n:.0f} мин": "{n:.0f} min", "{n:.0f} мин назад": "{n:.0f} min ago",
    "{n:.0f} ч назад": "{n:.0f} h ago", "Вырезать": "Cut", "Копировать": "Copy", "Вставить": "Paste",
    "{text}\nПоследний блок: {ago}": "{text}\nLast block: {ago}",
    "Подключено нод: {n}. Нажмите, чтобы посмотреть.": "Connected nodes: {n}. Click to see them.",
    "Кошелёк зашифрован паролем": "The wallet is protected by a password", "Кошелёк без пароля": "Wallet without a password",
    "Осталось блоков": "Blocks left", "Уже скачано": "Downloaded", "Последний ваш блок": "Your last block",
    "Выполнено": "Progress", "Скорость": "Speed", "Осталось времени": "Time left", "готово": "done",
    "Русский": "Русский", "Язык / Language": "Язык / Language", "Настройки": "Settings",
    "Сменить пароль": "Change password", "Установить пароль": "Set a password",
    "Новый пароль (не короче 6 знаков)": "New password (at least 6 characters)",
    "Повторите новый пароль": "Repeat the new password", "Готово": "Done",
    "Файл кошелька не читается": "The wallet file cannot be read", "Куда сохранить копию": "Save backup as",
    "Баланс": "Balance", "Последние транзакции": "Recent transactions", "Транзакция": "Transaction", "Все": "All",
    "Начать майнинг": "Start mining", "Нода": "Node", "Соединение": "Connection", "Высота цепи": "Chain height",
    "роутер открыл порт, ждём первого входящего подключения": "the router opened the port, waiting for the first connection",
    "12 слов — никому не показывайте": "12 words — show them to no one",
    "Это ваш собственный адрес: отправить самому себе нельзя": "This is your own address: you cannot send to yourself",
    "Комиссия должна быть целым числом": "The fee must be a whole number",
    "Объединять нечего: свободных монет меньше двух": "Nothing to merge: fewer than two spendable coins",
    "Комиссия: от 1 до 1000 сатоши за байт": "Fee: from 1 to 1000 satoshi per byte",
    "Эти монеты меньше комиссии за их объединение": "These coins are smaller than the fee for merging them",
    "Внимание: синхронизация не закончена, перевод может уйти не сразу.\n\n":
        "Warning: synchronization is not finished, the transfer may not go out at once.\n\n",
    "Состояние": "Status", "Время": "Time", "Подтверждений": "Confirmations", "Номер блока": "Block number",
    "Хеш блока": "Block hash", "Кому / от кого": "To / from", "Сохранить транзакции": "Save transactions",
    "Общий котёл: сведения появятся после синхронизации": "Shared pot: figures appear after synchronization",
    " — проверочный режим": " — test mode",
    "ПРОВЕРОЧНЫЙ РЕЖИМ: эти монеты ничего не стоят": "TEST MODE: these coins are worth nothing",
    "Синхронизировано  ·  блоков: {n}": "Synchronized  ·  blocks: {n}", "Подключение к сети…": "Connecting to the network…",
    "Нет связи с сетью": "No connection to the network",
    "  ·  читаю историю кошелька: {p:.0f}%": "  ·  reading wallet history: {p:.0f}%",
    "измеряется": "measuring", "узнаём…": "finding out…",
    "неизвестно: нет связи с сетью": "unknown: no connection to the network", "Открыть кошелёк": "Open a wallet",
    "Без пароля любой, кто сядет за этот компьютер или скопирует файл кошелька, сможет забрать монеты.\n\nПродолжить без пароля?":
        "Without a password anyone who uses this computer or copies the wallet file can take the coins.\n\n"
        "Continue without a password?",
    "Не получилось": "It did not work", "Другой кошелёк…": "Another wallet…",
    "Резервная копия кошелька…": "Back up wallet…", "Показать 12 слов…": "Show 12 words…",
    "Документация  (F1)": "Documentation  (F1)", "Нынешний пароль": "Current password",
    "Введите новый пароль": "Enter a new password",
    "Пароль сохранён. Старые резервные копии открываются только прежним паролем, поэтому сделайте новую копию.":
        "Password saved. Old backups still open only with the old password, so make a new backup.",
    "Пароль убран. Монеты теперь защищает только доступ к этому компьютеру.":
        "Password removed. Only access to this computer now protects the coins.",
    "Остановить майнинг": "Stop mining", "Доступно": "Available", "Созревает (майнинг)": "Immature (mining)",
    "Отправляется": "Being sent", "Всего": "Total", "Когда": "Date", "Сумма, DRVC": "Amount, DRVC",
    "Введите адрес ноды, например node.dom-worka.top": "Enter a node address, for example node.dom-worka.top",
    "в обе стороны": "both ways", "мы к ней": "we to it", "она к нам": "it to us",
    "пробуем открыть порт на роутере": "trying to open the port on the router",
    "из интернета к вам пока не подключались (для работы это не нужно)":
        "no one has connected to you from the internet yet (not needed to work)",
    "Неверный адрес получателя": "Wrong recipient address",
    "Получатель: {to}\nСумма: {amount} DRVC\nКомиссия: {fee} DRVC\nВсего спишется: {total} DRVC\n\nОтправить?":
        "Recipient: {to}\nAmount: {amount} DRVC\nFee: {fee} DRVC\nTotal to be spent: {total} DRVC\n\nSend?",
    "Не отправлено": "Not sent",
    "Объединить мелкие монеты ({n} шт.) в одну на {amount} DRVC?\nКомиссия: {fee} DRVC\n\nПока перевод ждёт блока, эти монеты будут недоступны.":
        "Merge small coins ({n}) into one of {amount} DRVC?\nFee: {fee} DRVC\n\n"
        "These coins are unavailable while the transfer waits for a block.",
    "ждёт блока": "waiting for a block",
    "Не синхронизировано: баланс может быть неполным.": "Not synchronized: the balance may be incomplete.",
    "Майнинг: {v}": "Mining: {v}", "Высота цепи: {n}": "Chain height: {n}", "Сложность: {v}": "Difficulty: {v}",
    "Блоков, найденных этим компьютером: {n}": "Blocks found by this computer: {n}",
    "Синхронизация: {p:.1f}%  ·  осталось {n} бл.": "Synchronizing: {p:.1f}%  ·  {n} blocks left",
    "Пока она не закончится, баланс и список переводов могут быть неполными, а только что присланные вам монеты могут ещё не появиться.":
        "Until it finishes, the balance and the transfer list may be incomplete, and coins sent to you just now "
        "may not show up yet.",
    "Скрыть": "Hide", "Синхронизация завершена": "Synchronization finished",
    "Идёт синхронизация с сетью": "Synchronizing with the network", "Создать новый кошелёк": "Create a new wallet",
    "Восстановить по 12 словам": "Restore from 12 words",
    "Пароль для этого компьютера — по желанию, не короче 6 знаков":
        "Password for this computer — optional, at least 6 characters",
    "Повторите пароль": "Repeat the password",
    "Запишите эти 12 слов на бумагу по порядку": "Write these 12 words on paper, in order",
    "Только по ним можно вернуть монеты. Никому их не показывайте.":
        "Only they can bring your coins back. Show them to no one.",
    "Слова записаны, создать": "Words written down, create", "Назад": "Back",
    "Введите 12 слов через пробел": "Enter the 12 words separated by spaces", "Восстановить": "Restore",
    "Выход": "Quit", "Сменить пароль…": "Change password…", "Установить пароль…": "Set a password…",
    "Документация": "Documentation", "Закрыть": "Close", "Сохранить": "Save",
    "\n\nЧтобы вернуть кошелёк, положите файл в папку\n{dir}\nи назовите его {name}":
        "\n\nTo restore the wallet, put the file into the folder\n{dir}\nand name it {name}",
    "Кому (адрес)": "Pay to (address)", "Всё доступное": "All available", "Комиссия, сатоши за байт": "Fee, satoshi per byte",
    "Объединить мелкие монеты": "Merge small coins",
    "Перевод подтверждается, когда попадает в найденный блок. Отменить его нельзя.":
        "A transfer is confirmed when it gets into a found block. It cannot be cancelled.",
    "Ваш адрес для получения монет": "Your address for receiving coins", "Скопировать": "Copy address",
    "Отправитель может скопировать адрес или считать этот QR-код телефоном.":
        "The sender can copy the address or scan this QR code with a phone.",
    "Поиск по адресу:": "Search by address:", "Экспорт в CSV…": "Export to CSV…",
    "Двойной щелчок по строке — подробности.": "Double-click a row for details.", "Мощность майнинга": "Mining power",
    "Общий котёл: награда делится по долям всех участников": "Shared pot: the reward is split by everyone's shares",
    "Добавить ноду (адрес):": "Add a node (address):", "Подключиться": "Connect",
    "Сеть: {net}  ·  блоков: {blocks}  ·  последний: {last}\nСложность: {diff}  ·  переводов в очереди: {queue}\nПодключено нод: {peers}  ·  известно адресов: {known}\nВаш порт {port}: {incoming}":
        "Network: {net}  ·  blocks: {blocks}  ·  last: {last}\nDifficulty: {diff}  ·  transfers in queue: {queue}\n"
        "Connected nodes: {peers}  ·  known addresses: {known}\nYour port {port}: {incoming}",
    "Пароль кошелька": "Wallet password", "ОК": "OK", "Проверьте перевод": "Check the transfer",
    "Объединение монет": "Merging coins", "{n} из {total} ядер ({p}%)": "{n} of {total} cores ({p}%)",
    "Доступно: {v} DRVC": "Available: {v} DRVC",
    "Свободных монет-кусочков: {n}. За один перевод уходит не больше {max}.":
        "Spendable coin pieces: {n}. One transfer takes at most {max}.",
    "Блок в среднем раз в {t}": "A block every {t} on average", "{n:.0f} блоков в секунду": "{n:.0f} blocks per second",
    " из {n}": " of {n}", "Пароль (если установлен)": "Password (if set)", "Не открыт": "Not opened", "Открыть": "Open",
    "Ход синхронизации": "Synchronization progress",
    "Оставьте новый пароль пустым, чтобы убрать пароль.": "Leave the new password empty to remove the password.",
    "Можно потратить через {n} блоков": "Can be spent after {n} more blocks", "Адрес": "Address", "Сумма DRVC": "Amount DRVC",
    "Общий котёл: участников {m}, неоплаченных долей {t}": "Shared pot: participants {m}, unpaid shares {t}",
    "Ваших долей {m} ({p:.1f}%), найдено в этом запуске: {f}": "Your shares {m} ({p:.1f}%), found in this run: {f}",
    "Если блок найдут сейчас, вы получите {v} DRVC": "If a block is found now, you get {v} DRVC",
    "Версия {v}  ·  сеть {net}\nВаша нода хранит всю цепь и сама проверяет каждый блок.\n\n{dir}":
        "Version {v}  ·  network {net}\nYour node stores the whole chain and checks every block itself.\n\n{dir}",
    # сообщения из других частей программы
    "Неверный пароль": "Wrong password", "Слова не сходятся: проверьте порядок и написание":
        "The words do not add up: check their order and spelling",
    "Пустой адрес": "Empty address", "Недопустимый символ Base58": "Invalid Base58 character",
    "Адрес должен начинаться с DRV1": "An address must start with DRV1", "Неверная длина адреса DRAVCOIN": "Wrong address length",
    "Неверная версия или контрольная сумма адреса": "Wrong address version or checksum",
    "Введите сумму, например 12.5 (не более 8 знаков после точки)":
        "Enter an amount such as 12.5 (at most 8 digits after the point)",
    "Минимальная сумма 0.00000546 DRVC": "The minimum amount is 0.00000546 DRVC",
    "Недостаточно доступных монет (с учётом комиссии)": "Not enough spendable coins (including the fee)",
    "Эти монеты уже отправляются другим переводом": "These coins are already being sent by another transfer",
    "Очередь переводов переполнена": "The transfer queue is full", "Некорректный перевод": "Malformed transfer",
    "Двойная трата": "Double spend", "Вход не существует или уже потрачен": "A coin does not exist or is already spent",
    "Недостаточно средств": "Insufficient funds", "Неверная подпись": "Wrong signature",
}

# сообщения, в которых есть числа или слова пользователя
PATTERNS = (
    (r"Нужно 12 слов, а введено (.*)", "12 words are needed, {} entered"),
    (r"Таких слов нет в списке: (.*)", "These words are not in the list: {}"),
    (r"Награда ещё не созрела \(нужно (\d+) блоков\)", "The reward is not mature yet ({} blocks are needed)"),
    (r"Комиссия меньше минимальной: (\d+) сатоши", "The fee is below the minimum: {} satoshi"),
    (r"Сумма выхода меньше (\d+) сатоши", "An output is smaller than {} satoshi"),
)


def tr(text):
    return EN.get(text, text) if LANG == "en" else text


def error(exc):
    """Текст исключения на выбранном языке."""
    text = str(exc)
    if LANG == "en" and text not in EN:
        for pattern, english in PATTERNS:
            found = re.fullmatch(pattern, text)
            if found:
                return english.format(*found.groups())
    return tr(text)
