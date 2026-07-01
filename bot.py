import os
import logging
import threading
import asyncio
import time
from datetime import datetime, timezone
from flask import Flask, request, jsonify
from telegram import Bot, Update
from telegram.ext import Application, CommandHandler, ContextTypes
from telegram.error import TelegramError
import mysql.connector
import requests

# ========== НАСТРОЙКИ ==========
BOT_TOKEN = '8934556020:AAFk9KK2uSTzFudMxuSAgHR2-lHLnaDpr8Y'
CHAT_IDS = [-1003900749961, -1003610385109]
DB_CONFIG = {
    'host': '185.207.214.14',
    'port': 3306,
    'user': 'u755_pQBYh3KvtW',
    'password': 'YEt25QzE@r3RpTW7^VtL@Fxp',
    'database': 's755_main'
}
SECRET_KEY = 'super_secret_key_for_webhook'

FLAG_HIERARCHY = ['z', 'bo', 'bp', 'bq', 'br', 'bv']
FLAG_LEVELS = {'bv':1,'br':2,'bq':3,'bp':4,'bo':5,'z':6}
DEFAULT_POSTS = {
    'z': 'Владелец проекта',
    'bo': 'Главный администратор',
    'bp': 'Заместитель ГА',
    'bq': 'Куратор',
    'br': 'Администратор',
    'bv': 'Хелпер'
}

start_time = time.time()

application = Application.builder().token(BOT_TOKEN).build()
bot = application.bot

# ========== БД ==========
def get_db_connection():
    return mysql.connector.connect(**DB_CONFIG)

# ========== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ==========
def update_telegram_username(telegram_id, username):
    if not username:
        return
    clean_username = username.lstrip('@')
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE admin_telegram SET username = %s WHERE telegram_id = %s", (clean_username, telegram_id))
    conn.commit()
    cursor.close()
    conn.close()

