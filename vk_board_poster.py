# -*- coding: utf-8 -*-
# VK_BOARD_POSTER_APP — служебный маркер для автообновления (не удалять!)

"""
Maksimka — автоматическое создание обсуждений в группе ВКонтакте из текстового файла.

Формат файла (по умолчанию — одна цепочка):
    Заголовок 1;Текст 1;Заголовок 2;Текст 2;...

Запуск:      python vk_board_poster.py
Зависимости: pip install requests
"""

import json
import os
import queue
import random
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import webbrowser

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog

try:
    import requests
except ImportError:
    _r = tk.Tk(); _r.withdraw()
    messagebox.showerror("Maksimka",
                         "Не найдена библиотека requests.\n\nУстановите её командой:\n\npip install requests")
    sys.exit(1)

APP_NAME = "Maksimka"
APP_VERSION = "1.5.2"
APP_MARKER = "VK_BOARD_POSTER_APP"

IS_FROZEN = getattr(sys, "frozen", False)
SCRIPT_PATH = sys.executable if IS_FROZEN else os.path.abspath(__file__)
SCRIPT_DIR = os.path.dirname(SCRIPT_PATH)
CONFIG_PATH = os.path.join(SCRIPT_DIR, "config.json")
LOG_PATH = os.path.join(SCRIPT_DIR, "poster.log")

# ---------------------- палитра (стиль ВК) ----------------------
BG = "#F0F2F5"          # фон окна
CARD = "#FFFFFF"        # белые карточки
BORDER = "#DCE1E6"      # рамки
ACCENT = "#0077FF"      # фирменный синий
ACCENT_HOVER = "#0066DD"
ACCENT_DISABLED = "#9FC4F7"
TEXT = "#1B1B1B"
FG2 = "#626D7A"         # второстепенный текст
MUTED = "#818C99"       # приглушённый текст
SUCCESS = "#4BB34B"
DANGER = "#E64646"
WARN = "#C77700"
SEL_BG = "#E5EFFB"
FONT = "Segoe UI"

DEFAULT_CONFIG = {
    "access_token": "",
    "group": "",
    "api_version": "5.199",
    "file_path": os.path.join(SCRIPT_DIR, "topics.txt"),
    "delimiter": ";",
    "record_delimiter": "",
    "encoding": "авто",
    "delay_min": 30,
    "delay_max": 60,
    "start_delay": 0,
    "from_group": 1,
    "max_title_len": 255,
    "max_text_len": 4096,
    "too_long_action": "обрезать",
    "skip_duplicates": True,
    "limit": 0,
    "shuffle": False,
    "retries": 3,
    "retry_delay": 5,
    "dry_run": False,
    "log_to_file": True,
    "check_updates_on_start": True,
    "auto_install_updates": False,
    "update_url": "https://raw.githubusercontent.com/Feodalik/vkmaks/main/update.json",
}

INT_KEYS = {"delay_min", "delay_max", "start_delay", "retries",
            "max_title_len", "max_text_len", "limit"}
FLOAT_KEYS = {"retry_delay"}
NEWLINE_DELIMS = {"\\n", "newline", "enter", "перенос строки", "\n"}


# ----------------------------- конфиг -----------------------------

def load_config():
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            for k, v in data.items():
                if k in DEFAULT_CONFIG:
                    cfg[k] = v
    except (OSError, ValueError):
        pass
    return cfg


def save_config(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except OSError as e:
        print("Не удалось сохранить config.json:", e)


def version_tuple(v):
    nums = re.findall(r"\d+", str(v))
    return tuple(int(n) for n in nums) if nums else (0,)


# ----------------------------- стили -----------------------------

def setup_styles(root):
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    root.configure(bg=BG)
    root.option_add("*TCombobox*Listbox.background", CARD)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", SEL_BG)
    root.option_add("*TCombobox*Listbox.selectForeground", TEXT)

    style.configure(".", background=BG, foreground=TEXT, font=(FONT, 10))
    style.configure("TFrame", background=BG)
    style.configure("TLabel", background=BG, foreground=TEXT)
    style.configure("Muted.TLabel", background=BG, foreground=FG2, font=(FONT, 9))

    # --- кнопки ---
    style.configure("TButton", background=CARD, foreground=TEXT,
                    bordercolor=BORDER, darkcolor=BORDER, lightcolor=BORDER,
                    relief="flat", focusthickness=0, padding=(14, 8), font=(FONT, 10))
    style.map("TButton",
              background=[("pressed", "#EDF0F4"), ("active", "#F5F7FA"), ("disabled", CARD)],
              foreground=[("disabled", "#AEB7C2")])

    style.configure("Accent.TButton", background=ACCENT, foreground="#FFFFFF",
                    font=(FONT, 10, "bold"))
    style.map("Accent.TButton",
              background=[("disabled", ACCENT_DISABLED), ("pressed", ACCENT_HOVER),
                          ("active", ACCENT_HOVER)],
              foreground=[("disabled", "#FFFFFF")])

    style.configure("Danger.TButton", background=DANGER, foreground="#FFFFFF")
    style.map("Danger.TButton",
              background=[("disabled", "#F3BFC0"), ("pressed", "#C93A3A"), ("active", "#C93A3A")],
              foreground=[("disabled", "#FFFFFF")])

    # --- прогресс-бар ---
    style.configure("Accent.Horizontal.TProgressbar", troughcolor="#E1E6EC",
                    background=ACCENT, bordercolor=BG, lightcolor=ACCENT,
                    darkcolor=ACCENT, thickness=8)

    # --- таблица ---
    style.configure("Card.Treeview", background=CARD, fieldbackground=CARD,
                    foreground=TEXT, rowheight=30, borderwidth=0, relief="flat",
                    font=(FONT, 10))
    style.map("Card.Treeview",
              background=[("selected", SEL_BG)],
              foreground=[("selected", TEXT)])
    style.configure("Card.Treeview.Heading", background=CARD, foreground=MUTED,
                    font=(FONT, 9, "bold"), borderwidth=0, relief="flat", padding=(6, 8))
    style.map("Card.Treeview.Heading", background=[("active", CARD)])

    # --- скроллбары ---
    style.configure("Card.Vertical.TScrollbar", troughcolor=CARD, background="#C4CBD4",
                    bordercolor=CARD, arrowcolor=MUTED, relief="flat")
    style.map("Card.Vertical.TScrollbar", background=[("active", "#A9B2BD")])

    # --- вкладки (настройки) ---
    style.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(0, 4, 0, 0))
    style.configure("TNotebook.Tab", background="#E1E6EC", foreground=FG2,
                    padding=(18, 9), font=(FONT, 10), borderwidth=0)
    style.map("TNotebook.Tab",
              background=[("selected", CARD)],
              foreground=[("selected", TEXT)])

    # --- поля ввода ---
    style.configure("TEntry", fieldbackground=CARD, foreground=TEXT,
                    bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER,
                    insertcolor=TEXT, padding=5)
    style.configure("TCombobox", fieldbackground=CARD, background="#E1E6EC",
                    foreground=TEXT, bordercolor=BORDER, lightcolor=BORDER,
                    darkcolor=BORDER, padding=5, arrowcolor=FG2)
    style.map("TCombobox",
              fieldbackground=[("readonly", CARD)],
              foreground=[("readonly", TEXT)])

    # --- галочки ---
    style.configure("TCheckbutton", background=BG, foreground=TEXT, focuscolor=BG, padding=2)
    style.map("TCheckbutton", background=[("active", BG)])


