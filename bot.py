
"""
ربات تلگرام با پنل مدیریت کامل
ویژگی‌ها:
- پنل مدیریت با دکمه‌های اینلاین
- آپلود ویدیو و ساخت لینک دانلود
- حذف خودکار ویدیو پس از N ثانیه (قابل تنظیم از پنل ادمین)
- دکمه «دریافت مجدد» پس از حذف خودکار
- جوین اجباری به کانال (بررسی قبل از هر ارسال ویدیو)
- ارسال همگانی
- نمایش تعداد کاربران
- حذف دستی ویدیو از پنل ادمین
- دکمه بازگشت در همه منوها
"""

import logging
import sqlite3
import asyncio
from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)
from telegram.error import TelegramError

# ==================== تنظیمات ====================
BOT_TOKEN = "8802597410:AAF6D70WuElb1HRb_YJ6CTUU88_g_9CQ6Tc"       # توکن ربات از BotFather
ADMIN_IDS = [6445598067]                  # آیدی عددی ادمین‌ها
CHANNEL_USERNAME = "@Comatozzees"       # یوزرنیم کانال اجباری (با @)
BOT_USERNAME = "ComatozzeMovie_bot"       # یوزرنیم ربات بدون @
DB_PATH = "bot_database.db"

# زمان پیش‌فرض حذف خودکار ویدیو (ثانیه) — از پنل ادمین قابل تغییر است
DEFAULT_AUTO_DELETE_SECONDS = 60
# ==================================================

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# نگهداری زمان حذف خودکار در حافظه (قابل تغییر از پنل ادمین)
auto_delete_seconds: int = DEFAULT_AUTO_DELETE_SECONDS


# ==================== دیتابیس ====================
def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            full_name TEXT,
            joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS videos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            file_id TEXT NOT NULL,
            file_unique_id TEXT UNIQUE NOT NULL,
            caption TEXT,
            uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()


def add_user(user_id: int, username: str, full_name: str):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute(
        "INSERT OR IGNORE INTO users (user_id, username, full_name) VALUES (?, ?, ?)",
        (user_id, username, full_name),
    )
    conn.commit()
    conn.close()


def get_user_count() -> int:
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM users")
    count = c.fetchone()[0]
    conn.close()
    return count


def get_all_user_ids() -> list:
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT user_id FROM users")
    rows = c.fetchall()
    conn.close()
    return [r[0] for r in rows]


def save_video(file_id: str, file_unique_id: str, caption: str = "") -> int:
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute(
        "INSERT OR REPLACE INTO videos (file_id, file_unique_id, caption) VALUES (?, ?, ?)",
        (file_id, file_unique_id, caption),
    )
    video_db_id = c.lastrowid
    conn.commit()
    conn.close()
    return video_db_id


def get_video(video_id: int):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT file_id, caption FROM videos WHERE id = ?", (video_id,))
    row = c.fetchone()
    conn.close()
    return row


def get_all_videos() -> list:
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT id, caption, uploaded_at FROM videos ORDER BY id DESC")
    rows = c.fetchall()
    conn.close()
    return rows


def delete_video_db(video_id: int) -> bool:
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("DELETE FROM videos WHERE id = ?", (video_id,))
    affected = c.rowcount
    conn.commit()
    conn.close()
    return affected > 0


# ==================== کمک‌ها ====================
def channel_link() -> str:
    clean = CHANNEL_USERNAME.lstrip("@")
    return f"https://t.me/{clean}"


def seconds_to_human(secs: int) -> str:
    """تبدیل ثانیه به متن فارسی خوانا"""
    if secs < 60:
        return f"{secs} ثانیه"
    elif secs < 3600:
        m = secs // 60
        s = secs % 60
        return f"{m} دقیقه" + (f" و {s} ثانیه" if s else "")
    else:
        h = secs // 3600
        m = (secs % 3600) // 60
        return f"{h} ساعت" + (f" و {m} دقیقه" if m else "")