def get_steamid_by_admin_id(admin_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT steamid FROM as_admins WHERE id = %s", (admin_id,))
    row = cursor.fetchone()
    cursor.close()
    conn.close()
    return row[0] if row else None

def get_steam_name(steamid64):
    if not steamid64:
        return "Неизвестный"
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM as_admins WHERE steamid = %s", (steamid64,))
    row = cursor.fetchone()
    if row and row[0]:
        cursor.close()
        conn.close()
        return row[0]
    cursor.close()
    conn.close()
    try:
        r = requests.get(f"http://localhost/steam-proxy.php?steamid={steamid64}", timeout=5)
        data = r.json()
        if data and 'nick' in data:
            nick = data['nick']
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute("UPDATE as_admins SET name = %s WHERE steamid = %s", (nick, steamid64))
            conn.commit()
            cursor.close()
            conn.close()
            return nick
    except Exception as e:
        logging.warning(f"Steam proxy failed: {e}")
    return steamid64

def get_admin_name(admin_id):
    steamid64 = get_steamid_by_admin_id(admin_id)
    return get_steam_name(steamid64) if steamid64 else "Неизвестный"

def get_telegram_info(admin_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT telegram_id, username FROM admin_telegram WHERE id = %s", (admin_id,))
    row = cursor.fetchone()
    cursor.close()
    conn.close()
    return row if row else None

def get_admin_info(admin_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    info = {}
    cursor.execute("SELECT flags FROM as_admins_servers WHERE admin_id = %s", (admin_id,))
    row = cursor.fetchone()
    if row:
        info['flag'] = row['flags']
        cursor.execute("SELECT custom_post FROM admin_posts WHERE admin_id = %s", (admin_id,))
        post_row = cursor.fetchone()
        info['custom_post'] = post_row['custom_post'] if post_row else None
        cursor.execute("SELECT warns, reprimands FROM admin_warnings WHERE admin_id = %s", (admin_id,))
        warn_row = cursor.fetchone()
        if warn_row:
            info['warns'] = warn_row['warns']
            info['reprimands'] = warn_row['reprimands']
        else:
            info['warns'] = 0
            info['reprimands'] = 0
    else:
        info['flag'] = None
    cursor.close()
    conn.close()
    return info

def resolve_admin_id(identifier):
    conn = get_db_connection()
    cursor = conn.cursor()
    if identifier.isdigit():
        cursor.execute("SELECT id FROM admin_telegram WHERE telegram_id = %s", (identifier,))
        row = cursor.fetchone()
        if row:
            cursor.close(); conn.close()
            return row[0]
    if identifier.startswith('@'):
        username = identifier[1:]
        cursor.execute("SELECT id FROM admin_telegram WHERE username = %s", (username,))
        row = cursor.fetchone()
        if row:
            cursor.close(); conn.close()
            return row[0]
    cursor.execute("SELECT id FROM as_admins WHERE name = %s LIMIT 1", (identifier,))
    row = cursor.fetchone()
    if row:
        cursor.close(); conn.close()
        return row[0]
    if len(identifier) == 17 and identifier.isdigit():
        cursor.execute("SELECT id FROM as_admins WHERE steamid = %s", (identifier,))
        row = cursor.fetchone()
        if row:
            cursor.close(); conn.close()
            return row[0]
    cursor.close()
    conn.close()
    return None

# ========== КОМАНДЫ ==========
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.message.from_user
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM admin_telegram WHERE telegram_id = %s", (user.id,))
    if cursor.fetchone():
        update_telegram_username(user.id, user.username)
    cursor.close()
    conn.close()
    await update.message.reply_text("Бот администрации Aura-Force. /help для списка команд.")

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.message.from_user
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM admin_telegram WHERE telegram_id = %s", (user.id,))
    row = cursor.fetchone()
    if row:
        update_telegram_username(user.id, user.username)
    cursor.close()
    conn.close()

    if not row:
        await update.message.reply_text(
            "Доступные команды:\n"
            "/admlist - Список администрации сервера\n"
            "/find - Найти администратора\n"
            "/me - Посмотреть информацию об администраторе"
        )
        return

    admin_id = row[0]
    info = get_admin_info(admin_id)
    if not info['flag']:
        await update.message.reply_text("❌ Вы не являетесь администратором.")
        return

    lvl = FLAG_LEVELS.get(info['flag'], 0)
    if lvl < 3:
        await update.message.reply_text(
            "📗 Команды Aura Tools\n"
            "1️⃣ /admlist - Список администрации сервера\n"
            "1️⃣ /find - Найти администратора\n"
            "1️⃣ /me (или: myinfo) - Посмотреть информацию об администраторе"
        )
    else:
        await update.message.reply_text(
            "📗 Команды Aura Tools\n"
            "1️⃣ /admlist - Список администрации сервера\n"
            "1️⃣ /find - Найти администратора\n"
            "1️⃣ /me (или: myinfo) - Посмотреть информацию об администраторе\n"
            "3️⃣ /setpost - Установить должность\n"
            "3️⃣ /setvig - Выдать/Снять выговор администратору\n"
            "3️⃣ /setwarn - Выдать/Снять варн администратору\n"
            "3️⃣ /uplvl - Повысить администратора\n"
            "3️⃣ /setlvl - Установить уровень администратора"
        )

async def ping(update: Update, context: ContextTypes.DEFAULT_TYPE):
    now = datetime.now(timezone.utc)
    msg_time = update.message.date
    delay_ms = int((now - msg_time).total_seconds() * 1000)
    uptime_seconds = int(time.time() - start_time)
    hours = uptime_seconds // 3600
    minutes = (uptime_seconds % 3600) // 60
    await update.message.reply_text(
        f"✅ Бот работает\n\n"
        f"🏷️ Сборка: aura_af12789k (от 01.07.2026)\n"
        f"⏱️ Задержка TG: {delay_ms}мс\n"
        f"⏳ Время работы: {hours}ч, {minutes}мин"
    )

async def getcf(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f"ID этого чата: {update.message.chat_id}")

async def admlist(update: Update, context: ContextTypes.DEFAULT_TYPE):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT admin_id, flags FROM as_admins_servers")
    admins = cursor.fetchall()
    cursor.close(); conn.close()
    if not admins:
        await update.message.reply_text("Список администраторов пуст.")
        return
    lines = ["📋 <b>Список администрации:</b>"]
    for a in admins:
        name = get_admin_name(a['admin_id'])
        info = get_admin_info(a['admin_id'])
        post = info['custom_post'] if info['custom_post'] else DEFAULT_POSTS.get(a['flags'], a['flags'])
        warns = info['warns']
        reps = info['reprimands']
        lines.append(f"<b>{name}</b> — {post} (Выговоры: {reps}/3, Варны: {warns}/2)")
    await update.message.reply_text("\n".join(lines), parse_mode='HTML')

async def find(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("⚠️ /find [ник/ID/@username]")
        return
    identifier = context.args[0]
    admin_id = resolve_admin_id(identifier)
    if not admin_id:
        await update.message.reply_text("Администратор не найден.")
        return
    info = get_admin_info(admin_id)
    if not info['flag']:
        await update.message.reply_text("Администратор не найден.")
        return
    name = get_admin_name(admin_id)
    post = info['custom_post'] if info['custom_post'] else DEFAULT_POSTS.get(info['flag'], info['flag'])
    lvl = FLAG_LEVELS.get(info['flag'], '?')
    warns = info['warns']
    reps = info['reprimands']
    await update.message.reply_text(
        f"🅰️ Администратор {name}\n"
        f"🌍 Сервер: Aura-Force Public [№1]\n\n"
        f"⭐️ Уровень админки: {lvl} LVL\n"
        f"🎖️ Должность: {post}\n\n"
        f"‼️ Выговоры: {reps}/3\n"
        f"⚠️ Предупреждения: {warns}/2",
        parse_mode='HTML'
    )

async def me(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.message.from_user
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM admin_telegram WHERE telegram_id = %s", (user.id,))
    row = cursor.fetchone()
    if row:
        update_telegram_username(user.id, user.username)
    cursor.close()
    conn.close()
    if not row:
        await update.message.reply_text("Вы не привязаны к администратору.")
        return
    admin_id = row[0]
    info = get_admin_info(admin_id)
    if not info['flag']:
        await update.message.reply_text("Вы не являетесь администратором.")
        return
    name = get_admin_name(admin_id)
    post = info['custom_post'] if info['custom_post'] else DEFAULT_POSTS.get(info['flag'], info['flag'])
    lvl = FLAG_LEVELS.get(info['flag'], '?')
    warns = info['warns']
    reps = info['reprimands']
    await update.message.reply_text(
        f"🅰️ Администратор {name}\n"
        f"🌍 Сервер: Aura-Force Public [№1]\n\n"
        f"⭐️ Уровень админки: {lvl} LVL\n"
        f"🎖️ Должность: {post}\n\n"
        f"‼️ Выговоры: {reps}/3\n"
        f"⚠️ Предупреждения: {warns}/2",
        parse_mode='HTML'
    )

async def setpost(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.message.from_user
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM admin_telegram WHERE telegram_id = %s", (user.id,))
    row = cursor.fetchone()
    if row:
        update_telegram_username(user.id, user.username)
    if not row:
        await update.message.reply_text("Вы не привязаны.")
        cursor.close(); conn.close()
        return
    admin_id = row[0]
    info = get_admin_info(admin_id)
    if info['flag'] not in ['z','bo','bp','bq']:
        await update.message.reply_text("Недостаточно прав.")
        cursor.close(); conn.close()
        return
    if len(context.args) < 2:
        await update.message.reply_text("📗 /setpost [ник/ID] [должность]")
        cursor.close(); conn.close()
        return
    target_identifier = context.args[0]
    new_post = ' '.join(context.args[1:])
    target_id = resolve_admin_id(target_identifier)
    if not target_id:
        await update.message.reply_text("Цель не найдена.")
        cursor.close(); conn.close()
        return
    cursor.execute("INSERT INTO admin_posts (admin_id, custom_post) VALUES (%s, %s) ON DUPLICATE KEY UPDATE custom_post = %s",
                   (target_id, new_post, new_post))
    conn.commit()
    cursor.close(); conn.close()
    await update.message.reply_text(f"✅ Должность для {get_admin_name(target_id)} установлена: {new_post}")

async def setvig(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await handle_warn_reprimand(update, context, 'reprimand')

async def setwarn(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await handle_warn_reprimand(update, context, 'warn')

async def handle_warn_reprimand(update, context, wtype):
    user = update.message.from_user
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT id FROM admin_telegram WHERE telegram_id = %s", (user.id,))
    row = cursor.fetchone()
    if row:
        update_telegram_username(user.id, user.username)
    if not row:
        await update.message.reply_text("Вы не привязаны.")
        cursor.close(); conn.close()
        return
    admin_id = row['id']
    admin_info = get_admin_info(admin_id)
    if admin_info['flag'] not in ['z','bo','bp','bq']:
        await update.message.reply_text("Недостаточно прав.")
        cursor.close(); conn.close()
        return
    if len(context.args) < 2:
        await update.message.reply_text(f"⚠️ /{'setvig' if wtype=='reprimand' else 'setwarn'} [@ping/NickName] [+1 | -1 | число] [Причина]")
        cursor.close(); conn.close()
        return
    target_identifier = context.args[0]
    change_str = context.args[1]
    reason = ' '.join(context.args[2:]) if len(context.args) > 2 else 'не указано'
    target_id = resolve_admin_id(target_identifier)
    if not target_id:
        await update.message.reply_text("Цель не найдена.")
        cursor.close(); conn.close()
        return
    target_info = get_admin_info(target_id)
    if not target_info['flag']:
        await update.message.reply_text("Цель не является администратором.")
        cursor.close(); conn.close()
        return
    my_level = FLAG_HIERARCHY.index(admin_info['flag'])
    target_level = FLAG_HIERARCHY.index(target_info['flag'])
    if my_level >= target_level:
        await update.message.reply_text("Нельзя применять к равному или вышестоящему.")
        cursor.close(); conn.close()
        return
    if change_str.startswith('+'):
        delta = int(change_str)
    elif change_str.startswith('-'):
        delta = -int(change_str)
    else:
        delta = int(change_str) - (target_info['reprimands'] if wtype=='reprimand' else target_info['warns'])
    cursor.execute("SELECT warns, reprimands FROM admin_warnings WHERE admin_id = %s", (target_id,))
    current = cursor.fetchone()
    if not current:
        cursor.execute("INSERT INTO admin_warnings (admin_id, warns, reprimands) VALUES (%s,0,0)", (target_id,))
        conn.commit()
        cur_warns = 0
        cur_repr = 0
    else:
        cur_warns = current['warns']
        cur_repr = current['reprimands']
    if wtype == 'warn':
        new_val = cur_warns + delta
        if new_val < 0: new_val = 0
        if new_val > 2: new_val = 2
        cursor.execute("UPDATE admin_warnings SET warns = %s WHERE admin_id = %s", (new_val, target_id))
        conn.commit()
        old_val = cur_warns
        new_repr = cur_repr
    else:
        new_val = cur_repr + delta
        if new_val < 0: new_val = 0
        if new_val > 3: new_val = 3
        cursor.execute("UPDATE admin_warnings SET reprimands = %s WHERE admin_id = %s", (new_val, target_id))
        conn.commit()
        old_val = cur_repr
        new_warns = cur_warns
    cursor.close(); conn.close()
    admin_name = get_admin_name(admin_id)
    target_name = get_admin_name(target_id)
    admin_post = admin_info['custom_post'] if admin_info['custom_post'] else DEFAULT_POSTS.get(admin_info['flag'], admin_info['flag'])
    action = "выдал(а)" if delta > 0 else "снял(а)"
    wtype_str = "выговор" if wtype == 'reprimand' else "предупреждение"
    admin_tg = get_telegram_info(admin_id)
    target_tg = get_telegram_info(target_id)
    admin_mention = f"<a href='tg://user?id={admin_tg['telegram_id']}'>{admin_name}</a>" if admin_tg else admin_name
    target_mention = f"<a href='tg://user?id={target_tg['telegram_id']}'>{target_name}</a>" if target_tg else target_name
    text = (f"🧑‍⚖️ {admin_post} {admin_mention} {action} {wtype_str} администратору {target_mention} "
            f"по причине \"{reason}\"\n"
            f"📊 Итоги нарушений:\n"
            f"Предупреждения: {new_warns if wtype=='reprimand' else new_val}/2 (было {cur_warns}/2)\n"
            f"Выговоры: {new_val if wtype=='reprimand' else cur_repr}/3 (было {cur_repr}/3)")
    await update.message.reply_text(text, parse_mode='HTML')

async def uplvl(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.message.from_user
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT id FROM admin_telegram WHERE telegram_id = %s", (user.id,))
    row = cursor.fetchone()
    if row:
        update_telegram_username(user.id, user.username)
    if not row:
        await update.message.reply_text("Вы не привязаны.")
        cursor.close(); conn.close()
        return
    admin_id = row['id']
    admin_info = get_admin_info(admin_id)
    if admin_info['flag'] not in ['z','bo','bp','bq']:
        await update.message.reply_text("Недостаточно прав.")
        cursor.close(); conn.close()
        return
    if not context.args:
        await update.message.reply_text("⚠️ /uplvl [@ping/NickName] [Причина (необяз.)]")
        cursor.close(); conn.close()
        return
    target_identifier = context.args[0]
    reason = ' '.join(context.args[1:]) if len(context.args) > 1 else 'не указано'
    target_id = resolve_admin_id(target_identifier)
    if not target_id:
        await update.message.reply_text("Цель не найдена.")
        cursor.close(); conn.close()
        return
    target_info = get_admin_info(target_id)
    if not target_info['flag']:
        await update.message.reply_text("Цель не администратор.")
        cursor.close(); conn.close()
        return
    my_flag = admin_info['flag']
    my_idx = FLAG_HIERARCHY.index(my_flag)
    target_flag = target_info['flag']
    target_idx = FLAG_HIERARCHY.index(target_flag)
    if my_idx >= target_idx:
        await update.message.reply_text("Нельзя повысить равного или вышестоящего.")
        cursor.close(); conn.close()
        return
    new_idx = target_idx - 1
    if new_idx < 0:
        await update.message.reply_text("Достигнут максимальный уровень.")
        cursor.close(); conn.close()
        return
    if new_idx <= my_idx:
        await update.message.reply_text("Нельзя повысить до своего уровня или выше.")
        cursor.close(); conn.close()
        return
    new_flag = FLAG_HIERARCHY[new_idx]
    cursor.execute("UPDATE as_admins_servers SET flags = %s WHERE admin_id = %s", (new_flag, target_id))
    conn.commit()
    cursor.close(); conn.close()
    admin_name = get_admin_name(admin_id)
    target_name = get_admin_name(target_id)
    new_lvl = FLAG_LEVELS[new_flag]
    admin_tg = get_telegram_info(admin_id)
    target_tg = get_telegram_info(target_id)
    admin_mention = f"<a href='tg://user?id={admin_tg['telegram_id']}'>{admin_name}</a>" if admin_tg else admin_name
    target_mention = f"<a href='tg://user?id={target_tg['telegram_id']}'>{target_name}</a>" if target_tg else target_name
    admin_post = admin_info['custom_post'] if admin_info['custom_post'] else DEFAULT_POSTS.get(admin_info['flag'], admin_info['flag'])
    await update.message.reply_text(
        f"💚 {admin_post} {admin_mention} повысил администратора {target_mention} на {new_lvl}LVL\n"
        f"Причина: {reason}",
        parse_mode='HTML'
    )

async def setlvl(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.message.from_user
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT id FROM admin_telegram WHERE telegram_id = %s", (user.id,))
    row = cursor.fetchone()
    if row:
        update_telegram_username(user.id, user.username)
    if not row:
        await update.message.reply_text("Вы не привязаны.")
        cursor.close(); conn.close()
        return
    admin_id = row['id']
    admin_info = get_admin_info(admin_id)
    if admin_info['flag'] not in ['z','bo','bp','bq']:
        await update.message.reply_text("Недостаточно прав.")
        cursor.close(); conn.close()
        return
    if len(context.args) < 2:
        await update.message.reply_text("⚠️ /setlvl [@ping/ник] [уровень] [причина]")
        cursor.close(); conn.close()
        return
    target_identifier = context.args[0]
    try:
        new_level = int(context.args[1])
    except ValueError:
        await update.message.reply_text("Уровень должен быть числом.")
        cursor.close(); conn.close()
        return
    reason = ' '.join(context.args[2:]) if len(context.args) > 2 else 'не указано'
    target_id = resolve_admin_id(target_identifier)
    if not target_id:
        await update.message.reply_text("Цель не найдена.")
        cursor.close(); conn.close()
        return
    target_info = get_admin_info(target_id)
    if not target_info['flag']:
        await update.message.reply_text("Цель не администратор.")
        cursor.close(); conn.close()
        return
    my_flag = admin_info['flag']
    my_idx = FLAG_HIERARCHY.index(my_flag)
    target_flag = target_info['flag']
    target_idx = FLAG_HIERARCHY.index(target_flag)
    if my_idx >= target_idx:
        await update.message.reply_text("Нельзя изменять равного или вышестоящего.")
        cursor.close(); conn.close()
        return
    if new_level >= FLAG_LEVELS[my_flag]:
        await update.message.reply_text("Нельзя установить уровень выше или равный вашему.")
        cursor.close(); conn.close()
        return
    if new_level < 1 or new_level > 6:
        await update.message.reply_text("Недопустимый уровень (1-6).")
        cursor.close(); conn.close()
        return
    new_flag = None
    for flag, lvl in FLAG_LEVELS.items():
        if lvl == new_level:
            new_flag = flag
            break
    if not new_flag:
        await update.message.reply_text("Не удалось определить флаг для уровня.")
        cursor.close(); conn.close()
        return
    cursor.execute("UPDATE as_admins_servers SET flags = %s WHERE admin_id = %s", (new_flag, target_id))
    conn.commit()
    cursor.close(); conn.close()
    admin_name = get_admin_name(admin_id)
    target_name = get_admin_name(target_id)
    admin_tg = get_telegram_info(admin_id)
    target_tg = get_telegram_info(target_id)
    admin_mention = f"<a href='tg://user?id={admin_tg['telegram_id']}'>{admin_name}</a>" if admin_tg else admin_name
    target_mention = f"<a href='tg://user?id={target_tg['telegram_id']}'>{target_name}</a>" if target_tg else target_name
    admin_post = admin_info['custom_post'] if admin_info['custom_post'] else DEFAULT_POSTS.get(admin_info['flag'], admin_info['flag'])
    await update.message.reply_text(
        f"💚 {admin_post} {admin_mention} установил {new_level}LVL администратора {target_mention}\n"
        f"Причина: {reason}",
        parse_mode='HTML'
    )

# ========== ВЕБ-ХУК ДЛЯ КИКА (исправлен) ==========
app = Flask(__name__)

@app.route('/kick', methods=['POST'])
def kick_endpoint():
    data = request.json
    if data.get('secret') != SECRET_KEY:
        return jsonify({'error': 'Unauthorized'}), 403

    async def kick():
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("""
                SELECT at.telegram_id
                FROM admin_telegram at
                JOIN as_admins a ON at.admin_id = a.id
                WHERE a.steamid = %s
            """, (data['removed_steamid'],))
            row = cursor.fetchone()
            if not row:
                return False, "Telegram ID не найден"
            tg_id = row['telegram_id']
            for chat_id in CHAT_IDS:
                try:
                    await bot.ban_chat_member(chat_id=chat_id, user_id=tg_id)
                    await bot.unban_chat_member(chat_id=chat_id, user_id=tg_id)
                except TelegramError as e:
                    logging.warning(f"Kick error: {e}")
            flag = data['removed_flag']
            level = FLAG_LEVELS.get(flag, '?')
            msg = (
                f"🤖 <b>{data['admin_position']}</b> (<a href='tg://user?id={data['admin_nick_tg_id']}'>{data['admin_nick']}</a>) исключил "
                f"<a href='tg://user?id={tg_id}'>{data['removed_nick']}</a> ({flag} / {level}LVL)\n"
                f"Причина: {data['reason']}"
            )
            await bot.send_message(chat_id=CHAT_IDS[0], text=msg, parse_mode='HTML')
            return True, "Успешно"
        except Exception as e:
            logging.error(f"Kick error: {e}")
            return False, str(e)
        finally:
            cursor.close()
            conn.close()

    success, msg = asyncio.run(kick())
    return jsonify({'success': success, 'message': msg})

def run_flask():
    app.run(host='0.0.0.0', port=5050)

if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    application.add_handler(CommandHandler('start', start))
    application.add_handler(CommandHandler('help', help_cmd))
    application.add_handler(CommandHandler('ping', ping))
    application.add_handler(CommandHandler('getcf', getcf))
    application.add_handler(CommandHandler('admlist', admlist))
    application.add_handler(CommandHandler('find', find))
    application.add_handler(CommandHandler('me', me))
    application.add_handler(CommandHandler('setpost', setpost))
    application.add_handler(CommandHandler('setvig', setvig))
    application.add_handler(CommandHandler('setwarn', setwarn))
    application.add_handler(CommandHandler('uplvl', uplvl))
    application.add_handler(CommandHandler('setlvl', setlvl))
    threading.Thread(target=run_flask, daemon=True).start()
    print("Бот запущен...")
    application.run_polling()