def card(parent):
    """Белая карточка с тонкой рамкой."""
    return tk.Frame(parent, bg=CARD, highlightthickness=1,
                    highlightbackground=BORDER, highlightcolor=BORDER)


def attach_paste_menu(widget):
    """Правая кнопка мыши и Ctrl+V/C/X/A во всех полях ввода."""
    menu = tk.Menu(widget, tearoff=0, font=(FONT, 9))

    def has_selection():
        try:
            widget.index("sel.first")
            return True
        except tk.TclError:
            return False

    def do_copy():
        if has_selection():
            widget.event_generate("<<Copy>>")

    def do_cut():
        if has_selection():
            widget.event_generate("<<Cut>>")

    def do_paste(event=None):
        widget.focus_set()
        try:
            data = widget.clipboard_get()
        except tk.TclError:
            return "break"
        if not data:
            return "break"
        try:
            widget.delete("sel.first", "sel.last")
        except tk.TclError:
            pass
        widget.insert("insert", data)
        widget.icursor("insert")
        return "break"

    def select_all(event=None):
        widget.focus_set()
        widget.select_range(0, "end")
        widget.icursor("end")
        return "break"

    menu.add_command(label="Копировать", command=do_copy)
    menu.add_command(label="Вырезать", command=do_cut)
    menu.add_command(label="Вставить", command=do_paste)
    menu.add_separator()
    menu.add_command(label="Выделить всё", command=select_all)

    def popup(event):
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"

    widget.bind("<Button-3>", popup)
    widget.bind("<Control-v>", do_paste)
    widget.bind("<Control-V>", do_paste)
    widget.bind("<Control-Insert>", do_paste)
    widget.bind("<Control-c>", do_copy)
    widget.bind("<Control-x>", do_cut)
    widget.bind("<Control-a>", select_all)
    widget.bind("<Control-A>", select_all)
    return widget


# ----------------------------- VK API -----------------------------

class VKError(Exception):
    def __init__(self, code, message, data=None):
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message
        self.data = data or {}


def vk_call(method, token, api_version, **params):
    if not token:
        raise VKError(-1, "Не задан access_token (Настройки → Основные)")
    params = {k: v for k, v in params.items() if v is not None}
    params["access_token"] = token
    params["v"] = api_version
    try:
        resp = requests.post(f"https://api.vk.com/method/{method}", data=params, timeout=30)
        resp.raise_for_status()
        data = resp.json()
    except requests.RequestException as e:
        raise VKError(-2, f"сетевая ошибка: {e}")
    except ValueError:
        raise VKError(-3, "некорректный ответ сервера VK")
    if "error" in data:
        err = data["error"]
        raise VKError(err.get("error_code", -4), err.get("error_msg", "неизвестная ошибка"), err)
    return data.get("response")


def resolve_group(token, api_version, raw):
    s = str(raw or "").strip()
    if not s:
        raise VKError(-1, "Не указана группа (Настройки → Основные)")
    m = re.search(r"(?:club|board|public|event)(\d+)", s, re.IGNORECASE)
    if m:
        gid = int(m.group(1))
    elif s.isdigit():
        gid = int(s)
    else:
        sn = s.split("?")[0].split("#")[0].rstrip("/").rsplit("/", 1)[-1]
        resp = vk_call("utils.resolveScreenName", token, api_version, screen_name=sn)
        if not resp or resp.get("type") != "group":
            raise VKError(-1, f"«{sn}» — по этому адресу не найдена группа")
        gid = resp["group_id"]
    name = f"id {gid}"
    try:
        info = vk_call("groups.getById", token, api_version, group_id=str(gid), fields="name")
    except VKError:
        try:
            info = vk_call("groups.getById", token, api_version, group_ids=str(gid), fields="name")
        except VKError:
            info = None
    if isinstance(info, dict):
        items = info.get("groups") or []
        if items:
            name = items[0].get("name", name)
    return gid, name


def normalize_title(s):
    return re.sub(r"\s+", " ", str(s or "")).strip().lower()


def fetch_existing_titles(token, api_version, gid):
    titles, offset = set(), 0
    while True:
        resp = vk_call("board.getTopics", token, api_version,
                       group_id=gid, count=100, offset=offset)
        items = resp.get("items", []) if isinstance(resp, dict) else []
        if not items:
            break
        for it in items:
            titles.add(normalize_title(it.get("title", "")))
        if len(items) < 100 or offset > 20000:
            break
        offset += 100
    return titles


