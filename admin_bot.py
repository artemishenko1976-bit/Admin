import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes
from database import init_db, get_db, get_user_username, is_boss, is_admin, is_temp_admin
from datetime import datetime, timedelta

TOKEN = "8852471161:AAEsL0EVtXDSoC5dZqn8jwE4HIZUXgznCeY"
BOSS_ID = 8342362734

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_boss(user_id):
        await update.message.reply_text("⛔ Доступ только у BOSS.")
        return
    kb = [
        [InlineKeyboardButton("➕ Выдать наказание", callback_data="issue")],
        [InlineKeyboardButton("📋 Все наказания", callback_data="all_punishments")],
        [InlineKeyboardButton("⏳ Обжалования", callback_data="appeals")],
        [InlineKeyboardButton("👑 Панель Босса", callback_data="boss_panel")],
        [InlineKeyboardButton("📄 Запросы логов", callback_data="log_requests")],
    ]
    await update.message.reply_text("👑 Админ-панель BOSS:", reply_markup=InlineKeyboardMarkup(kb))

async def callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = update.effective_user.id
    if not is_boss(user_id):
        await query.edit_message_text("⛔ Доступ запрещен.")
        return
    data = query.data

    if data == "issue":
        conn = get_db()
        cur = conn.cursor()
        cur.execute('SELECT telegram_id, username FROM users WHERE telegram_id != ?', (BOSS_ID,))
        users = cur.fetchall()
        conn.close()
        kb = []
        for u in users:
            kb.append([InlineKeyboardButton(f"@{u['username']}", callback_data=f"issue_{u['telegram_id']}")])
        kb.append([InlineKeyboardButton("◀️ Назад", callback_data="start")])
        await query.edit_message_text("Выберите игрока:", reply_markup=InlineKeyboardMarkup(kb))

    elif data.startswith("issue_"):
        target = int(data.split('_')[1])
        if target == BOSS_ID:
            await query.edit_message_text("⛔ Невозможно наказать BOSS.")
            return
        context.user_data['target'] = target
        kb = [
            [InlineKeyboardButton("🚬 Не курить", callback_data="type_not_smoke")],
            [InlineKeyboardButton("🚶 Не идти до Влада", callback_data="type_not_vlad")],
            [InlineKeyboardButton("🔨 Бан", callback_data="type_ban")],
        ]
        await query.edit_message_text("Выберите тип:", reply_markup=InlineKeyboardMarkup(kb))

    elif data.startswith("type_"):
        ptype = data.split('_')[1]
        if ptype == "ban":
            conn = get_db()
            cur = conn.cursor()
            cur.execute('UPDATE users SET is_banned = 1 WHERE telegram_id = ?', (context.user_data['target'],))
            cur.execute('''
                INSERT INTO punishments (user_id, type, duration, issued_by, issued_at, is_active)
                VALUES (?, ?, ?, ?, ?, 1)
            ''', (context.user_data['target'], 'Бан', '∞', user_id, datetime.now().isoformat()))
            conn.commit()
            conn.close()
            await query.edit_message_text("✅ Бан выдан!")
            return
        context.user_data['type'] = ptype
        await query.edit_message_text("Введите срок (например: 3 дня, 1 день, бессрочно):")
        context.user_data['step'] = 'duration'

    elif data == "all_punishments":
        conn = get_db()
        cur = conn.cursor()
        cur.execute('''
            SELECT p.*, u.username FROM punishments p
            JOIN users u ON p.user_id = u.telegram_id
            WHERE p.is_active = 1 ORDER BY p.issued_at DESC LIMIT 20
        ''')
        puns = cur.fetchall()
        conn.close()
        if not puns:
            await query.edit_message_text("Нет наказаний.")
            return
        text = "📋 ВСЕ НАКАЗАНИЯ:\n\n"
        for p in puns:
            text += f"@{p['username']} | {p['type']} | {p['duration']} | выдал: @{get_user_username(p['issued_by'])}\n"
        await query.edit_message_text(text)

    elif data == "appeals":
        conn = get_db()
        cur = conn.cursor()
        cur.execute('''
            SELECT a.*, u.username FROM appeals a
            JOIN users u ON a.user_id = u.telegram_id
            WHERE a.status = 'pending'
        ''')
        appeals = cur.fetchall()
        conn.close()
        if not appeals:
            await query.edit_message_text("Нет обжалований.")
            return
        kb = []
        for a in appeals:
            kb.append([InlineKeyboardButton(f"@{a['username']}", callback_data=f"appeal_{a['id']}")])
        await query.edit_message_text("Выберите обжалование:", reply_markup=InlineKeyboardMarkup(kb))

    elif data.startswith("appeal_"):
        appeal_id = int(data.split('_')[1])
        context.user_data['appeal_id'] = appeal_id
        kb = [
            [InlineKeyboardButton("✅ Одобрить", callback_data="appeal_approve")],
            [InlineKeyboardButton("❌ Отклонить", callback_data="appeal_reject")],
        ]
        await query.edit_message_text("Решение:", reply_markup=InlineKeyboardMarkup(kb))

    elif data == "appeal_approve":
        appeal_id = context.user_data.get('appeal_id')
        conn = get_db()
        cur = conn.cursor()
        cur.execute('SELECT punishment_id, user_id FROM appeals WHERE id = ?', (appeal_id,))
        appeal = cur.fetchone()
        if appeal:
            cur.execute('UPDATE punishments SET is_active = 0 WHERE id = ?', (appeal['punishment_id'],))
            cur.execute('UPDATE users SET is_banned = 0 WHERE telegram_id = ?', (appeal['user_id'],))
            cur.execute('UPDATE appeals SET status = "approved", resolved_by = ?, resolved_at = ? WHERE id = ?',
                        (user_id, datetime.now().isoformat(), appeal_id))
            conn.commit()
            await query.edit_message_text("✅ Обжалование одобрено!")

    elif data == "appeal_reject":
        appeal_id = context.user_data.get('appeal_id')
        conn = get_db()
        cur = conn.cursor()
        cur.execute('UPDATE appeals SET status = "rejected", resolved_by = ?, resolved_at = ? WHERE id = ?',
                    (user_id, datetime.now().isoformat(), appeal_id))
        conn.commit()
        conn.close()
        await query.edit_message_text("❌ Обжалование отклонено.")

    elif data == "boss_panel":
        kb = [
            [InlineKeyboardButton("👥 Временные админы", callback_data="temp_admins")],
            [InlineKeyboardButton("🎫 Управление промокодами", callback_data="manage_promos")],
            [InlineKeyboardButton("◀️ Назад", callback_data="start")],
        ]
        await query.edit_message_text("👑 Панель Босса:", reply_markup=InlineKeyboardMarkup(kb))

    elif data == "temp_admins":
        conn = get_db()
        cur = conn.cursor()
        cur.execute('SELECT * FROM temp_admins WHERE is_active = 1')
        admins = cur.fetchall()
        conn.close()
        text = "Временные админы:\n\n"
        for a in admins:
            text += f"@{get_user_username(a['user_id'])} | до {a['expires_at'][:16]}\n"
        kb = [
            [InlineKeyboardButton("➕ Назначить", callback_data="give_temp")],
            [InlineKeyboardButton("✖️ Отозвать", callback_data="remove_temp")],
        ]
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb))

    elif data == "give_temp":
        conn = get_db()
        cur = conn.cursor()
        cur.execute('SELECT telegram_id, username FROM users WHERE telegram_id != ?', (BOSS_ID,))
        users = cur.fetchall()
        conn.close()
        kb = []
        for u in users:
            kb.append([InlineKeyboardButton(f"@{u['username']}", callback_data=f"give_{u['telegram_id']}")])
        await query.edit_message_text("Выберите игрока:", reply_markup=InlineKeyboardMarkup(kb))

    elif data.startswith("give_"):
        target = int(data.split('_')[1])
        expires = (datetime.now() + timedelta(hours=24)).isoformat()
        conn = get_db()
        cur = conn.cursor()
        cur.execute('''
            INSERT INTO temp_admins (user_id, issued_by, issued_at, expires_at, can_issue, can_create_promo)
            VALUES (?, ?, ?, ?, 1, 1)
        ''', (target, user_id, datetime.now().isoformat(), expires))
        conn.commit()
        conn.close()
        await query.edit_message_text(f"✅ @{get_user_username(target)} назначен на 24 часа!")

    elif data == "remove_temp":
        conn = get_db()
        cur = conn.cursor()
        cur.execute('SELECT id, user_id FROM temp_admins WHERE is_active = 1')
        admins = cur.fetchall()
        conn.close()
        kb = []
        for a in admins:
            kb.append([InlineKeyboardButton(f"@{get_user_username(a['user_id'])}", callback_data=f"remove_{a['id']}")])
        await query.edit_message_text("Выберите:", reply_markup=InlineKeyboardMarkup(kb))

    elif data.startswith("remove_"):
        temp_id = int(data.split('_')[1])
        conn = get_db()
        cur = conn.cursor()
        cur.execute('UPDATE temp_admins SET is_active = 0 WHERE id = ?', (temp_id,))
        conn.commit()
        conn.close()
        await query.edit_message_text("✅ Права отозваны!")

    elif data == "manage_promos":
        conn = get_db()
        cur = conn.cursor()
        cur.execute('SELECT * FROM promocodes WHERE is_active = 1')
        promos = cur.fetchall()
        conn.close()
        text = "🎫 Промокоды:\n\n"
        for p in promos:
            text += f"{p['code']} | {p['used_count']}/{p['max_uses']}\n"
        kb = [
            [InlineKeyboardButton("🗑 Удалить", callback_data="delete_promo")],
            [InlineKeyboardButton("➕ Создать", callback_data="create_promo")],
        ]
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb))

    elif data == "delete_promo":
        conn = get_db()
        cur = conn.cursor()
        cur.execute('SELECT id, code FROM promocodes WHERE is_active = 1')
        promos = cur.fetchall()
        conn.close()
        kb = []
        for p in promos:
            kb.append([InlineKeyboardButton(p['code'], callback_data=f"del_{p['id']}")])
        await query.edit_message_text("Выберите:", reply_markup=InlineKeyboardMarkup(kb))

    elif data.startswith("del_"):
        promo_id = int(data.split('_')[1])
        conn = get_db()
        cur = conn.cursor()
        cur.execute('UPDATE promocodes SET is_active = 0 WHERE id = ?', (promo_id,))
        conn.commit()
        conn.close()
        await query.edit_message_text("✅ Промокод удален!")

    elif data == "create_promo":
        await query.edit_message_text("🎫 Введите название промокода:")
        context.user_data['promo_step'] = 'name'

    elif data == "log_requests":
        conn = get_db()
        cur = conn.cursor()
        cur.execute('''
            SELECT lr.*, u.username FROM log_requests lr
            JOIN users u ON lr.user_id = u.telegram_id
            WHERE lr.status = 'pending'
        ''')
        requests = cur.fetchall()
        conn.close()
        if not requests:
            await query.edit_message_text("Нет запросов.")
            return
        kb = []
        for r in requests:
            kb.append([InlineKeyboardButton(f"@{r['username']} - {r['period_days']} дней", callback_data=f"log_{r['id']}")])
        await query.edit_message_text("Запросы логов:", reply_markup=InlineKeyboardMarkup(kb))

    elif data.startswith("log_"):
        req_id = int(data.split('_')[1])
        conn = get_db()
        cur = conn.cursor()
        cur.execute('SELECT user_id FROM log_requests WHERE id = ?', (req_id,))
        req = cur.fetchone()
        if req:
            cur.execute('UPDATE log_requests SET status = "approved", resolved_by = ?, resolved_at = ? WHERE id = ?',
                        (user_id, datetime.now().isoformat(), req_id))
            conn.commit()
            # Отправляем уведомление пользователю
            await context.bot.send_message(chat_id=req['user_id'], text="✅ Ваш запрос лога одобрен! Ожидайте PDF.")
            await query.edit_message_text("✅ Запрос одобрен!")
        conn.close()