# ==================== بررسی عضویت کانال ====================
async def is_member(bot, user_id: int) -> bool:
    try:
        member = await bot.get_chat_member(CHANNEL_USERNAME, user_id)
        return member.status in ("member", "administrator", "creator")
    except TelegramError:
        return False


# ==================== کیبوردها ====================
def main_menu_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🎬 دریافت ویدیو", callback_data="get_video_info")],
        [InlineKeyboardButton("📢 کانال ما", url=channel_link())],
    ])


def admin_panel_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📤 آپلود ویدیو", callback_data="admin_upload")],
        [InlineKeyboardButton("🗑 حذف ویدیو", callback_data="admin_delete_list")],
        [InlineKeyboardButton("⏱ تنظیم حذف خودکار", callback_data="admin_set_autodelete")],
        [InlineKeyboardButton("📣 ارسال همگانی", callback_data="admin_broadcast")],
        [InlineKeyboardButton("👥 تعداد کاربران", callback_data="admin_usercount")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_main")],
    ])


def join_keyboard(video_id: int = None):
    cb = f"check_join_{video_id}" if video_id else "check_join_0"
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ عضویت در کانال", url=channel_link())],
        [InlineKeyboardButton("✅ عضو شدم، بررسی کن", callback_data=cb)],
    ])


def back_to_admin_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔙 بازگشت به پنل", callback_data="open_admin")],
    ])


def back_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_main")],
    ])


def delete_list_keyboard(videos: list) -> InlineKeyboardMarkup:
    buttons = []
    for vid_id, caption, uploaded_at in videos:
        label = caption[:25] if caption else f"ویدیو #{vid_id}"
        date_short = uploaded_at[:10] if uploaded_at else ""
        buttons.append([
            InlineKeyboardButton(
                f"🎬 {label}  |  📅 {date_short}",
                callback_data=f"del_confirm_{vid_id}"
            )
        ])
    buttons.append([InlineKeyboardButton("🔙 بازگشت به پنل", callback_data="open_admin")])
    return InlineKeyboardMarkup(buttons)


def delete_confirm_keyboard(video_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ بله، حذف کن", callback_data=f"del_do_{video_id}"),
            InlineKeyboardButton("❌ خیر", callback_data="admin_delete_list"),
        ]
    ])


def autodelete_options_keyboard() -> InlineKeyboardMarkup:
    """گزینه‌های پیش‌فرض برای زمان حذف خودکار"""
    options = [
        ("۳۰ ثانیه", 30),
        ("۱ دقیقه", 60),
        ("۲ دقیقه", 120),
        ("۵ دقیقه", 300),
        ("۱۰ دقیقه", 600),
        ("۳۰ دقیقه", 1800),
        ("۱ ساعت", 3600),
        ("غیرفعال", 0),
    ]
    buttons = []
    row = []
    for label, secs in options:
        row.append(InlineKeyboardButton(label, callback_data=f"autodel_set_{secs}"))
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append([InlineKeyboardButton("✏️ زمان دلخواه (ثانیه)", callback_data="autodel_custom")])
    buttons.append([InlineKeyboardButton("🔙 بازگشت به پنل", callback_data="open_admin")])
    return InlineKeyboardMarkup(buttons)


def redownload_keyboard(video_id: int) -> InlineKeyboardMarkup:
    """دکمه دریافت مجدد ویدیو پس از حذف خودکار"""
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔄 دریافت مجدد ویدیو", callback_data=f"reget_{video_id}")]
    ])


