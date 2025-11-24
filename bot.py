import telebot
from telebot import types
import sqlite3

# =============== CONFIG ===============
TOKEN = "8504755164:AAF28ajl_Y2YNPKpEnUTdCpYaTT47dwQKvM"
ADMIN_ID = 7267584325

bot = telebot.TeleBot(TOKEN)

# =============== DATABASE ===============
DB = "sborkalar_plugins.db"

def init_db():
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    # Sborkalar jadvali
    c.execute("""
    CREATE TABLE IF NOT EXISTS sborkalar (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT UNIQUE,
        file_id TEXT
    )
    """)
    # Pluginlar jadvali (metadata bilan)
    c.execute("""
    CREATE TABLE IF NOT EXISTS pluginlar (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT UNIQUE,
        file_id TEXT,
        version TEXT,
        description TEXT,
        image_file_id TEXT
    )
    """)
    conn.commit()
    conn.close()

init_db()

# =============== GLOBAL STATE ===============
user_pages_sb = {}    # {user_id: page} for sborkalar
user_pages_pl = {}    # {user_id: page} for pluginlar
delete_mode = {}      # {user_id: None / "sborka" / "plugin"} - when admin choosing delete
pending_add = {}      # {user_id: {type:'sborka'/'plugin', step:int, data:dict}} - for multi-step add

# =============== UTIL: MAIN MENU ===============
def main_menu(chat_id, user_id):
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add("🧱 Sborkalar", "🔌 Pluginlar")
    if user_id == ADMIN_ID:
        markup.add("🔧 Admin panel")
    bot.send_message(chat_id, "🏠 Asosiy menyu", reply_markup=markup)

# =============== START ===============
@bot.message_handler(commands=['start'])
def start(msg):
    main_menu(msg.chat.id, msg.from_user.id)

# =============== ADMIN PANEL ===============
@bot.message_handler(func=lambda m: m.text == "🔧 Admin panel")
def admin_panel(msg):
    if msg.from_user.id != ADMIN_ID:
        return bot.send_message(msg.chat.id, "❌ Siz admin emassiz!")
    # reset modes
    delete_mode[msg.from_user.id] = None
    pending_add.pop(msg.from_user.id, None)

    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    # sborka controls
    markup.add("➕ Sborka qo‘shish", "❌ Sborka o‘chirish")
    # plugin controls
    markup.add("➕ Plugin qo‘shish", "❌ Plugin o‘chirish")
    # back
    markup.add("⬅️ Orqaga")
    bot.send_message(msg.chat.id, "🔧 Admin panel", reply_markup=markup)

# =============== ADD SBORKA (simple) ===============
@bot.message_handler(func=lambda m: m.text == "➕ Sborka qo‘shish")
def start_add_sborka(msg):
    if msg.from_user.id != ADMIN_ID:
        return
    # set pending add type
    pending_add[msg.from_user.id] = {"type":"sborka", "step":1, "data":{}}
    bot.send_message(msg.chat.id, "📁 Sborka faylini yuboring (.zip/.rar yoki boshqa document).")

def handle_sborka_file(msg):
    # This is called from generic handler when pending_add exists and type==sborka and step==1
    info = pending_add.get(msg.from_user.id)
    if not info or info.get("type") != "sborka":
        return False
    if msg.content_type != "document":
        bot.send_message(msg.chat.id, "❌ Iltimos, fayl (document) yuboring.")
        return True
    file_id = msg.document.file_id
    name = msg.document.file_name
    # save to DB
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    try:
        c.execute("INSERT INTO sborkalar (name, file_id) VALUES (?, ?)", (name, file_id))
        conn.commit()
        bot.send_message(msg.chat.id, f"✅ Sborka qo‘shildi: *{name}*", parse_mode="Markdown")
    except sqlite3.IntegrityError:
        bot.send_message(msg.chat.id, "❌ Bunday nomdagi sborka mavjud. Iltimos nomni o‘zgartiring yoki o‘chirib qayta qo‘shing.")
    conn.close()
    pending_add.pop(msg.from_user.id, None)
    admin_panel(msg)
    return True

# =============== ADD PLUGIN (multi-step) ===============
@bot.message_handler(func=lambda m: m.text == "➕ Plugin qo‘shish")
def start_add_plugin(msg):
    if msg.from_user.id != ADMIN_ID:
        return
    # initialize pending add for plugin
    pending_add[msg.from_user.id] = {"type":"plugin", "step":1, "data":{}}
    bot.send_message(msg.chat.id, "📁 Plugin (.jar) faylini yuboring (document sifatida).")

