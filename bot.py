import json
import logging
import os
import re
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

DATA_FILE = Path("data/responses.json")
DATA_FILE.parent.mkdir(exist_ok=True)

# ── Conversation states ──────────────────────────────────────────────────────
(
    NAME,
    DOB,
    TELEGRAM_ID,
    PHONE,
    COUNTRY,
    HAS_API,
    EXPERIENCE,
    BUSINESS,
    OTHER_WORK,
    CONFIRM,
    CORRECT_FIELD,
) = range(11)

# ── Questions config (edit freely) ──────────────────────────────────────────
# Each entry: (state_key, display_label, prompt_text, input_type)
# input_type: "text" | "yesno" | "date" | "optional"
QUESTIONS = [
    ("name",        "Name",               "Please tell us your name.",                                                       "text"),
    ("dob",         "Birth date",         "Please enter your date of birth in DD.MM.YYYY format (e.g. 15.05.1990).",          "date"),
    ("telegram_id", "Telegram",           "Please write your Telegram ID or @username.",                                      "text"),
    ("phone",       "Phone number",       "Please provide your phone number.\nIf you do not want to, write: skip",            "optional"),
    ("country",     "Country",            "Please write the country from which you work.",                                    "text"),
    ("has_api",     "API ownership",      "Do you have API?",                                                                 "yesno"),
    ("experience",  "Experience",         "Do you have experience working as a payment agent?",                               "yesno"),
    ("business",    "Business ownership", "Do you own a business? If yes, write its name. If no, write: no",                  "text"),
    ("other_work",  "Another work",       "Are you currently working anywhere else as a payment agent?",                      "yesno"),
]

KEY_ORDER = [q[0] for q in QUESTIONS]
LABEL_MAP = {q[0]: q[1] for q in QUESTIONS}
PROMPT_MAP = {q[0]: q[2] for q in QUESTIONS}
TYPE_MAP  = {q[0]: q[3] for q in QUESTIONS}
STATE_MAP = {q[0]: st for q, st in zip(QUESTIONS, [NAME, DOB, TELEGRAM_ID, PHONE, COUNTRY, HAS_API, EXPERIENCE, BUSINESS, OTHER_WORK])}


# ── Helpers ──────────────────────────────────────────────────────────────────

def _is_valid_date(text: str) -> bool:
    return bool(re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", text))


def _yes_no_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Yes", callback_data="yes"),
         InlineKeyboardButton("❌ No",  callback_data="no")],
    ])


def _build_summary(data: dict) -> str:
    lines = ["📋 Please, check your answers:\n"]
    for i, key in enumerate(KEY_ORDER, 1):
        value = data.get(key, "—")
        label = LABEL_MAP[key]
        lines.append(f"{i}. {label}: {value}")
    return "\n".join(lines)


def _save_response(data: dict) -> None:
    records = []
    if DATA_FILE.exists():
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            try:
                records = json.load(f)
            except json.JSONDecodeError:
                records = []
    data["submitted_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    records.append(data)
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=2)


def _next_key(current_key: str) -> str | None:
    idx = KEY_ORDER.index(current_key)
    return KEY_ORDER[idx + 1] if idx + 1 < len(KEY_ORDER) else None


async def _ask(update: Update, key: str) -> int:
    prompt = PROMPT_MAP[key]
    input_type = TYPE_MAP[key]
    if input_type == "yesno":
        if update.callback_query:
            await update.callback_query.message.reply_text(prompt, reply_markup=_yes_no_keyboard())
        else:
            await update.message.reply_text(prompt, reply_markup=_yes_no_keyboard())
    else:
        if update.callback_query:
            await update.callback_query.message.reply_text(prompt)
        else:
            await update.message.reply_text(prompt)
    return STATE_MAP[key]


# ── /start ───────────────────────────────────────────────────────────────────

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    await update.message.reply_text(
        "👋 Welcome to *SkyPay Bot*!\n\n"
        "Are you looking for a job as a payment agent?",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("✅ Yes, I'm interested", callback_data="interested")],
            [InlineKeyboardButton("❌ No", callback_data="not_interested")],
        ]),
    )
    return NAME