# ==================== حذف خودکار ویدیو ====================
async def auto_delete_video_message(
    bot,
    chat_id: int,
    message_id: int,
    video_id: int,
    delay: int,
):
    """
    پس از delay ثانیه، پیام ویدیو را حذف کرده و
    دکمه دریافت مجدد ارسال می‌کند.
    """
    await asyncio.sleep(delay)
    try:
        await bot.delete_message(chat_id=chat_id, message_id=message_id)
    except TelegramError:
        pass  # شاید کاربر خودش پیام را حذف کرده باشد

    human_time = seconds_to_human(delay)
    try:
        await bot.send_message(
            chat_id=chat_id,
            text=(
                f"🗑 ویدیو پس از {human_time} به‌صورت خودکار حذف شد.\n\n"
                "برای دریافت مجدد روی دکمه زیر کلیک کنید:\n"
                "⚠️ توجه: برای دریافت مجدد باید عضو کانال باشید."
            ),
            reply_markup=redownload_keyboard(video_id),
        )
    except TelegramError as e:
        logger.warning(f"خطا در ارسال پیام حذف خودکار: {e}")


# ==================== ارسال ویدیو ====================
async def send_video_to_user(
    bot,
    chat_id: int,
    video_id: int,
    reply_to_message_id: int = None,
    schedule_delete: bool = True,
) -> bool:
    """
    ویدیو را ارسال می‌کند.
    اگر auto_delete_seconds > 0 باشد، حذف خودکار زمان‌بندی می‌شود.
    برمی‌گرداند True اگر موفق، False اگر ویدیو یافت نشد.
    """
    global auto_delete_seconds
    row = get_video(video_id)
    if not row:
        await bot.send_message(
            chat_id=chat_id,
            text="❌ ویدیو مورد نظر یافت نشد یا حذف شده است.",
        )
        return False

    file_id, caption = row
    human_time = seconds_to_human(auto_delete_seconds) if auto_delete_seconds > 0 else None
    footer = f"\n\n⏱ این ویدیو پس از {human_time} حذف می‌شود." if human_time else ""

    sent = await bot.send_video(
        chat_id=chat_id,
        video=file_id,
        caption=(caption if caption else "🎬 ویدیوی شما") + footer,
        reply_to_message_id=reply_to_message_id,
    )

    if schedule_delete and auto_delete_seconds > 0:
        asyncio.create_task(
            auto_delete_video_message(
                bot=bot,
                chat_id=chat_id,
                message_id=sent.message_id,
                video_id=video_id,
                delay=auto_delete_seconds,
            )
        )
    return True


# ==================== هندلر /start ====================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    add_user(user.id, user.username or "", user.full_name or "")

    args = context.args
    if args and args[0].startswith("video_"):
        video_id_str = args[0].replace("video_", "")
        if not video_id_str.isdigit():
            await update.message.reply_text("❌ لینک نامعتبر است.")
            return
        video_id = int(video_id_str)
        context.user_data["pending_video"] = video_id

        # بررسی عضویت قبل از ارسال ویدیو
        if not await is_member(context.bot, user.id):
            await update.message.reply_text(
                "⚠️ برای دریافت ویدیو، ابتدا باید در کانال ما عضو شوید:",
                reply_markup=join_keyboard(video_id),
            )
            return

        await send_video_to_user(
            bot=context.bot,
            chat_id=user.id,
            video_id=video_id,
            reply_to_message_id=update.message.message_id,
        )
        return

    is_admin = user.id in ADMIN_IDS
    welcome = f"👋 سلام {user.first_name} عزیز!\n\nبه ربات اشتراک‌گذاری ویدیو خوش آمدید. 🎬"

    if is_admin:
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("⚙️ پنل مدیریت", callback_data="open_admin")],
            [InlineKeyboardButton("🏠 منوی کاربری", callback_data="user_menu")],
        ])
        await update.message.reply_text(welcome + "\n\n🔑 شما ادمین هستید.", reply_markup=keyboard)
    else:
        await update.message.reply_text(welcome, reply_markup=main_menu_keyboard())