def create_topic(token, api_version, gid, title, text, from_group,
                 retries, retry_delay, ask_captcha=None):
    extra, attempts, captcha_attempts = {}, 0, 0
    while True:
        params = {"group_id": gid, "title": title, "from_group": from_group}
        if text:
            params["text"] = text
        params.update(extra)
        try:
            resp = vk_call("board.createTopic", token, api_version, **params)
            return resp.get("topic_id") if isinstance(resp, dict) else resp
        except VKError as e:
            if e.code == 14:  # капча
                captcha_attempts += 1
                if captcha_attempts > 3 or not ask_captcha:
                    raise
                key = ask_captcha(e.data.get("captcha_img", ""))
                if not key:
                    raise VKError(14, "ввод капчи отменён")
                extra = {"captcha_sid": e.data.get("captcha_sid", ""), "captcha_key": key}
                continue
            if e.code == 5:
                raise
            if attempts >= retries:
                raise
            attempts += 1
            time.sleep(max(float(retry_delay), 1.0))


# ----------------------------- файл тем -----------------------------

def read_text_file(path, enc_choice):
    with open(path, "rb") as f:
        raw = f.read()
    if not enc_choice or str(enc_choice).lower().startswith("авто"):
        for enc in ("utf-8-sig", "cp1251", "utf-16"):
            try:
                return raw.decode(enc)
            except (UnicodeDecodeError, UnicodeError):
                continue
        return raw.decode("utf-8", errors="replace")
    return raw.decode(str(enc_choice), errors="replace")


def parse_topics(text, pair_delim, record_delim, max_title, max_text, action):
    pd = str(pair_delim or ";")
    rd = str(record_delim or "").strip()
    warnings, topics, counter = [], [], [0]

    def check_and_add(title, body, src):
        counter[0] += 1
        no = counter[0]
        if not title:
            warnings.append(f"пара #{no} ({src}): пустой заголовок — пропущена")
            return
        if len(title) > max_title:
            if action == "пропускать":
                warnings.append(f"пара #{no} ({src}): пропущена — заголовок {len(title)} симв. > {max_title}")
                return
            warnings.append(f"пара #{no} ({src}): заголовок обрезан {len(title)} → {max_title}")
            title = title[:max_title]
        if len(body) > max_text:
            if action == "пропускать":
                warnings.append(f"пара #{no} ({src}): пропущена — текст {len(body)} симв. > {max_text}")
                return
            warnings.append(f"пара #{no} ({src}): текст обрезан {len(body)} → {max_text}")
            body = body[:max_text]
        topics.append({"title": title, "text": body})

    if rd:
        records = text.splitlines() if rd in NEWLINE_DELIMS else text.split(rd)
        for rec in records:
            rec = rec.strip()
            if not rec:
                continue
            chunks = [c.strip() for c in rec.split(pd)]
            title = chunks[0]
            body = chunks[1] if len(chunks) == 2 else (pd.join(chunks[1:]) if len(chunks) > 2 else "")
            if len(chunks) > 2:
                warnings.append(f"разделитель «{pd}» найден в тексте — склеено обратно")
            if len(chunks) == 1:
                warnings.append(f"нет «{pd}» в записи: «{title[:50]}» — текст будет пустым")
            check_and_add(title, body, "запись")
    else:
        chunks = text.splitlines() if pd in NEWLINE_DELIMS else text.split(pd)
        chunks = [c.strip() for c in chunks]
        while chunks and not chunks[-1]:
            chunks.pop()
        i = 0
        while i < len(chunks):
            title = chunks[i]
            body = chunks[i + 1] if i + 1 < len(chunks) else ""
            if i + 1 >= len(chunks) and title:
                warnings.append(f"последний заголовок «{title[:50]}» без текста — текст будет пустым")
            check_and_add(title, body, "цепочка")
            i += 2
    return topics, warnings


# ----------------------------- обновление -----------------------------

def fetch_update_info(url):
    r = requests.get(url, timeout=15)
    r.raise_for_status()
    return json.loads(r.text)


def download_and_install_update(info):
    """Скачивает и устанавливает обновление.
    Возвращает True, если перезапуск выполнится сам (exe-режим)."""
    if IS_FROZEN:
        url = str(info.get("exe_url", "")).strip()
        if not url:
            raise RuntimeError('В update.json нет поля "exe_url" со ссылкой на Maksimka.exe')
        r = requests.get(url, timeout=300)
        r.raise_for_status()
        content = r.content
        if content[:2] != b"MZ":
            raise RuntimeError("Скачанный файл не является exe-приложением — обновление отменено")
        if len(content) < 100_000:
            raise RuntimeError("Файл обновления скачался не полностью — обновление отменено, старая версия не тронута")
        new_path = SCRIPT_PATH + ".new"
        with open(new_path, "wb") as f:
            f.write(content)
        ps = (f"Start-Sleep -Seconds 2; "
              f"$ok=$false; "
              f"for($i=0;$i -lt 15;$i++){{ try{{ Move-Item -Force -LiteralPath '{new_path}' "
              f"-Destination '{SCRIPT_PATH}' -ErrorAction Stop; $ok=$true; break }} "
              f"catch{{ Start-Sleep -Seconds 1 }} }}; "
              f"if($ok){{ Start-Process -FilePath '{SCRIPT_PATH}' }}")
        subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                         cwd=SCRIPT_DIR,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return True

    url = str(info.get("url", "")).strip()
    if not url:
        raise RuntimeError("В update.json не указан url файла приложения")
    r = requests.get(url, timeout=120)
    r.raise_for_status()
    content = r.content
    if APP_MARKER.encode("utf-8") not in content:
        raise RuntimeError("Скачанный файл не похож на приложение (нет маркера) — отменено")
    content.decode("utf-8")

    tmp_path = SCRIPT_PATH + ".new"
    with open(tmp_path, "wb") as f:
        f.write(content)
    backup = SCRIPT_PATH + ".bak"
    if os.path.exists(backup):
        os.remove(backup)
    if os.path.exists(SCRIPT_PATH):
        shutil.copy2(SCRIPT_PATH, backup)
    os.replace(tmp_path, SCRIPT_PATH)
    return False