def handle_plugin_steps(msg):
    info = pending_add.get(msg.from_user.id)
    if not info or info.get("type") != "plugin":
        return False

    step = info["step"]
    d = info["data"]

    # STEP 1: receive file
    if step == 1:
        if msg.content_type != "document":
            bot.send_message(msg.chat.id, "❌ Iltimos, plugin faylini (document) yuboring.")
            return True
        d["file_id"] = msg.document.file_id
        d["name"] = msg.document.file_name  # default name from file
        info["step"] = 2
        bot.send_message(msg.chat.id, f"✅ Fayl qabul qilindi. Plugin nomi (default: *{d['name']}*) kiriting yoki ENTER bosib defaultni qabul qiling.", parse_mode="Markdown")
        return True

    # STEP 2: receive name (or accept default)
    if step == 2:
        # if user sends text, take it as name; if they send other type -> reject
        if msg.content_type == "text":
            text = msg.text.strip()
            if text == "":
                # keep default
                pass
            else:
                d["name"] = text
        else:
            bot.send_message(msg.chat.id, "❌ Iltimos, nomni text shaklida yuboring yoki bo‘sh qoldiring.")
            return True
        info["step"] = 3
        bot.send_message(msg.chat.id, "🔢 Version kiriting (masalan: v1.0 yoki 1.2.3). Agar yo‘q bo‘lsa 'N/A' deb yozing.")
        return True

    # STEP 3: receive version
    if step == 3:
        if msg.content_type != "text":
            bot.send_message(msg.chat.id, "❌ Iltimos, versionni text shaklida yuboring.")
            return True
        d["version"] = msg.text.strip() if msg.text.strip() != "" else "N/A"
        info["step"] = 4
        bot.send_message(msg.chat.id, "✍️ Qisqacha ta'rif yozing (ko‘p emas — bir-ikki gap). Agar yo‘q bo‘lsa 'N/A' deb yozing.")
        return True

    # STEP 4: receive description
    if step == 4:
        if msg.content_type != "text":
            bot.send_message(msg.chat.id, "❌ Iltimos, ta'rifni text shaklida yuboring.")
            return True
        d["description"] = msg.text.strip() if msg.text.strip() != "" else "N/A"
        info["step"] = 5
        bot.send_message(msg.chat.id, "🖼️ Agar rasm qo‘shmoqchi bo‘lsangiz — rasm yuboring. Agar yo‘q — yozing 'skip'.")
        return True

    # STEP 5: optional image
    if step == 5:
        if msg.content_type == "photo":
            # get highest quality photo file_id
            d["image_file_id"] = msg.photo[-1].file_id
        elif msg.content_type == "text" and msg.text.lower().strip() == "skip":
            d["image_file_id"] = None
        else:
            bot.send_message(msg.chat.id, "❌ Iltimos rasm yuboring yoki 'skip' yozing.")
            return True

        # Save plugin to DB
        conn = sqlite3.connect(DB)
        c = conn.cursor()
        try:
            c.execute(
                "INSERT INTO pluginlar (name, file_id, version, description, image_file_id) VALUES (?, ?, ?, ?, ?)",
                (d["name"], d["file_id"], d.get("version","N/A"), d.get("description","N/A"), d.get("image_file_id"))
            )
            conn.commit()
            bot.send_message(msg.chat.id, f"✅ Plugin qo‘shildi: *{d['name']}*", parse_mode="Markdown")
        except sqlite3.IntegrityError:
            bot.send_message(msg.chat.id, "❌ Bunday nomdagi plugin mavjud. Iltimos nomni o‘zgartiring yoki mavjudini o‘chirib qayta qo‘shing.")
        conn.close()

        pending_add.pop(msg.from_user.id, None)
        admin_panel(msg)
        return True

    return True

# =============== DELETE FLOWS ===============
@bot.message_handler(func=lambda m: m.text == "❌ Sborka o‘chirish")
def start_delete_sborka(msg):
    if msg.from_user.id != ADMIN_ID:
        return
    delete_mode[msg.from_user.id] = "sborka"
    # show sborkalar as reply keyboard (2 per row for delete)
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT name FROM sborkalar")
    data = [x[0] for x in c.fetchall()]
    conn.close()

    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    row = []
    count = 0
    for name in data:
        row.append(name)
        count += 1
        if count == 2:
            markup.add(*row); row=[]; count=0
    if row: markup.add(*row)
    markup.add("⬅️ Orqaga")
    bot.send_message(msg.chat.id, "❌ Qaysi sborkani o‘chirmoqchisiz? (Nomni bosing)", reply_markup=markup)