async def message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_boss(user_id):
        return
    text = update.message.text

    # Обработка срока наказания
    if context.user_data.get('step') == 'duration':
        target = context.user_data.get('target')
        ptype = context.user_data.get('type')
        if not target or not ptype:
            return
        conn = get_db()
        cur = conn.cursor()
        cur.execute('''
            INSERT INTO punishments (user_id, type, duration, issued_by, issued_at, is_active)
            VALUES (?, ?, ?, ?, ?, 1)
        ''', (target, ptype, text, user_id, datetime.now().isoformat()))
        conn.commit()
        conn.close()
        context.user_data['step'] = None
        await update.message.reply_text(f"✅ Наказание '{ptype}' выдано!")

    # Создание промокода (BOSS)
    if context.user_data.get('promo_step') == 'name':
        code = text.strip()
        context.user_data['promo_code'] = code
        await update.message.reply_text("Введите тип наказания (Бан/Не курить/Не идти до Влада):")
        context.user_data['promo_step'] = 'type'
        return

    if context.user_data.get('promo_step') == 'type':
        ptype = text
        context.user_data['promo_type'] = ptype
        await update.message.reply_text("Введите действие (remove/reduce) и значение через пробел (например: reduce 30):")
        context.user_data['promo_step'] = 'action'
        return

    if context.user_data.get('promo_step') == 'action':
        parts = text.split()
        if len(parts) != 2:
            await update.message.reply_text("❌ Введите действие и значение через пробел.")
            return
        action, value = parts[0], int(parts[1])
        conn = get_db()
        cur = conn.cursor()
        cur.execute('''
            INSERT INTO promocodes (code, punishment_type, action, action_value, max_uses, created_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (context.user_data['promo_code'], context.user_data['promo_type'], action, value, 5, user_id, datetime.now().isoformat()))
        conn.commit()
        conn.close()
        context.user_data['promo_step'] = None
        await update.message.reply_text(f"✅ Промокод {context.user_data['promo_code']} создан!")

async def main():
    init_db()
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, message_handler))
    print("Админ-бот запущен...")
    await app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())