def restart_app():
    if IS_FROZEN:
        subprocess.Popen([SCRIPT_PATH], cwd=SCRIPT_DIR)
    else:
        subprocess.Popen([sys.executable, SCRIPT_PATH], cwd=SCRIPT_DIR)
    os._exit(0)


def _check_updates_job(app, silent):
    url = str(app.cfg.get("update_url", "")).strip()
    if not url:
        if not silent:
            app.q(("log", "Обновления: не задана ссылка update_url (Настройки → Обновления)"))
        return
    try:
        app.q(("log", f"Проверяю обновления: {url}"))
        info = fetch_update_info(url)
    except Exception as e:
        if not silent:
            app.q(("log", f"Ошибка проверки обновлений: {e}"))
        return
    remote = str(info.get("version", "")).strip()
    if version_tuple(remote) <= version_tuple(APP_VERSION):
        if not silent:
            app.q(("log", f"У вас последняя версия ({APP_VERSION})."))
        return
    app.q(("log", f"Доступна версия {remote} (у вас {APP_VERSION})."))
    app.q(("ask_update", info))


def _download_update_job(app, info):
    try:
        app.q(("log", f"Скачиваю обновление: {info.get('url')}"))
        auto = download_and_install_update(info)
        if auto:
            app.q(("log", "Обновление установлено. Перезапуск..."))
            app.q(("exit_app",))
        else:
            app.q(("log", "Обновление установлено (старая версия — в .bak)."))
            app.q(("ask_restart",))
    except Exception as e:
        app.q(("log", f"Ошибка обновления: {e}"))


# ----------------------------- поток публикации -----------------------------

class Worker(threading.Thread):
    def __init__(self, app, plan):
        super().__init__(daemon=True)
        self.app = app
        self.plan = plan
        self.cfg = dict(app.cfg)
        self.stop_event = app.stop_event

    def log(self, text):
        self.app.q(("log", text))

    def stopped(self):
        return self.stop_event.is_set()

    def sleep(self, seconds):
        end = time.time() + max(0.0, seconds)
        while not self.stopped() and time.time() < end:
            time.sleep(min(0.2, max(0.01, end - time.time())))

    def run(self):
        try:
            self._work()
        except VKError as e:
            self.log(f"❌ Остановлено: {e}")
        except Exception as e:
            self.log(f"❌ Критическая ошибка: {e}")
            self.log(traceback.format_exc(limit=3))
        finally:
            self.app.q(("done",))

    def _work(self):
        cfg = self.cfg
        gid, gname = resolve_group(cfg["access_token"], cfg["api_version"], cfg.get("group", ""))
        self.app.q(("groupinfo", f"Группа: {gname} (id {gid})"))
        self.log(f"🎯 Цель: «{gname}» (id {gid})")

        existing = set()
        if cfg.get("skip_duplicates"):
            self.log("Получаю список существующих тем (пропуск дубликатов)...")
            try:
                existing = fetch_existing_titles(cfg["access_token"], cfg["api_version"], gid)
                self.log(f"В группе уже есть тем: {len(existing)}")
            except VKError as e:
                self.log(f"⚠ Не удалось получить существующие темы ({e}); продолжаю без проверки дубликатов")

        total = len(self.plan)
        created = skipped = failed = 0
        dmin = max(0.0, float(cfg.get("delay_min", 30)))
        dmax = max(dmin, float(cfg.get("delay_max", 60)))
        start_delay = max(0.0, float(cfg.get("start_delay", 0)))
        dry = bool(cfg.get("dry_run"))

        for n, (idx, topic) in enumerate(self.plan, 1):
            if self.stopped():
                self.log("⏹ Остановлено пользователем.")
                break
            title, text = topic["title"], topic["text"]

            if start_delay and n == 1:
                self.log(f"⏳ Пауза перед стартом: {start_delay:.0f} сек.")
                self.sleep(start_delay)
                if self.stopped():
                    break
            elif n > 1 or start_delay == 0:
                delay = random.uniform(dmin, dmax)
                self.log(f"⏳ [{n}/{total}] Пауза {delay:.0f} сек. перед «{title[:60]}»")
                self.sleep(delay)
                if self.stopped():
                    self.log("⏹ Остановлено пользователем.")
                    break

            if normalize_title(title) in existing:
                skipped += 1
                self.app.q(("status", idx, "дубль — пропущена"))
                self.log(f"↷ [{n}/{total}] «{title[:60]}» — такая тема уже есть, пропускаю")
                continue

            self.app.q(("status", idx, "отправка..."))
            if dry:
                self.log(f"🧪 [{n}/{total}] [ТЕСТ] «{title[:60]}» — публикация не выполняется")
                self.app.q(("status", idx, "тест (без публикации)"))
                created += 1
            else:
                try:
                    tid = create_topic(cfg["access_token"], cfg["api_version"], gid, title, text,
                                       int(cfg.get("from_group", 1)),
                                       int(cfg.get("retries", 3)), float(cfg.get("retry_delay", 5)),
                                       ask_captcha=self._ask_captcha)
                    created += 1
                    existing.add(normalize_title(title))
                    self.app.q(("status", idx, f"создана (id {tid})"))
                    self.log(f"✅ [{n}/{total}] Тема «{title[:60]}» создана (id {tid})")
                except VKError as e:
                    failed += 1
                    self.app.q(("status", idx, f"ошибка {e.code}"))
                    self.log(f"❌ [{n}/{total}] «{title[:60]}» — {e}")
                    if e.code == 5:
                        self.log("❌ Токен недействителен — останавливаюсь. Обновите его в настройках.")
                        break
            self.app.q(("progress", n))

        self.log(f"🏁 Итог: создано {created}, пропущено {skipped}, ошибок {failed}.")

    def _ask_captcha(self, img_url):
        answer_q = queue.Queue()
        self.app.q(("captcha", img_url, answer_q))
        try:
            return answer_q.get(timeout=300)
        except queue.Empty:
            return None


# ----------------------------- окно настроек -----------------------------