# ==================== هندلر کالبک‌ها ====================
async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global auto_delete_seconds
    query = update.callback_query
    await query.answer()
    user = query.from_user
    data = query.data

    # --- منوی اصلی ---
    if data == "back_main":
        is_admin = user.id in ADMIN_IDS
        if is_admin:
            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton("⚙️ پنل مدیریت", callback_data="open_admin")],
                [InlineKeyboardButton("🏠 منوی کاربری", callback_data="user_menu")],
            ])
            await query.edit_message_text("🏠 منوی اصلی:", reply_markup=keyboard)
        else:
            await query.edit_message_text("🏠 منوی اصلی:", reply_markup=main_menu_keyboard())

    elif data == "user_menu":
        await query.edit_message_text("🏠 منوی کاربری:", reply_markup=main_menu_keyboard())

    elif data == "get_video_info":
        await query.edit_message_text(
            "🔗 برای دریافت ویدیو، لینک اختصاصی را از ادمین دریافت کنید.\n\n"
            f"لینک‌ها به شکل زیر هستند:\n`t.me/{BOT_USERNAME}?start=video_شماره`",
            parse_mode="Markdown",
            reply_markup=back_keyboard(),
        )

    # --- بررسی عضویت (با video_id در callback) ---
    elif data.startswith("check_join_"):
        video_id = int(data.replace("check_join_", ""))
        if await is_member(context.bot, user.id):
            pending = context.user_data.get("pending_video") or (video_id if video_id else None)
            if pending:
                context.user_data.pop("pending_video", None)
                await query.edit_message_text("✅ عضویت تأیید شد! ویدیو برایتان ارسال می‌شود...")
                await send_video_to_user(
                    bot=context.bot,
                    chat_id=user.id,
                    video_id=pending,
                )
            else:
                await query.edit_message_text(
                    "✅ عضویت شما تأیید شد!",
                    reply_markup=main_menu_keyboard(),
                )
        else:
            vid = context.user_data.get("pending_video", video_id)
            await query.edit_message_text(
                "❌ هنوز عضو کانال نشده‌اید!\nلطفاً ابتدا عضو شوید سپس دکمه بررسی را بزنید.",
                reply_markup=join_keyboard(vid),
            )

    # --- دریافت مجدد پس از حذف خودکار ---
    elif data.startswith("reget_"):
        video_id = int(data.replace("reget_", ""))
        # بررسی اجباری عضویت
        if not await is_member(context.bot, user.id):
            context.user_data["pending_video"] = video_id
            await query.edit_message_text(
                "⚠️ برای دریافت مجدد ویدیو باید عضو کانال باشید:",
                reply_markup=join_keyboard(video_id),
            )
            return
        await query.edit_message_text("🔄 در حال ارسال ویدیو...")
        success = await send_video_to_user(
            bot=context.bot,
            chat_id=user.id,
            video_id=video_id,
        )
        if not success:
            await context.bot.send_message(
                chat_id=user.id,
                text="❌ ویدیو یافت نشد یا توسط ادمین حذف شده است.",
            )

    # --- پنل ادمین ---
    elif data == "open_admin":
        if user.id not in ADMIN_IDS:
            await query.answer("⛔ دسترسی ندارید!", show_alert=True)
            return
        status = seconds_to_human(auto_delete_seconds) if auto_delete_seconds > 0 else "غیرفعال"
        await query.edit_message_text(
            f"⚙️ *پنل مدیریت*\n\n⏱ حذف خودکار: *{status}*\n\nیک گزینه انتخاب کنید:",
            parse_mode="Markdown",
            reply_markup=admin_panel_keyboard(),
        )

    elif data == "admin_upload":
        if user.id not in ADMIN_IDS:
            return
        context.user_data["admin_state"] = "waiting_video"
        await query.edit_message_text(
            "📤 *آپلود ویدیو*\n\nویدیو مورد نظر را ارسال کنید.\n"
            "می‌توانید کپشن نیز اضافه کنید.",
            parse_mode="Markdown",
            reply_markup=back_to_admin_keyboard(),
        )

    # --- تنظیم حذف خودکار ---
    elif data == "admin_set_autodelete":
        if user.id not in ADMIN_IDS:
            return
        status = seconds_to_human(auto_delete_seconds) if auto_delete_seconds > 0 else "غیرفعال"
        await query.edit_message_text(
            f"⏱ *تنظیم حذف خودکار ویدیو*\n\n"
            f"وضعیت فعلی: *{status}*\n\n"
            "یک زمان انتخاب کنید یا زمان دلخواه خود را به ثانیه وارد کنید:",
            parse_mode="Markdown",
            reply_markup=autodelete_options_keyboard(),
        )

    elif data.startswith("autodel_set_"):
        if user.id not in ADMIN_IDS:
            return
        secs = int(data.replace("autodel_set_", ""))
        auto_delete_seconds = secs
        status = seconds_to_human(secs) if secs > 0 else "غیرفعال"
        await query.edit_message_text(
            f"✅ حذف خودکار روی *{status}* تنظیم شد.\n\n"
            "از این پس ویدیوهای ارسالی پس از این مدت حذف خواهند شد.",
            parse_mode="Markdown",
            reply_markup=admin_panel_keyboard(),
        )

    elif data == "autodel_custom":
        if user.id not in ADMIN_IDS:
            return
        context.user_data["admin_state"] = "waiting_autodelete_seconds"
        await query.edit_message_text(
            "✏️ *زمان دلخواه*\n\nتعداد ثانیه را ارسال کنید.\n"
            "مثال: `120` برای ۲ دقیقه یا `0` برای غیرفعال کردن.",
            parse_mode="Markdown",
            reply_markup=back_to_admin_keyboard(),
        )

    # --- لیست ویدیوها برای حذف ---
    elif data == "admin_delete_list":
        if user.id not in ADMIN_IDS:
            return
        videos = get_all_videos()
        if not videos:
            await query.edit_message_text(
                "🗑 *حذف ویدیو*\n\nهیچ ویدیویی در دیتابیس وجود ندارد.",
                parse_mode="Markdown",
                reply_markup=back_to_admin_keyboard(),
            )
            return
        await query.edit_message_text(
            f"🗑 *حذف ویدیو*\n\n{len(videos)} ویدیو موجود است.\nروی ویدیو مورد نظر کلیک کنید:",
            parse_mode="Markdown",
            reply_markup=delete_list_keyboard(videos),
        )

    elif data.startswith("del_confirm_"):
        if user.id not in ADMIN_IDS:
            return
        video_id = int(data.replace("del_confirm_", ""))
        row = get_video(video_id)
        if not row:
            await query.edit_message_text("❌ این ویدیو دیگر وجود ندارد.", reply_markup=back_to_admin_keyboard())
            return
        _, caption = row
        title = caption[:40] if caption else f"ویدیو #{video_id}"
        await query.edit_message_text(
            f"⚠️ *آیا مطمئن هستید؟*\n\nویدیو: _{title}_\n\nپس از حذف قابل بازگشت نیست!",
            parse_mode="Markdown",
            reply_markup=delete_confirm_keyboard(video_id),
        )

    elif data.startswith("del_do_"):
        if user.id not in ADMIN_IDS:
            return
        video_id = int(data.replace("del_do_", ""))
        success = delete_video_db(video_id)
        if success:
            await query.edit_message_text(
                f"✅ ویدیو #{video_id} با موفقیت حذف شد.\n"
                "⚠️ لینک‌های قبلی این ویدیو دیگر کار نمی‌کنند.",
                reply_markup=admin_panel_keyboard(),
            )
        else:
            await query.edit_message_text(
                "❌ ویدیو یافت نشد یا قبلاً حذف شده است.",
                reply_markup=admin_panel_keyboard(),
            )

    elif data == "admin_broadcast":
        if user.id not in ADMIN_IDS:
            return
        context.user_data["admin_state"] = "waiting_broadcast"
        await query.edit_message_text(
            "📣 *ارسال همگانی*\n\nپیام خود را ارسال کنید.\n"
            "(متن، عکس، ویدیو یا هر نوع محتوایی قابل ارسال است)",
            parse_mode="Markdown",
            reply_markup=back_to_admin_keyboard(),
        )

    elif data == "admin_usercount":
        if user.id not in ADMIN_IDS:
            return
        count = get_user_count()
        await query.edit_message_text(
            f"👥 *آمار کاربران*\n\nتعداد کل کاربران: *{count}* نفر",
            parse_mode="Markdown",
            reply_markup=admin_panel_keyboard(),
        )