@bot.message_handler(func=lambda m: m.text == "❌ Plugin o‘chirish")
def start_delete_plugin(msg):
    if msg.from_user.id != ADMIN_ID:
        return
    delete_mode[msg.from_user.id] = "plugin"
    # show plugins
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT name FROM pluginlar")
    data = [x[0] for x in c.fetchall()]
    conn.close()

    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    row = []; count=0
    for name in data:
        row.append(name); count+=1
        if count==2:
            markup.add(*row); row=[]; count=0
    if row: markup.add(*row)
    markup.add("⬅️ Orqaga")
    bot.send_message(msg.chat.id, "❌ Qaysi pluginni o‘chirmoqchisiz? (Nomni bosing)", reply_markup=markup)

def perform_delete(msg, name, mode):
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    if mode == "sborka":
        c.execute("DELETE FROM sborkalar WHERE name = ?", (name,))
    else:
        c.execute("DELETE FROM pluginlar WHERE name = ?", (name,))
    conn.commit()
    conn.close()
    bot.send_message(msg.chat.id, f"🗑 {mode.capitalize()} o‘chirildi: *{name}*", parse_mode="Markdown")
    # return to admin panel
    delete_mode[msg.from_user.id] = None
    admin_panel(msg)

# =============== KEYBOARDS WITH PAGINATION ===============
def keyboard_for_sborkalar(page):
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT id, name FROM sborkalar ORDER BY id")
    items = c.fetchall()  # list of (id, name)
    conn.close()

    per_page = 10
    pages = max(1, (len(items) + per_page - 1) // per_page)
    if page < 1: page = 1
    if page > pages: page = pages

    start_i = (page-1)*per_page
    page_items = items[start_i:start_i+per_page]

    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    row=[]; count=0
    for _id, name in page_items:
        row.append(name)
        count+=1
        if count==5:
            markup.add(*row); row=[]; count=0
    if row: markup.add(*row)

    nav=[]
    if page>1: nav.append("⬅️ Oldingi")
    if page<pages: nav.append("➡️ Keyingi")
    if nav: markup.add(*nav)
    markup.add("⬅️ Orqaga")
    return markup, pages

def keyboard_for_pluginlar(page):
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT id, name FROM pluginlar ORDER BY id")
    items = c.fetchall()
    conn.close()

    per_page=10
    pages = max(1, (len(items)+per_page-1)//per_page)
    if page<1: page=1
    if page>pages: page=pages

    start_i=(page-1)*per_page
    page_items = items[start_i:start_i+per_page]

    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    row=[]; count=0
    for _id, name in page_items:
        row.append(name)
        count+=1
        if count==5:
            markup.add(*row); row=[]; count=0
    if row: markup.add(*row)

    nav=[]
    if page>1: nav.append("⬅️ Oldingi")
    if page<pages: nav.append("➡️ Keyingi")
    if nav: markup.add(*nav)
    markup.add("⬅️ Orqaga")
    return markup, pages

# =============== SHOW SBORKALAR / PLUGINLAR ===============
@bot.message_handler(func=lambda m: m.text == "🧱 Sborkalar")
def show_sborkalar(msg):
    user_pages_sb[msg.from_user.id] = 1
    markup, pages = keyboard_for_sborkalar(1)
    # check empty
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM sborkalar")
    total = c.fetchone()[0]
    conn.close()
    if total == 0:
        return bot.send_message(msg.chat.id, "❌ Hozircha sborkalar yo‘q.", reply_markup=types.ReplyKeyboardMarkup(resize_keyboard=True).add("⬅️ Orqaga"))
    bot.send_message(msg.chat.id, "📦 Sborkalar:", reply_markup=markup)

@bot.message_handler(func=lambda m: m.text == "🔌 Pluginlar")
def show_plugins(msg):
    user_pages_pl[msg.from_user.id] = 1
    markup, pages = keyboard_for_pluginlar(1)
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM pluginlar")
    total = c.fetchone()[0]
    conn.close()
    if total == 0:
        return bot.send_message(msg.chat.id, "❌ Hozircha pluginlar yo‘q.", reply_markup=types.ReplyKeyboardMarkup(resize_keyboard=True).add("⬅️ Orqaga"))
    bot.send_message(msg.chat.id, "🔌 Pluginlar:", reply_markup=markup)

# =============== PAGE NAV HANDLER (shared) ===============
@bot.message_handler(func=lambda m: m.text in ["⬅️ Oldingi", "➡️ Keyingi"])
def change_page(msg):
    # determine which list user currently sees by checking stored pages existence
    uid = msg.from_user.id
    if uid in user_pages_sb:
        # sborka nav
        page = user_pages_sb.get(uid,1)
        if msg.text == "⬅️ Oldingi": page -= 1
        else: page += 1
        user_pages_sb[uid] = page
        markup, pages = keyboard_for_sborkalar(page)
        bot.send_message(msg.chat.id, f"📄 Sahifa: {page}/{pages}", reply_markup=markup)
        return
    if uid in user_pages_pl:
        page = user_pages_pl.get(uid,1)
        if msg.text == "⬅️ Oldingi": page -= 1
        else: page += 1
        user_pages_pl[uid] = page
        markup, pages = keyboard_for_pluginlar(page)
        bot.send_message(msg.chat.id, f"📄 Sahifa: {page}/{pages}", reply_markup=markup)
        return
    # fallback: go to main menu
    main_menu(msg.chat.id, uid)

# =============== GENERIC MESSAGE HANDLER ===============
@bot.message_handler(func=lambda m: True, content_types=['text','document','photo'])
def generic_handler(msg):
    uid = msg.from_user.id
    text = msg.text if msg.content_type == 'text' else None

    # 1) If we are in pending_add flow -> route to handler
    if uid in pending_add:
        info = pending_add[uid]
        if info["type"] == "sborka":
            handled = handle_sborka_file(msg)
            if handled: return
        elif info["type"] == "plugin":
            handled = handle_plugin_steps(msg)
            if handled: return

    # 2) If delete_mode is active for admin
    mode = delete_mode.get(uid)
    if mode == "sborka" and text:
        if text == "⬅️ Orqaga":
            delete_mode[uid] = None
            return admin_panel(msg)
        # attempt delete
        # confirm exists
        conn = sqlite3.connect(DB)
        c = conn.cursor()
        c.execute("SELECT 1 FROM sborkalar WHERE name = ?", (text,))
        exists = c.fetchone()
        conn.close()
        if exists:
            return perform_delete(msg, text, "sborka")
        else:
            return bot.send_message(msg.chat.id, "❌ Bunday sborka topilmadi.")
    if mode == "plugin" and text:
        if text == "⬅️ Orqaga":
            delete_mode[uid] = None
            return admin_panel(msg)
        conn = sqlite3.connect(DB)
        c = conn.cursor()
        c.execute("SELECT 1 FROM pluginlar WHERE name = ?", (text,))
        exists = c.fetchone()
        conn.close()
        if exists:
            return perform_delete(msg, text, "plugin")
        else:
            return bot.send_message(msg.chat.id, "❌ Bunday plugin topilmadi.")

    # 3) Orqaga global
    if text == "⬅️ Orqaga":
        # clear page context
        user_pages_sb.pop(uid, None)
        user_pages_pl.pop(uid, None)
        delete_mode[uid] = None
        pending_add.pop(uid, None)
        return main_menu(msg.chat.id, uid)

    # 4) If user clicked a sborka name -> send document
    if text:
        # check sborka
        conn = sqlite3.connect(DB)
        c = conn.cursor()
        c.execute("SELECT file_id FROM sborkalar WHERE name = ?", (text,))
        row = c.fetchone()
        if row:
            conn.close()
            return bot.send_document(msg.chat.id, row[0], caption=f"📦 *{text}*", parse_mode="Markdown")
        # check plugin
        c = conn.cursor()
        c.execute("SELECT file_id, version, description, image_file_id FROM pluginlar WHERE name = ?", (text,))
        prow = c.fetchone()
        conn.close()
        if prow:
            file_id, version, description, image_file_id = prow
            # send image first (if exists) then document with caption including meta
            caption = f"🔌 *{text}*\n🔢 Version: {version}\n📝 {description}"
            if image_file_id:
                try:
                    bot.send_photo(msg.chat.id, image_file_id, caption=caption, parse_mode="Markdown")
                except Exception:
                    # fallback if photo can't be sent, just send doc with caption
                    bot.send_document(msg.chat.id, file_id, caption=caption, parse_mode="Markdown")
                    return
                # then send document file separately
                bot.send_document(msg.chat.id, file_id, caption=f"Fayl: *{text}*", parse_mode="Markdown")
            else:
                bot.send_document(msg.chat.id, file_id, caption=caption, parse_mode="Markdown")
            return

    # 5) If message is document/photo but no pending add: maybe user trying to add but didn't press admin button
    if msg.content_type == "document" or msg.content_type == "photo":
        return bot.send_message(msg.chat.id, "❗ Agar admin bo‘lsangiz: Admin panel → (➕ Sborka qo‘shish / ➕ Plugin qo‘shish) tugmasini bosing va keyin fayl yuboring. Aks holda, menyudan bo‘lim tanlang.")

    # fallback
    return bot.send_message(msg.chat.id, "❓ Noma'lum buyruq. Asosiy menyuga qaytish uchun '⬅️ Orqaga' bosing yoki /start yozing.")

# =============== RUN ===============
bot.polling(none_stop=True)