class SettingsWindow(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.cfg = dict(app.cfg)
        self.widgets = {}
        self.title(f"Настройки — {APP_NAME}")
        self.geometry("760x690")
        self.configure(bg=BG)
        self.transient(app.root)
        self.grab_set()

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=10, pady=(10, 6))
        t1, t2, t3 = ttk.Frame(nb, padding=14), ttk.Frame(nb, padding=14), ttk.Frame(nb, padding=14)
        nb.add(t1, text="Основные")
        nb.add(t2, text="Публикация и паузы")
        nb.add(t3, text="Обновления")

        self._build_main_tab(t1)
        self._build_publish_tab(t2)
        self._build_update_tab(t3)

        bottom = ttk.Frame(self, padding=(14, 0, 14, 12))
        bottom.pack(fill="x")
        ttk.Button(bottom, text="Сохранить", command=self._save,
                   style="Accent.TButton", cursor="hand2").pack(side="right", padx=4)
        ttk.Button(bottom, text="Отмена", command=self.destroy,
                   cursor="hand2").pack(side="right")

    def _entry(self, parent, row, key, label, show=None, width=44, stretch=True):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="nw", pady=4)
        var = tk.StringVar(value=str(self.cfg.get(key, "")))
        ent = ttk.Entry(parent, textvariable=var, width=width, show=show)
        ent.grid(row=row, column=1, columnspan=2, sticky="we" if stretch else "w",
                 pady=4, padx=(10, 0))
        attach_paste_menu(ent)
        self.widgets[key] = ("entry", var)
        return ent

    def _combo(self, parent, row, key, label, values):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=4)
        var = tk.StringVar(value=str(self.cfg.get(key, "")))
        cb = ttk.Combobox(parent, textvariable=var, values=values, state="readonly", width=40)
        cb.grid(row=row, column=1, columnspan=2, sticky="w", pady=4, padx=(10, 0))
        self.widgets[key] = ("combo", var)

    def _bool(self, parent, row, key, label):
        var = tk.BooleanVar(value=bool(self.cfg.get(key)))
        ttk.Checkbutton(parent, text=label, variable=var).grid(
            row=row, column=0, columnspan=3, sticky="w", pady=3)
        self.widgets[key] = ("bool", var)

    def _hint(self, parent, row, text):
        ttk.Label(parent, text=text, foreground=MUTED, wraplength=580,
                  justify="left", style="Muted.TLabel").grid(
            row=row, column=0, columnspan=3, sticky="w", pady=(0, 6))

    def _build_main_tab(self, t):
        t.columnconfigure(1, weight=1)
        tok = self._entry(t, 0, "access_token", "Access token:", show="•", width=52)
        ttk.Button(t, text="показать", width=10,
                   command=lambda: tok.configure(show="" if tok.cget("show") else "•"),
                   cursor="hand2").grid(row=0, column=3, padx=(4, 0))
        self._hint(t, 1, "Токен пользователя — администратора группы. Как получить — см. подсказку ниже.")

        ttk.Label(t, text="ID приложения (Standalone):").grid(row=2, column=0, sticky="w", pady=4)
        appid_var = tk.StringVar()
        self.widgets["__appid"] = ("entry", appid_var)
        _appid_ent = ttk.Entry(t, textvariable=appid_var, width=22)
        _appid_ent.grid(row=2, column=1, sticky="w", pady=4, padx=(10, 0))
        attach_paste_menu(_appid_ent)
        ttk.Button(t, text="Получить токен ↗", command=self._open_oauth,
                   cursor="hand2").grid(row=2, column=2, sticky="w", padx=6)
        self._hint(t, 3, "Создайте Standalone-приложение: vk.com/apps?act=manage → «Создать» → тип «Standalone». "
                         "Затем нажмите «Получить токен», разрешите доступ и скопируйте access_token из "
                         "адресной строки (blank.html#access_token=...) в поле выше. Вы должны быть "
                         "администратором группы, а в группе должен быть включён раздел «Обсуждения».")

        self._entry(t, 4, "group", "Группа:", width=52)
        self._hint(t, 5, "ID, короткое имя или ссылка: 243969945 / vk.com/club243969945 / vk.com/board243969945 / short_name")

        self._entry(t, 6, "api_version", "Версия API:", width=12, stretch=False)
        self._entry(t, 7, "file_path", "Файл с темами:", width=52)
        ttk.Button(t, text="Обзор...", command=self._browse, cursor="hand2").grid(row=7, column=3, padx=(4, 0))

        self._entry(t, 8, "delimiter", "Разделитель пары:", width=10, stretch=False)
        self._entry(t, 9, "record_delimiter", "Разделитель записей:", width=10, stretch=False)
        self._hint(t, 10, "Пусто = весь файл одна цепочка «Заголовок;Текст;Заголовок;Текст;...». "
                          "Укажите \\n — каждая строка файла станет отдельной записью вида «Заголовок;Текст». "
                          "Можно указать любую метку (например |||) — тогда записи разделяются ей, а внутри "
                          "записи текст может содержать и «;», и переносы строк.")
        self._combo(t, 11, "encoding", "Кодировка файла:", ["авто", "utf-8", "cp1251", "utf-16"])

    def _build_publish_tab(self, t):
        t.columnconfigure(1, weight=1)
        self._entry(t, 0, "delay_min", "Пауза между темами, мин (сек):", width=10, stretch=False)
        self._entry(t, 1, "delay_max", "Пауза между темами, макс (сек):", width=10, stretch=False)
        self._hint(t, 2, "Перед каждой публикацией выбирается случайная пауза в диапазоне от минимума до максимума.")
        self._entry(t, 3, "start_delay", "Пауза перед стартом (сек):", width=10, stretch=False)
        self._entry(t, 4, "retries", "Повторов при ошибке:", width=10, stretch=False)
        self._entry(t, 5, "retry_delay", "Пауза между повторами (сек):", width=10, stretch=False)

        ttk.Label(t, text="Создавать темы:").grid(row=6, column=0, sticky="w", pady=4)
        fg = int(self.cfg.get("from_group", 1) or 0)
        fg_var = tk.StringVar(value=("1 — от имени группы" if fg == 1 else "0 — от имени пользователя"))
        ttk.Combobox(t, textvariable=fg_var, state="readonly", width=40,
                     values=["1 — от имени группы", "0 — от имени пользователя"]
                     ).grid(row=6, column=1, columnspan=2, sticky="w", padx=(10, 0))
        self.widgets["from_group"] = ("combo", fg_var)

        self._entry(t, 7, "max_title_len", "Макс. длина заголовка:", width=10, stretch=False)
        self._entry(t, 8, "max_text_len", "Макс. длина текста:", width=10, stretch=False)
        self._combo(t, 9, "too_long_action", "Если длиннее:", ["обрезать", "пропускать"])
        self._entry(t, 10, "limit", "Максимум тем за запуск (0 — все):", width=10, stretch=False)
        self._bool(t, 11, "skip_duplicates", "Пропускать темы, если тема с таким заголовком уже существует")
        self._bool(t, 12, "shuffle", "Публиковать темы в случайном порядке")
        self._bool(t, 13, "dry_run", "Тестовый режим (не публиковать, только имитация)")
        self._bool(t, 14, "log_to_file", "Дублировать журнал в файл poster.log")

    def _build_update_tab(self, t):
        t.columnconfigure(1, weight=1)
        self._entry(t, 0, "update_url", "Ссылка на update.json:", width=52)
        self._hint(t, 1, 'Разместите в интернете JSON вида:\n'
                   '{"version": "1.0.1", "url": "https://.../vk_board_poster.py", "notes": "что нового"}\n'
                   'и вставьте сюда прямую (raw) ссылку на него. Когда версия в файле станет больше текущей — '
                   'приложение предложит скачать файл по «url» и заменит сама себя.')
        self._bool(t, 2, "check_updates_on_start", "Проверять обновления при запуске")
        self._bool(t, 3, "auto_install_updates", "Устанавливать обновления без вопросов (тихо)")
        ttk.Label(t, text=f"Текущая версия: {APP_VERSION}", style="Muted.TLabel"
                  ).grid(row=4, column=0, columnspan=3, sticky="w", pady=8)

    def _open_oauth(self):
        app_id = str(self.widgets["__appid"][1].get()).strip()
        if not app_id.isdigit():
            messagebox.showwarning(APP_NAME, "Введите ID вашего Standalone-приложения.", parent=self)
            return
        webbrowser.open(
            f"https://oauth.vk.com/authorize?client_id={app_id}"
            f"&display=page&redirect_uri=https://oauth.vk.com/blank.html"
            f"&scope=manage,groups,offline&response_type=token"
            f"&v={self.cfg.get('api_version', '5.199')}")

    def _browse(self):
        p = filedialog.askopenfilename(parent=self, title="Файл с темами",
                                       filetypes=[("Текстовые файлы", "*.txt"), ("Все файлы", "*.*")])
        if p:
            self.widgets["file_path"][1].set(p)

    def _save(self):
        cfg = dict(self.cfg)
        for key, (kind, var) in self.widgets.items():
            if key.startswith("_"):
                continue
            v = var.get()
            if kind == "bool":
                cfg[key] = bool(v)
            elif key in INT_KEYS:
                try:
                    cfg[key] = int(float(str(v).replace(",", ".")))
                except ValueError:
                    cfg[key] = DEFAULT_CONFIG[key]
            elif key in FLOAT_KEYS:
                try:
                    cfg[key] = float(str(v).replace(",", "."))
                except ValueError:
                    cfg[key] = DEFAULT_CONFIG[key]
            elif key == "from_group":
                cfg[key] = 1 if str(v).startswith("1") else 0
            else:
                cfg[key] = str(v).strip()
        self.app.cfg = cfg
        save_config(cfg)
        self.app._refresh_status()
        self.destroy()