# ==================== هندلر پیام‌ها ====================
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global auto_delete_seconds
    user = update.effective_user
    state = context.user_data.get("admin_state")

    # ---- آپلود ویدیو ----
    if state == "waiting_video" and user.id in ADMIN_IDS:
        if update.message.video:
            video = update.message.video
            caption = update.message.caption or ""
            video_db_id = save_video(video.file_id, video.file_unique_id, caption)
            link = f"https://t.me/{BOT_USERNAME}?start=video_{video_db_id}"
            context.user_data.pop("admin_state", None)
            status = seconds_to_human(auto_delete_seconds) if auto_delete_seconds > 0 else "غیرفعال"
            await update.message.reply_text(
                f"✅ *ویدیو ذخیره شد!*\n\n"
                f"🔗 لینک دانلود:\n`{link}`\n\n"
                f"📌 شناسه: `{video_db_id}`\n"
                f"⏱ حذف خودکار: *{status}*",
                parse_mode="Markdown",
                reply_markup=admin_panel_keyboard(),
            )
        else:
            await update.message.reply_text("⚠️ لطفاً فقط فایل ویدیو ارسال کنید.", reply_markup=back_to_admin_keyboard())
        return

    # ---- تنظیم زمان دلخواه حذف خودکار ----
    if state == "waiting_autodelete_seconds" and user.id in ADMIN_IDS:
        text = update.message.text.strip()
        if text.isdigit():
            secs = int(text)
            auto_delete_seconds = secs
            status = seconds_to_human(secs) if secs > 0 else "غیرفعال"
            context.user_data.pop("admin_state", None)
            await update.message.reply_text(
                f"✅ حذف خودکار روی *{status}* تنظیم شد.",
                parse_mode="Markdown",
                reply_markup=admin_panel_keyboard(),
            )
        else:
            await update.message.reply_text(
                "❌ لطفاً فقط عدد (ثانیه) وارد کنید. مثال: `120`",
                parse_mode="Markdown",
                reply_markup=back_to_admin_keyboard(),
            )
        return

    # ---- ارسال همگانی ----
    if state == "waiting_broadcast" and user.id in ADMIN_IDS:
        user_ids = get_all_user_ids()
        total = len(user_ids)
        status_msg = await update.message.reply_text(f"📣 در حال ارسال به {total} کاربر...")
        success, fail = 0, 0
        for uid in user_ids:
            try:
                await update.message.copy(chat_id=uid)
                success += 1
            except TelegramError:
                fail += 1
        context.user_data.pop("admin_state", None)
        await status_msg.edit_text(
            f"✅ *ارسال همگانی کامل شد!*\n\n✔️ موفق: {success}\n❌ ناموفق: {fail}",
            parse_mode="Markdown",
        )
        await update.message.reply_text("⚙️ بازگشت:", reply_markup=admin_panel_keyboard())
        return

    # ---- کاربر عادی ----
    await update.message.reply_text(
        "لطفاً از لینک‌های ارسالی ادمین برای دریافت ویدیو استفاده کنید. 🎬",
        reply_markup=main_menu_keyboard(),
    )


# ==================== اجرا ====================
def main():
    init_db()
    logger.info("دیتابیس آماده شد.")
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, handle_message))
    logger.info("ربات در حال اجراست...")
    app.run_polling()


if __name__ == "__main__":
    main()
