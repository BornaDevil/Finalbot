import os
import logging
import sqlite3
import traceback
import asyncio
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes

# ---------- تنظیمات ----------
TOKEN = "8913133208:AAHNBNigEz3q3qvLGQlFZ1lSnK3LDrZHdKQ"
MASTER_ADMIN_ID = 6747512673

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ---------- دیتابیس ----------
conn = sqlite3.connect("bot.db", check_same_thread=False)
cursor = conn.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    first_name TEXT,
    username TEXT,
    role TEXT DEFAULT 'user',
    is_blocked INTEGER DEFAULT 0,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    from_user_id INTEGER,
    to_user_id INTEGER,
    message_text TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
)
""")
conn.commit()

# ---------- توابع کمکی ----------
def add_user(user_id, first_name, username, role='user'):
    cursor.execute(
        "INSERT OR IGNORE INTO users (user_id, first_name, username, role) VALUES (?, ?, ?, ?)",
        (user_id, first_name, username, role)
    )
    conn.commit()

def get_user_role(user_id):
    cursor.execute("SELECT role FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    return row[0] if row else 'user'

def set_user_role(user_id, role):
    cursor.execute("UPDATE users SET role = ? WHERE user_id = ?", (role, user_id))
    conn.commit()

def is_user_blocked(user_id):
    cursor.execute("SELECT is_blocked FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    return row is not None and row[0] == 1

def block_user(user_id):
    cursor.execute("UPDATE users SET is_blocked = 1 WHERE user_id = ?", (user_id,))
    conn.commit()

def unblock_user(user_id):
    cursor.execute("UPDATE users SET is_blocked = 0 WHERE user_id = ?", (user_id,))
    conn.commit()

def save_message(from_user_id, to_user_id, text):
    cursor.execute(
        "INSERT INTO messages (from_user_id, to_user_id, message_text) VALUES (?, ?, ?)",
        (from_user_id, to_user_id, text)
    )
    conn.commit()

def get_recent_messages(limit=20):
    cursor.execute(
        "SELECT from_user_id, to_user_id, message_text, created_at FROM messages ORDER BY id DESC LIMIT ?",
        (limit,)
    )
    return cursor.fetchall()

def get_user_info(user_id):
    cursor.execute("SELECT first_name, username FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    return row if row else ("نامشخص", "ندارد")

def get_all_admins():
    cursor.execute("SELECT user_id FROM users WHERE role = 'admin'")
    return [row[0] for row in cursor.fetchall()]

def get_conversation_messages(from_id, to_id):
    """همه پیام‌های بین دو کاربر (هر دو جهت)"""
    cursor.execute("""
        SELECT from_user_id, to_user_id, message_text, created_at
        FROM messages
        WHERE (from_user_id = ? AND to_user_id = ?)
           OR (from_user_id = ? AND to_user_id = ?)
        ORDER BY id ASC
    """, (from_id, to_id, to_id, from_id))
    return cursor.fetchall()

# ---------- هندلر استارت ----------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        user = update.effective_user
        user_id = user.id
        first_name = user.first_name or ""
        username = user.username or ""

        existing_role = get_user_role(user_id)
        if existing_role == 'user':
            add_user(user_id, first_name, username, 'user')
        else:
            cursor.execute(
                "UPDATE users SET first_name = ?, username = ? WHERE user_id = ?",
                (first_name, username, user_id)
            )
            conn.commit()

        args = context.args
        if args:
            try:
                target_id = int(args[0])
                if target_id != user_id:
                    context.user_data['target_user_id'] = target_id
                    await update.message.reply_text(
                        f"🔹 شما در حال ارسال پیام ناشناس به یک کاربر هستید.\n"
                        "📝 پیام خود را بفرستید."
                    )
                    logger.info(f"🔹 کاربر {user_id} در حالت ارسال به {target_id} قرار گرفت.")
                    return
                else:
                    await update.message.reply_text("⚠️ شما نمی‌توانید به خودتان پیام ناشناس بفرستید.")
                    return
            except ValueError:
                pass

        role = get_user_role(user_id)
        is_admin = (role == 'admin' or user_id == MASTER_ADMIN_ID)

        bot_username = (await context.bot.get_me()).username
        link = f"https://t.me/{bot_username}?start={user_id}"

        main_message = (
            f"👋 سلام {first_name}!\n\n"
            f"🔗 لینک اختصاصی شما:\n{link}\n\n"
            "با ارسال این لینک به دیگران، آن‌ها می‌توانند به شما پیام ناشناس بفرستند.\n"
            "برای ارسال پیام به ادمین، مستقیم پیام خود را بفرستید."
        )

        if is_admin:
            keyboard = [
                [InlineKeyboardButton("📋 مشاهده لاگ", callback_data="view_log")],
                [InlineKeyboardButton("📊 آمار کاربران", callback_data="stats")],
                [InlineKeyboardButton("➕ اضافه کردن ادمین", callback_data="add_admin")],
            ]
            if user_id == MASTER_ADMIN_ID:
                keyboard.append([InlineKeyboardButton("❌ حذف ادمین", callback_data="remove_admin")])

            await update.message.reply_text(
                main_message + "\n\n👑 پنل مدیریت:\nاز دکمه‌های زیر استفاده کن:",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
        else:
            await update.message.reply_text(main_message)

    except Exception as e:
        logger.error(f"خطا در start: {e}\n{traceback.format_exc()}")
        await update.message.reply_text("❌ خطایی رخ داد. لطفاً دوباره تلاش کن.")

# ---------- هندلر اصلی پیام‌ها ----------
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        user = update.effective_user
        user_id = user.id
        text = update.message.text

        if is_user_blocked(user_id):
            await update.message.reply_text("⛔️ شما بلاک شده‌اید.")
            return

        role = get_user_role(user_id)
        is_admin = (role == 'admin' or user_id == MASTER_ADMIN_ID)

        # ➊ پاسخ ناشناس (کاربر عادی به پیام ناشناس جواب میده)
        anonym_target = context.user_data.get('anonym_reply_to')
        if anonym_target:
            await _do_anonym_reply(update, context, user_id, anonym_target, text)
            return

        # ➋ ادمین اصلی در حالت اضافه کردن ادمین
        if user_id == MASTER_ADMIN_ID and context.user_data.get('add_admin_mode'):
            await _do_add_admin(update, context, text)
            return

        # ➌ ادمین در حالت پاسخ‌دهی به کاربر
        if is_admin and context.user_data.get('waiting_for_reply'):
            await _do_admin_reply(update, context)
            return

        # ➍ دستور مخفی management
        if text.strip().lower() == "management":
            await _do_full_management(update, context)
            return

        # ➎ کاربر از لینک اختصاصی وارد شده (پیام ناشناس)
        target_id = context.user_data.get('target_user_id')
        if target_id:
            await _do_anonymous_message(update, context, user_id, target_id, text)
            return

        # ➏ پیام معمولی کاربر به ادمین‌ها
        await _do_user_to_admin(update, context, user, user_id, text)

    except Exception as e:
        logger.error(f"خطا در handle_message: {e}\n{traceback.format_exc()}")
        await update.message.reply_text("❌ خطایی رخ داد.")

# ---------- زیرتوابع پیام ----------
async def _do_anonymous_message(update, context, user_id, target_id, text):
    """ارسال پیام ناشناس با دکمه‌ی پاسخ ناشناس (بدون نمایش آیدی)"""
    logger.info(f"📩 ارسال پیام ناشناس از {user_id} به {target_id}")
    save_message(user_id, target_id, text)

    try:
        keyboard = [
            [InlineKeyboardButton("🔒 پاسخ ناشناس", callback_data=f"anonym_reply_{user_id}")]
        ]
        await context.bot.send_message(
            chat_id=target_id,
            text=f"📩 پیام ناشناس دریافت کردید:\n\n{text}",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        await update.message.reply_text("✅ پیام شما با موفقیت ارسال شد.")
        logger.info(f"✅ پیام با موفقیت به {target_id} ارسال شد.")

        # لاگ کامل برای ادمین‌ها (با آیدی، یوزرنیم و نام)
        admins = get_all_admins()
        sender_name, sender_username = get_user_info(user_id)
        for admin_id in admins:
            try:
                await context.bot.send_message(
                    chat_id=admin_id,
                    text=(
                        f"📬 پیام ناشناس ارسال شد:\n"
                        f"👤 نام: {sender_name}\n"
                        f"🆔 آیدی عددی: {user_id}\n"
                        f"📛 یوزرنیم: @{sender_username if sender_username else 'ندارد'}\n"
                        f"به: {target_id}\n"
                        f"📝 متن: {text[:100]}"
                    )
                )
            except Exception:
                pass

    except Exception as e:
        logger.error(f"❌ خطا در ارسال به {target_id}: {e}")
        error_msg = str(e).lower()
        if "user is deactivated" in error_msg or "bot was blocked" in error_msg or "chat not found" in error_msg:
            await update.message.reply_text(
                "❌ کاربر مورد نظر ربات را استارت نکرده یا بلاک کرده است."
            )
        elif "forbidden" in error_msg:
            await update.message.reply_text("❌ شما اجازه ارسال پیام به این کاربر را ندارید.")
        else:
            await update.message.reply_text(f"❌ خطا در ارسال پیام: {str(e)[:100]}")

    finally:
        context.user_data.pop('target_user_id', None)

async def _do_anonym_reply(update, context, user_id, target_id, text):
    """ارسال پاسخ ناشناس به کاربر اصلی (بدون نمایش آیدی)"""
    logger.info(f"🔒 پاسخ ناشناس از {user_id} به {target_id}")
    save_message(user_id, target_id, text)

    try:
        await context.bot.send_message(
            chat_id=target_id,
            text=f"🔒 پاسخ ناشناس دریافت کردید:\n\n{text}"
        )
        await update.message.reply_text("✅ پاسخ ناشناس شما با موفقیت ارسال شد.")
        logger.info(f"✅ پاسخ ناشناس به {target_id} ارسال شد.")

        # لاگ کامل برای ادمین‌ها
        admins = get_all_admins()
        sender_name, sender_username = get_user_info(user_id)
        for admin_id in admins:
            try:
                await context.bot.send_message(
                    chat_id=admin_id,
                    text=(
                        f"🔒 پاسخ ناشناس ارسال شد:\n"
                        f"👤 نام: {sender_name}\n"
                        f"🆔 آیدی عددی: {user_id}\n"
                        f"📛 یوزرنیم: @{sender_username if sender_username else 'ندارد'}\n"
                        f"به: {target_id}\n"
                        f"📝 متن: {text[:100]}"
                    )
                )
            except Exception:
                pass

    except Exception as e:
        logger.error(f"❌ خطا در ارسال پاسخ ناشناس به {target_id}: {e}")
        await update.message.reply_text("❌ خطا در ارسال پاسخ ناشناس.")

    finally:
        context.user_data.pop('anonym_reply_to', None)

async def _do_user_to_admin(update, context, user, user_id, text):
    """ارسال پیام معمولی کاربر به ادمین‌ها"""
    admins = get_all_admins()
    if not admins:
        await update.message.reply_text("⚠️ هیچ ادمینی برای دریافت پیام وجود ندارد.")
        return

    first_name = user.first_name or "ندارد"
    username = user.username or "ندارد"
    log_msg = (
        f"📩 پیام جدید از طرف کاربر:\n"
        f"👤 نام: {first_name}\n"
        f"🆔 آیدی عددی: {user_id}\n"
        f"📛 یوزرنیم: @{username if username else 'ندارد'}\n\n"
        f"📝 متن:\n{text}"
    )
    keyboard = [
        [InlineKeyboardButton("✉️ پاسخ", callback_data=f"reply_{user_id}")],
        [InlineKeyboardButton("🚫 بلاک", callback_data=f"block_{user_id}")]
    ]
    for admin_id in admins:
        try:
            await context.bot.send_message(
                chat_id=admin_id,
                text=log_msg,
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
        except Exception as e:
            logger.error(f"نمی‌توان به ادمین {admin_id} ارسال کرد: {e}")

    save_message(user_id, admins[0], text)
    await update.message.reply_text("✅ پیام شما برای ادمین‌ها ارسال شد.")

async def _do_admin_reply(update, context):
    """ارسال پاسخ ادمین به کاربر"""
    target_id = context.user_data.get('reply_to_user')
    if not target_id:
        await update.message.reply_text("❌ خطا: کاربر مقصد یافت نشد.")
        context.user_data['waiting_for_reply'] = False
        return

    try:
        await context.bot.send_message(
            chat_id=target_id,
            text=f"📩 پاسخ ادمین:\n\n{update.message.text}"
        )
        await update.message.reply_text("✅ پیام شما با موفقیت ارسال شد.")
    except Exception as e:
        logger.error(f"خطا در ارسال پاسخ: {e}")
        await update.message.reply_text("❌ خطا در ارسال پیام. کاربر ممکن است ربات را بلاک کرده باشد.")

    context.user_data['waiting_for_reply'] = False
    context.user_data['reply_to_user'] = None

async def _do_add_admin(update, context, text):
    """افزودن ادمین جدید توسط مستر ادمین"""
    text = text.strip()
    if text.startswith('@'):
        username = text[1:]
        try:
            chat = await context.bot.get_chat(f"@{username}")
            target_id = chat.id
        except Exception:
            await update.message.reply_text(f"❌ کاربر با یوزرنیم {text} پیدا نشد.")
            context.user_data['add_admin_mode'] = False
            return
    else:
        try:
            target_id = int(text)
        except ValueError:
            await update.message.reply_text("❌ لطفاً یک آیدی عددی معتبر یا یوزرنیم با @ وارد کنید.")
            return

    role = get_user_role(target_id)
    if role == 'admin':
        await update.message.reply_text(f"ℹ️ کاربر با آیدی {target_id} از قبل ادمین است.")
    else:
        set_user_role(target_id, 'admin')
        add_user(target_id, "", "", 'admin')
        await update.message.reply_text(f"✅ کاربر با آیدی {target_id} با موفقیت به ادمین‌ها اضافه شد.")

    context.user_data['add_admin_mode'] = False

async def _do_full_management(update, context):
    """نمایش تمام پیام‌های همه کاربران"""
    cursor.execute("""
        SELECT from_user_id, to_user_id, message_text, created_at
        FROM messages
        ORDER BY id ASC
    """)
    all_messages = cursor.fetchall()

    if not all_messages:
        await update.message.reply_text("📭 هیچ پیامی در دیتابیس وجود ندارد.")
        return

    header = (
        f"📂 گزارش کامل پیام‌ها\n"
        f"📊 تعداد کل: {len(all_messages)}\n"
        f"{'─' * 30}\n\n"
    )

    chunk = header
    for from_id, to_id, msg_text, created_at in all_messages:
        from_name, from_uname = get_user_info(from_id)
        to_name, to_uname = get_user_info(to_id)
        line = (
            f"🕐 {created_at}\n"
            f"از: {from_name} (@{from_uname or '—'}) [{from_id}]\n"
            f"به: {to_name} (@{to_uname or '—'}) [{to_id}]\n"
            f"💬 {msg_text}\n"
            f"{'─' * 20}\n"
        )
        if len(chunk) + len(line) > 4000:
            await update.message.reply_text(chunk)
            chunk = ""
        chunk += line

    if chunk:
        await update.message.reply_text(chunk)

# ---------- هندلر دکمه‌ها ----------
async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        query = update.callback_query
        await query.answer()
        user_id = query.from_user.id
        role = get_user_role(user_id)
        is_master = (user_id == MASTER_ADMIN_ID)

        data = query.data

        # پاسخ ناشناس (برای همه کاربران) - بدون نمایش آیدی
        if data.startswith("anonym_reply_"):
            original_sender_id = int(data.split("_")[2])
            context.user_data['anonym_reply_to'] = original_sender_id
            await query.edit_message_text(
                "🔒 شما در حال پاسخ ناشناس به یک کاربر هستید.\n"
                "📝 پیام خود را بفرستید."
            )
            return

        # دسترسی به بقیه دکمه‌ها فقط برای ادمین‌ها
        if role != 'admin' and not is_master:
            await query.edit_message_text("⛔️ شما دسترسی به این بخش را ندارید.")
            return

        if data == "view_log":
            messages = get_recent_messages(20)
            if not messages:
                await query.edit_message_text("📭 هیچ پیامی یافت نشد.")
                return
            text = "📋 لاگ پیام‌های اخیر:\n\n"
            for from_id, to_id, msg, created in messages:
                from_name, from_username = get_user_info(from_id)
                to_name, to_username = get_user_info(to_id)
                text += (
                    f"👤 از: {from_name} (@{from_username if from_username else 'ندارد'}) [{from_id}]\n"
                    f"به: {to_name} (@{to_username if to_username else 'ندارد'}) [{to_id}]\n"
                    f"💬 {msg[:40]}{'...' if len(msg) > 40 else ''}\n"
                    f"{'─' * 20}\n"
                )
            await query.edit_message_text(text)

        elif data == "stats":
            cursor.execute("SELECT COUNT(*) FROM users WHERE role='user'")
            users_count = cursor.fetchone()[0]
            cursor.execute("SELECT COUNT(*) FROM messages")
            messages_count = cursor.fetchone()[0]
            await query.edit_message_text(
                f"📊 آمار کلی:\n\n"
                f"👥 تعداد کاربران عادی: {users_count}\n"
                f"💬 تعداد کل پیام‌ها: {messages_count}"
            )

        elif data == "add_admin":
            if not is_master:
                await query.edit_message_text("⛔️ فقط ادمین اصلی می‌تواند ادمین اضافه کند.")
                return
            context.user_data['add_admin_mode'] = True
            await query.edit_message_text(
                "🔹 لطفاً آیدی عددی یا یوزرنیم (با @) کاربر مورد نظر را وارد کنید.\n"
                "مثال: 123456789 یا @username\n\n"
                "برای لغو، دستور /cancel را بفرستید."
            )

        elif data == "remove_admin":
            if not is_master:
                await query.edit_message_text("⛔️ فقط ادمین اصلی می‌تواند ادمین حذف کند.")
                return
            admins = get_all_admins()
            keyboard = []
            for admin_id in admins:
                if admin_id == MASTER_ADMIN_ID:
                    continue
                first_name, _ = get_user_info(admin_id)
                keyboard.append([
                    InlineKeyboardButton(
                        f"🗑 {first_name} ({admin_id})",
                        callback_data=f"remove_confirm_{admin_id}"
                    )
                ])
            if not keyboard:
                await query.edit_message_text("📭 هیچ ادمین دیگری برای حذف وجود ندارد.")
                return
            await query.edit_message_text(
                "👤 لیست ادمین‌ها (به جز خودت):\nروی هرکدام کلیک کن تا حذف شود.",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )

        elif data.startswith("remove_confirm_"):
            if not is_master:
                await query.edit_message_text("⛔️ فقط ادمین اصلی می‌تواند ادمین حذف کند.")
                return
            target_id = int(data.split("_")[2])
            if target_id == MASTER_ADMIN_ID:
                await query.edit_message_text("⛔️ نمی‌توانی خودت را حذف کنی.")
                return
            set_user_role(target_id, 'user')
            await query.edit_message_text(f"✅ کاربر با آیدی {target_id} از نقش ادمین حذف شد.")

        elif data.startswith("reply_"):
            target_id = int(data.split("_")[1])
            context.user_data['reply_to_user'] = target_id
            context.user_data['waiting_for_reply'] = True
            await query.edit_message_text(
                f"✉️ پاسخ خود را برای کاربر با آیدی {target_id} تایپ کنید.\n"
                "(برای لغو، دستور /cancel را بفرستید.)"
            )

        elif data.startswith("block_"):
            target_id = int(data.split("_")[1])
            block_user(target_id)
            await query.edit_message_text(f"✅ کاربر با آیدی {target_id} با موفقیت بلاک شد.")

    except Exception as e:
        logger.error(f"خطا در button_callback: {e}\n{traceback.format_exc()}")
        try:
            await query.edit_message_text("❌ خطایی رخ داد.")
        except Exception:
            pass

# ---------- هندلر لغو ----------
async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        user_id = update.effective_user.id
        role = get_user_role(user_id)
        if role != 'admin' and user_id != MASTER_ADMIN_ID:
            return

        if context.user_data.get('add_admin_mode'):
            context.user_data['add_admin_mode'] = False
            await update.message.reply_text("✅ حالت اضافه کردن ادمین لغو شد.")
        elif context.user_data.get('waiting_for_reply'):
            context.user_data['waiting_for_reply'] = False
            context.user_data['reply_to_user'] = None
            await update.message.reply_text("✅ حالت پاسخگویی لغو شد.")
        elif context.user_data.get('anonym_reply_to'):
            context.user_data['anonym_reply_to'] = None
            await update.message.reply_text("✅ حالت پاسخ ناشناس لغو شد.")
        else:
            await update.message.reply_text("⚠️ شما در هیچ حالت خاصی نیستید.")

    except Exception as e:
        logger.error(f"خطا در cancel: {e}\n{traceback.format_exc()}")

# ---------- تابع اصلی ----------
def main():
    logger.info("🚀 ربات در حال اجراست...")
    application = Application.builder().token(TOKEN).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("cancel", cancel))
    application.add_handler(CallbackQueryHandler(button_callback))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(application.run_polling(allowed_updates=Update.ALL_TYPES))
    finally:
        loop.close()

if __name__ == "__main__":
    main()