# ----------------------------- главное окно -----------------------------

class App:
    def __init__(self, root):
        self.root = root
        self.cfg = load_config()
        self.topics = []
        self.worker = None
        self.stop_event = threading.Event()
        self.ui_queue = queue.Queue()

        root.title(f"{APP_NAME} v{APP_VERSION} — автопубликация обсуждений ВКонтакте")
        root.geometry("960x700")
        root.minsize(820, 600)

        self._build_ui()
        self._refresh_status()
        self._log(f"{APP_NAME} v{APP_VERSION} запущен. Конигурация: {CONFIG_PATH}")

        root.after(120, self._poll)

        if self.cfg.get("file_path") and os.path.exists(self.cfg["file_path"]):
            self.load_file(self.cfg["file_path"], silent=True)
        if self.cfg.get("check_updates_on_start"):
            threading.Thread(target=_check_updates_job, args=(self, True), daemon=True).start()

    def _build_ui(self):
        # ---------- шапка ----------
        header = card(self.root)
        header.pack(fill="x", padx=14, pady=(14, 10))
        left = tk.Frame(header, bg=CARD)
        left.pack(side="left", padx=18, pady=12)
        tk.Label(left, text="Maksimka", bg=CARD, fg=TEXT,
                 font=(FONT, 18, "bold")).pack(anchor="w")
        tk.Label(left, text="автопубликация обсуждений ВКонтакте",
                 bg=CARD, fg=MUTED, font=(FONT, 9)).pack(anchor="w")
        pill = tk.Label(header, text=f"v{APP_VERSION}", bg=SEL_BG, fg=ACCENT,
                        font=(FONT, 9, "bold"), padx=10, pady=4)
        pill.place(relx=1.0, rely=0.5, anchor="e", x=-16)

        # ---------- кнопки ----------
        bar = tk.Frame(self.root, bg=BG)
        bar.pack(fill="x", padx=14, pady=(0, 10))
        self.btn_load = ttk.Button(bar, text="📂  Загрузить файл", command=self.on_load, cursor="hand2")
        self.btn_start = ttk.Button(bar, text="▶  Добавить обсуждения", command=self.on_start,
                                    style="Accent.TButton", cursor="hand2")
        self.btn_stop = ttk.Button(bar, text="■  Стоп", command=self.on_stop,
                                   state="disabled", style="Danger.TButton", cursor="hand2")
        self.btn_settings = ttk.Button(bar, text="⚙  Настройки", command=self.on_settings, cursor="hand2")
        self.btn_update = ttk.Button(bar, text="🔄  Проверить обновления", command=self.on_check_updates, cursor="hand2")
        for b in (self.btn_load, self.btn_start, self.btn_stop, self.btn_settings, self.btn_update):
            b.pack(side="left", padx=(0, 8))

        # ---------- статус ----------
        self.status_var = tk.StringVar()
        self.group_var = tk.StringVar()
        tk.Label(self.root, textvariable=self.status_var, bg=BG, fg=FG2,
                 font=(FONT, 9)).pack(fill="x", padx=16)
        tk.Label(self.root, textvariable=self.group_var, bg=BG, fg=ACCENT,
                 font=(FONT, 9, "bold")).pack(fill="x", padx=16, pady=(2, 0))

        # ---------- таблица тем ----------
        tree_card = card(self.root)
        tree_card.pack(fill="both", expand=True, padx=14, pady=(10, 8))
        cols = ("num", "title", "len", "status")
        self.tree = ttk.Treeview(tree_card, columns=cols, show="headings",
                                 height=10, style="Card.Treeview")
        for cid, text, width, anchor in (("num", "#", 44, "e"),
                                         ("title", "Заголовок темы", 470, "w"),
                                         ("len", "Символов", 80, "e"),
                                         ("status", "Статус", 170, "w")):
            self.tree.heading(cid, text=text)
            self.tree.column(cid, width=width, anchor=anchor)
        self.tree.tag_configure("run", foreground=ACCENT)
        self.tree.tag_configure("ok", foreground=SUCCESS)
        self.tree.tag_configure("err", foreground=DANGER)
        self.tree.tag_configure("warn", foreground=WARN)
        self.tree.tag_configure("even", background="#F7F9FB")
        self.tree.tag_configure("odd", background=CARD)
        vsb = ttk.Scrollbar(tree_card, orient="vertical", command=self.tree.yview,
                            style="Card.Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew", padx=(2, 0), pady=2)
        vsb.grid(row=0, column=1, sticky="ns", pady=2, padx=(0, 2))
        tree_card.grid_rowconfigure(0, weight=1)
        tree_card.grid_columnconfigure(0, weight=1)
        self.tree.bind("<Double-1>", self.on_preview)

        # ---------- прогресс ----------
        self.progress = ttk.Progressbar(self.root, style="Accent.Horizontal.TProgressbar",
                                        mode="determinate", maximum=1)
        self.progress.pack(fill="x", padx=16, pady=(0, 8))

        # ---------- журнал ----------
        log_card = card(self.root)
        log_card.pack(fill="x", padx=14, pady=(0, 14))
        self.log_text = tk.Text(log_card, height=9, state="disabled", wrap="word",
                                bg=CARD, fg="#3C4450", borderwidth=0, highlightthickness=0,
                                font=("Consolas", 9), padx=10, pady=8)
        for tag, color in (("time", MUTED), ("info", "#3C4450"), ("ok", SUCCESS),
                           ("err", DANGER), ("warn", WARN)):
            self.log_text.tag_configure(tag, foreground=color)
        lsb = ttk.Scrollbar(log_card, orient="vertical", command=self.log_text.yview,
                            style="Card.Vertical.TScrollbar")
        self.log_text.configure(yscrollcommand=lsb.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        lsb.pack(side="right", fill="y")

    def q(self, msg):
        self.ui_queue.put(msg)

    # --- действия ---
    def on_load(self):
        path = filedialog.askopenfilename(
            title="Выберите файл с темами",
            filetypes=[("Текстовые файлы", "*.txt"), ("Все файлы", "*.*")],
            initialdir=os.path.dirname(self.cfg.get("file_path") or SCRIPT_DIR) or ".")
        if path:
            self.load_file(path)

    def load_file(self, path, silent=False):
        try:
            text = read_text_file(path, self.cfg.get("encoding", "авто"))
        except Exception as e:
            if not silent:
                messagebox.showerror(APP_NAME, f"Не удалось прочитать файл:\n{e}")
            self._log(f"❌ Ошибка чтения файла: {e}")
            return
        topics, warnings = parse_topics(
            text, self.cfg.get("delimiter", ";"), self.cfg.get("record_delimiter", ""),
            int(self.cfg.get("max_title_len", 255)), int(self.cfg.get("max_text_len", 4096)),
            self.cfg.get("too_long_action", "обрезать"))
        self.cfg["file_path"] = path
        save_config(self.cfg)
        self.topics = topics
        self._fill_tree()
        self._log(f"📂 Файл: {path}")
        self._log(f"Найдено тем: {len(topics)}")
        for w in warnings:
            self._log("⚠ " + w)
        if not topics and not silent:
            messagebox.showwarning(APP_NAME,
                "В файле не найдено ни одной темы.\n\nФормат: Заголовок;Текст;Заголовок;Текст;...\n"
                "(разделители можно изменить в настройках)")
        self._refresh_status()

    def on_start(self):
        if self.worker and self.worker.is_alive():
            messagebox.showwarning(APP_NAME, "Публикация уже запущена.")
            return
        if not str(self.cfg.get("access_token", "")).strip():
            messagebox.showwarning(APP_NAME, "Не задан access token.\nОткройте Настройки → Основные.")
            return
        if not str(self.cfg.get("group", "")).strip():
            messagebox.showwarning(APP_NAME, "Не указана группа.\nОткройте Настройки → Основные.")
            return
        if not self.topics and self.cfg.get("file_path") and os.path.exists(self.cfg["file_path"]):
            self.load_file(self.cfg["file_path"], silent=True)
        if not self.topics:
            messagebox.showwarning(APP_NAME, "Нет тем — сначала загрузите файл.")
            return

        plan = list(enumerate(self.topics))
        if self.cfg.get("shuffle"):
            random.shuffle(plan)
        try:
            limit = int(self.cfg.get("limit", 0) or 0)
        except ValueError:
            limit = 0
        if limit > 0:
            plan = plan[:limit]

        for i, _ in plan:
            try:
                self.tree.set(str(i), "status", "в очереди")
                self.tree.item(str(i), tags=("run", "even" if i % 2 == 0 else "odd"))
            except tk.TclError:
                pass

        self.stop_event.clear()
        self.progress["maximum"] = max(len(plan), 1)
        self.progress["value"] = 0
        self.btn_start["state"] = "disabled"
        self.btn_load["state"] = "disabled"
        self.btn_stop["state"] = "normal"
        self._log(f"▶ Старт: к публикации {len(plan)} тем.")
        self.worker = Worker(self, plan)
        self.worker.start()

    def on_stop(self):
        self.stop_event.set()
        self._log("⏹ Запрошена остановка — завершу после текущей темы...")

    def on_settings(self):
        self._settings = SettingsWindow(self)

    def on_check_updates(self):
        threading.Thread(target=_check_updates_job, args=(self, False), daemon=True).start()

    def on_preview(self, _event):
        sel = self.tree.selection()
        if not sel:
            return
        try:
            idx = int(sel[0])
        except ValueError:
            return
        if idx >= len(self.topics):
            return
        t = self.topics[idx]
        win = tk.Toplevel(self.root)
        win.title(f"Тема #{idx + 1}: {t['title'][:60]}")
        win.configure(bg=BG)
        body = card(win)
        body.pack(fill="both", expand=True, padx=12, pady=12)
        txt = tk.Text(body, wrap="word", width=88, height=26, bg=CARD, fg=TEXT,
                      borderwidth=0, highlightthickness=0, font=(FONT, 10), padx=12, pady=10)
        txt.pack(fill="both", expand=True)
        txt.insert("1.0", f"ЗАГОЛОВОК ({len(t['title'])} симв.):\n{t['title']}\n\n"
                          f"ТЕКСТ ({len(t['text'])} симв.):\n{t['text']}")
        txt.configure(state="disabled")

    # --- служебное ---
    def _fill_tree(self):
        self.tree.delete(*self.tree.get_children())
        for i, t in enumerate(self.topics):
            stripe = "even" if i % 2 == 0 else "odd"
            self.tree.insert("", "end", iid=str(i),
                             values=(i + 1, t["title"], len(t["text"]), "—"),
                             tags=(stripe,))
        self.progress["maximum"] = max(len(self.topics), 1)
        self.progress["value"] = 0

    @staticmethod
    def _status_tag(text):
        t = str(text)
        if t.startswith("создана"):
            return "ok"
        if t.startswith("ошибка"):
            return "err"
        if t.startswith("дубль"):
            return "warn"
        return "run"

    def _refresh_status(self):
        token_ok = bool(str(self.cfg.get("access_token", "")).strip())
        self.status_var.set(
            f"Токен: {'✓' if token_ok else '✗ не задан (Настройки)'}   •   "
            f"Группа: {self.cfg.get('group') or 'не указана'}   •   "
            f"Файл: {os.path.basename(str(self.cfg.get('file_path')) or '—')}   •   "
            f"Тем загружено: {len(self.topics)}")

    def _log(self, text):
        t = str(text)
        if t.startswith("✅"):
            tag = "ok"
        elif t.startswith("❌") or t.startswith("Критическая"):
            tag = "err"
        elif t.startswith("⚠"):
            tag = "warn"
        else:
            tag = "info"
        self.log_text.configure(state="normal")
        self.log_text.insert("end", f"{time.strftime('%H:%M:%S')}  ", "time")
        self.log_text.insert("end", t + "\n", tag)
        self.log_text.see("end")
        self.log_text.configure(state="disabled")
        if self.cfg.get("log_to_file"):
            try:
                with open(LOG_PATH, "a", encoding="utf-8") as f:
                    f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {text}\n")
            except OSError:
                pass

    def _poll(self):
        try:
            while True:
                msg = self.ui_queue.get_nowait()
                kind = msg[0]
                if kind == "log":
                    self._log(msg[1])
                elif kind == "status":
                    try:
                        stripe = "even" if int(msg[1]) % 2 == 0 else "odd"
                        self.tree.item(str(msg[1]), tags=(self._status_tag(msg[2]), stripe))
                        self.tree.set(str(msg[1]), "status", msg[2])
                    except tk.TclError:
                        pass
                elif kind == "progress":
                    self.progress["value"] = msg[1]
                elif kind == "groupinfo":
                    self.group_var.set(msg[1])
                elif kind == "captcha":
                    _, img_url, answer_q = msg
                    if img_url:
                        webbrowser.open(img_url)
                    key = simpledialog.askstring(
                        "Капча VK",
                        "Картинка капчи открылась в браузере.\nВведите символы с картинки:",
                        parent=self.root)
                    answer_q.put(key or "")
                elif kind == "ask_update":
                    self._ask_update(msg[1])
                elif kind == "ask_restart":
                    if messagebox.askyesno(APP_NAME, "Обновление установлено.\nПерезапустить приложение сейчас?"):
                        self.root.destroy()
                        restart_app()
                elif kind == "exit_app":
                    self.root.destroy()
                    os._exit(0)
                elif kind == "done":
                    self.btn_start["state"] = "normal"
                    self.btn_load["state"] = "normal"
                    self.btn_stop["state"] = "disabled"
                    self._refresh_status()
        except queue.Empty:
            pass
        self.root.after(120, self._poll)

    def _ask_update(self, info):
        notes = str(info.get("notes", ""))
        if not messagebox.askyesno(
                APP_NAME,
                f"Доступна новая версия: {info.get('version', '?')} (у вас {APP_VERSION}).\n\n"
                f"{notes}\n\nСкачать и установить обновление?"):
            self._log("Обновление отложено.")
            return
        threading.Thread(target=_download_update_job, args=(self, info), daemon=True).start()


def main():
    root = tk.Tk()
    setup_styles(root)
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()