async def not_interested(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.callback_query.answer()
    await update.callback_query.message.reply_text("No problem! Feel free to come back anytime. 👋")
    return ConversationHandler.END


async def interested(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.callback_query.answer()
    await update.callback_query.message.reply_text(
        "Great! I will ask you a few questions that will help our manager contact you.\n\nLet's begin!"
    )
    await update.callback_query.message.reply_text(PROMPT_MAP["name"])
    return NAME


# ── Text answer handlers ─────────────────────────────────────────────────────

async def handle_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["name"] = update.message.text.strip()
    await update.message.reply_text(PROMPT_MAP["dob"])
    return DOB


async def handle_dob(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    text = update.message.text.strip()
    if not _is_valid_date(text):
        await update.message.reply_text(
            "❌ Wrong date format. Please use format like DD.MM.YYYY (e.g. 15.05.1990).\n\nPlease write your birth date again:"
        )
        return DOB
    context.user_data["dob"] = text
    await update.message.reply_text(PROMPT_MAP["telegram_id"])
    return TELEGRAM_ID


async def handle_telegram_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["telegram_id"] = update.message.text.strip()
    await update.message.reply_text(PROMPT_MAP["phone"])
    return PHONE


async def handle_phone(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    text = update.message.text.strip()
    context.user_data["phone"] = "Not mentioned" if text.lower() in ("skip", "no", "0", "-") else text
    await update.message.reply_text(PROMPT_MAP["country"])
    return COUNTRY


async def handle_country(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["country"] = update.message.text.strip()
    await update.message.reply_text(PROMPT_MAP["has_api"], reply_markup=_yes_no_keyboard())
    return HAS_API


async def handle_has_api(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.callback_query.answer()
    context.user_data["has_api"] = update.callback_query.data
    await update.callback_query.message.reply_text(PROMPT_MAP["experience"], reply_markup=_yes_no_keyboard())
    return EXPERIENCE


async def handle_experience(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.callback_query.answer()
    context.user_data["experience"] = update.callback_query.data
    await update.callback_query.message.reply_text(PROMPT_MAP["business"])
    return BUSINESS


async def handle_business(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["business"] = update.message.text.strip()
    await update.message.reply_text(PROMPT_MAP["other_work"], reply_markup=_yes_no_keyboard())
    return OTHER_WORK


async def handle_other_work(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.callback_query.answer()
    context.user_data["other_work"] = update.callback_query.data
    return await show_summary(update, context)


# ── Summary & confirmation ────────────────────────────────────────────────────

async def show_summary(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    summary = _build_summary(context.user_data)
    summary += (
        "\n\n---\n\n"
        "✅ If everything is correct — press \"Yes, everything is correct\"\n"
        "✏️ If you need to correct something — press \"No, I want to correct something\""
    )
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Yes, everything is correct", callback_data="confirm_yes")],
        [InlineKeyboardButton("✏️ No, I want to correct something", callback_data="confirm_no")],
    ])
    msg = update.callback_query.message if update.callback_query else update.message
    await msg.reply_text(summary, reply_markup=keyboard)
    return CONFIRM


async def handle_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.callback_query.answer()
    choice = update.callback_query.data

    if choice == "confirm_yes":
        _save_response(dict(context.user_data))
        data = context.user_data
        lines = [f"• {LABEL_MAP[k]}: {data.get(k, '—')}" for k in KEY_ORDER]
        final_msg = (
            "✅ The form has been successfully completed!\n\n"
            "Thank you for your answers!\n\n"
            "📋 Your information:\n" + "\n".join(lines) + "\n\n"
            f"📅 Date of completion: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
            "📞 We have already passed your information to our manager, "
            "who will contact you within the next 24 hours.\n\n"
            "Have a nice day ⭐!"
        )
        await update.callback_query.message.reply_text(final_msg)
        return ConversationHandler.END

    # Show field selector for correction
    buttons = [
        [InlineKeyboardButton(f"{i+1}. {LABEL_MAP[k]}", callback_data=f"fix_{k}")]
        for i, k in enumerate(KEY_ORDER)
    ]
    buttons.append([InlineKeyboardButton("🔙 Back to summary", callback_data="back_summary")])
    await update.callback_query.message.reply_text(
        "Which field would you like to correct?",
        reply_markup=InlineKeyboardMarkup(buttons),
    )
    return CORRECT_FIELD


async def handle_correct_field(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.callback_query.answer()
    data = update.callback_query.data

    if data == "back_summary":
        return await show_summary(update, context)

    key = data.replace("fix_", "")
    context.user_data["_correcting"] = key
    input_type = TYPE_MAP[key]

    if input_type == "yesno":
        await update.callback_query.message.reply_text(
            f"Please answer again: {PROMPT_MAP[key]}",
            reply_markup=_yes_no_keyboard(),
        )
        return CORRECT_FIELD
    else:
        await update.callback_query.message.reply_text(f"Please enter a new value for '{LABEL_MAP[key]}':")
        return CORRECT_FIELD


async def handle_correction_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    key = context.user_data.get("_correcting")
    if not key:
        return CORRECT_FIELD

    text = update.message.text.strip()

    if key == "dob":
        if not _is_valid_date(text):
            await update.message.reply_text(
                "❌ Wrong date format. Use DD.MM.YYYY (e.g. 15.05.1990). Try again:"
            )
            return CORRECT_FIELD
    elif key == "phone":
        text = "Not mentioned" if text.lower() in ("skip", "no", "0", "-") else text

    context.user_data[key] = text
    del context.user_data["_correcting"]
    return await show_summary(update, context)


async def handle_correction_yesno(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    key = context.user_data.get("_correcting")
    if not key:
        return CORRECT_FIELD
    await update.callback_query.answer()
    context.user_data[key] = update.callback_query.data
    del context.user_data["_correcting"]
    return await show_summary(update, context)


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text("❌ Cancelled. Send /start to begin again.")
    return ConversationHandler.END


# ── App setup ─────────────────────────────────────────────────────────────────

def main() -> None:
    app = Application.builder().token(BOT_TOKEN).build()

    conv = ConversationHandler(
        entry_points=[CommandHandler("start", start)],
        per_message=False,
        states={
            NAME: [
                CallbackQueryHandler(interested,      pattern="^interested$"),
                CallbackQueryHandler(not_interested,  pattern="^not_interested$"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_name),
            ],
            DOB:         [MessageHandler(filters.TEXT & ~filters.COMMAND, handle_dob)],
            TELEGRAM_ID: [MessageHandler(filters.TEXT & ~filters.COMMAND, handle_telegram_id)],
            PHONE:       [MessageHandler(filters.TEXT & ~filters.COMMAND, handle_phone)],
            COUNTRY:     [MessageHandler(filters.TEXT & ~filters.COMMAND, handle_country)],
            HAS_API:     [CallbackQueryHandler(handle_has_api, pattern="^(yes|no)$")],
            EXPERIENCE:  [CallbackQueryHandler(handle_experience, pattern="^(yes|no)$")],
            BUSINESS:    [MessageHandler(filters.TEXT & ~filters.COMMAND, handle_business)],
            OTHER_WORK:  [CallbackQueryHandler(handle_other_work, pattern="^(yes|no)$")],
            CONFIRM: [CallbackQueryHandler(handle_confirm, pattern="^confirm_(yes|no)$")],
            CORRECT_FIELD: [
                CallbackQueryHandler(handle_correct_field,  pattern="^(fix_|back_summary)"),
                CallbackQueryHandler(handle_correction_yesno, pattern="^(yes|no)$"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_correction_text),
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        allow_reentry=True,
    )

    app.add_handler(conv)
    logger.info("SkyPay Bot started...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
