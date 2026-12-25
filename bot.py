import os
import asyncio
import logging
from datetime import datetime, timezone
from dotenv import load_dotenv
import discord
from discord.ext import commands
from discord import app_commands
import aiosqlite

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = int(os.getenv("GUILD_ID", "0"))
DB_PATH = os.getenv("DB_PATH", "alnashama.db")
LOG_CHANNEL_ID = int(os.getenv("LOG_CHANNEL_ID", "0"))
ADMIN_ROLE_IDS = {int(x) for x in os.getenv("ADMIN_ROLE_IDS", "").split(",") if x.strip().isdigit()}
MIN_AGE = 13  # الحد الأدنى حسب شروط ديسكورد؛ قد يختلف حسب البلد

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("النشامى")

intents = discord.Intents.default()
intents.members = True
intents.message_content = False
bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)

LEVELS = [
    ("مبتدئ", 0), ("برونزي", 100), ("فضي", 250), ("ذهبي", 500),
    ("بلاتيني", 850), ("ماسي", 1300), ("أسطوري", 2000), ("ملك الكلان", 3000)
]

def level_for(points: int):
    current = LEVELS[0][0]
    next_points = None
    for name, threshold in LEVELS:
        if points >= threshold:
            current = name
        elif next_points is None:
            next_points = threshold
    return current, next_points

def is_staff(member: discord.Member) -> bool:
    return member.guild_permissions.administrator or any(r.id in ADMIN_ROLE_IDS for r in member.roles)

async def db_exec(query, params=()):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(query, params)
        await db.commit()

async def db_one(query, params=()):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(query, params)
        row = await cur.fetchone()
        await cur.close()
        return row

async def db_all(query, params=()):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(query, params)
        rows = await cur.fetchall()
        await cur.close()
        return rows

async def setup_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript("""
        CREATE TABLE IF NOT EXISTS players(
            user_id INTEGER PRIMARY KEY, game_name TEXT DEFAULT '',
            ff_id TEXT DEFAULT '', age INTEGER DEFAULT 0, game_level TEXT DEFAULT '',
            hours TEXT DEFAULT '', tournament_exp TEXT DEFAULT '', rules_ok TEXT DEFAULT '',
            wins INTEGER DEFAULT 0, points INTEGER DEFAULT 0, rating INTEGER DEFAULT 50,
            status TEXT DEFAULT 'عضو', created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS applications(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, game_name TEXT,
            ff_id TEXT, age INTEGER, game_level TEXT, hours TEXT,
            tournament_exp TEXT, rules_ok TEXT, status TEXT DEFAULT 'قيد المراجعة',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS records(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, kind TEXT,
            amount INTEGER DEFAULT 0, note TEXT DEFAULT '', actor_id INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS requests(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, kind TEXT,
            body TEXT, status TEXT DEFAULT 'قيد المراجعة',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS absences(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, details TEXT,
            status TEXT DEFAULT 'قيد المراجعة', created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """)
        await db.commit()

async def log_to_staff(guild, message):
    if LOG_CHANNEL_ID:
        ch = guild.get_channel(LOG_CHANNEL_ID)
        if ch:
            await ch.send(message)

class ApplicationModal(discord.ui.Modal, title="طلب الانضمام إلى كلان النشامى"):
    game_name = discord.ui.TextInput(label="اسمك داخل اللعبة", max_length=32)
    ff_id = discord.ui.TextInput(label="معرّفك في فري فاير", max_length=24)
    age = discord.ui.TextInput(label="كم عمرك؟", max_length=2)
    game_level = discord.ui.TextInput(label="ما مستواك داخل اللعبة؟", max_length=50)
    hours = discord.ui.TextInput(label="كم ساعة تلعب يومياً؟", max_length=40)
    tournament_exp = discord.ui.TextInput(label="هل لديك خبرة في البطولات؟", max_length=100)
    rules_ok = discord.ui.TextInput(label="هل توافق على قوانين الكلان؟", max_length=10)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            age = int(str(self.age.value).strip())
        except ValueError:
            return await interaction.response.send_message("يرجى كتابة العمر بالأرقام.", ephemeral=True)
        if age < MIN_AGE:
            return await interaction.response.send_message(
                f"عذراً، يجب أن يكون عمرك {MIN_AGE} سنة على الأقل لاستخدام ديسكورد.", ephemeral=True
            )
        if str(self.rules_ok.value).strip().lower() not in ["نعم", "أوافق", "موافق"]:
            return await interaction.response.send_message("يجب الموافقة على قوانين الكلان لإكمال التقديم.", ephemeral=True)

        await db_exec("""INSERT INTO applications
        (user_id, game_name, ff_id, age, game_level, hours, tournament_exp, rules_ok)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (interaction.user.id, self.game_name.value, self.ff_id.value, age,
         self.game_level.value, self.hours.value, self.tournament_exp.value, self.rules_ok.value))

        app = await db_one("SELECT id FROM applications WHERE user_id=? ORDER BY id DESC LIMIT 1", (interaction.user.id,))
        app_id = app[0] if app else 0
        await interaction.response.send_message(
            f"تم استلام طلبك بنجاح 💎\\nرقم الطلب: **{app_id}**\\nسيقوم فريق الإدارة بمراجعته.", ephemeral=True
        )
        await log_to_staff(interaction.guild,
            f"📥 **طلب انضمام جديد رقم {app_id}**\\nالمتقدم: {interaction.user.mention}\\n"
            f"اسم اللعبة: {self.game_name.value}\\nالمعرّف: {self.ff_id.value}\\nالعمر: {age}\\n"
            f"المستوى: {self.game_level.value}\\nساعات اللعب: {self.hours.value}\\n"
            f"خبرة البطولات: {self.tournament_exp.value}\\nموافقة القوانين: {self.rules_ok.value}")

class TextRequestModal(discord.ui.Modal):
    def __init__(self, title, kind):
        super().__init__(title=title)
        self.kind = kind
        self.body = discord.ui.TextInput(label="اكتب التفاصيل", style=discord.TextStyle.paragraph, max_length=1000)
        self.add_item(self.body)

    async def on_submit(self, interaction):
        await db_exec("INSERT INTO requests(user_id, kind, body) VALUES(?,?,?)",
                      (interaction.user.id, self.kind, self.body.value))
        row = await db_one("SELECT id FROM requests WHERE user_id=? ORDER BY id DESC LIMIT 1", (interaction.user.id,))
        await interaction.response.send_message(f"تم استلام {self.kind}ك بنجاح. رقم الطلب: **{row[0]}**.", ephemeral=True)
        await log_to_staff(interaction.guild,
            f"📨 **{self.kind} جديد رقم {row[0]}** من {interaction.user.mention}\\n{self.body.value}")

class AbsenceModal(discord.ui.Modal, title="طلب غياب أو إجازة"):
    details = discord.ui.TextInput(label="سبب الغياب ومدته", style=discord.TextStyle.paragraph, max_length=500)
    async def on_submit(self, interaction):
        await db_exec("INSERT INTO absences(user_id, details) VALUES(?,?)",
                      (interaction.user.id, self.details.value))
        row = await db_one("SELECT id FROM absences WHERE user_id=? ORDER BY id DESC LIMIT 1", (interaction.user.id,))
        await interaction.response.send_message(f"تم إرسال طلب الغياب رقم **{row[0]}** للإدارة.", ephemeral=True)
        await log_to_staff(interaction.guild, f"🗓️ طلب غياب رقم {row[0]} من {interaction.user.mention}\\n{self.details.value}")

class AdminApplicationView(discord.ui.View):
    def __init__(self, app_id, user_id):
        super().__init__(timeout=None)
        self.app_id = app_id
        self.user_id = user_id

    @discord.ui.button(label="قبول المتقدم", style=discord.ButtonStyle.success, emoji="✅", custom_id="alnashama:approve")
    async def approve(self, interaction, button):
        if not isinstance(interaction.user, discord.Member) or not is_staff(interaction.user):
            return await interaction.response.send_message("هذا الإجراء للإدارة فقط.", ephemeral=True)
        app = await db_one("SELECT game_name, ff_id FROM applications WHERE id=?", (self.app_id,))
        if not app:
            return await interaction.response.send_message("لم يتم العثور على الطلب.", ephemeral=True)
        await db_exec("UPDATE applications SET status='مقبول' WHERE id=?", (self.app_id,))
        await db_exec("""INSERT OR IGNORE INTO players(user_id, game_name, ff_id, status)
                         VALUES(?,?,?,'عضو جديد')""", (self.user_id, app[0], app[1]))
        member = interaction.guild.get_member(self.user_id)
        if member:
            role = discord.utils.get(interaction.guild.roles, name="عضو جديد")
            if role:
                await member.add_roles(role, reason="قبول طلب انضمام إلى كلان النشامى")
            try:
                await member.send("مبروك! تم قبول طلبك للانضمام إلى كلان النشامى 💎")
            except discord.Forbidden:
                pass
        await interaction.response.send_message("تم قبول المتقدم وتسجيله في قاعدة بيانات الكلان.", ephemeral=True)
        await interaction.message.edit(view=None)

    @discord.ui.button(label="رفض المتقدم", style=discord.ButtonStyle.danger, emoji="❌", custom_id="alnashama:reject")
    async def reject(self, interaction, button):
        if not isinstance(interaction.user, discord.Member) or not is_staff(interaction.user):
            return await interaction.response.send_message("هذا الإجراء للإدارة فقط.", ephemeral=True)
        await db_exec("UPDATE applications SET status='مرفوض' WHERE id=?", (self.app_id,))
        member = interaction.guild.get_member(self.user_id)
        if member:
            try:
                await member.send("نشكرك على اهتمامك بكلان النشامى. لم يتم قبول طلبك هذه المرة.")
            except discord.Forbidden:
                pass
        await interaction.response.send_message("تم رفض الطلب وتسجيل القرار.", ephemeral=True)
        await interaction.message.edit(view=None)

class MainPanel(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="تقديم طلب انضمام", style=discord.ButtonStyle.primary, emoji="📝", custom_id="alnashama:apply")
    async def apply(self, interaction, button):
        await interaction.response.send_modal(ApplicationModal())

    @discord.ui.button(label="بطاقتي", style=discord.ButtonStyle.secondary, emoji="🪪", custom_id="alnashama:profile")
    async def profile(self, interaction, button):
        row = await db_one("SELECT game_name, ff_id, wins, points, rating, status FROM players WHERE user_id=?", (interaction.user.id,))
        if not row:
            return await interaction.response.send_message("لا يوجد ملف لاعب لك بعد. قدّم طلب انضمام أولاً.", ephemeral=True)
        level, next_points = level_for(row[3])
        embed = discord.Embed(title="💎 بطاقة لاعب من النشامى", color=0x42CFFF)
        embed.add_field(name="اسم اللاعب", value=row[0] or "غير مسجل", inline=True)
        embed.add_field(name="معرّف فري فاير", value=row[1] or "غير مسجل", inline=True)
        embed.add_field(name="الرتبة", value=row[5], inline=True)
        embed.add_field(name="عدد الانتصارات", value=str(row[2]), inline=True)
        embed.add_field(name="تقييم اللاعب", value=f"{row[4]}/100", inline=True)
        embed.add_field(name="النقاط والمستوى", value=f"{row[3]} نقطة — {level}", inline=False)
        if next_points:
            embed.set_footer(text=f"يتبقى {next_points-row[3]} نقطة للمستوى التالي")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @discord.ui.button(label="المتصدرون", style=discord.ButtonStyle.success, emoji="🏆", custom_id="alnashama:leaders")
    async def leaders(self, interaction, button):
        rows = await db_all("SELECT game_name, points, wins FROM players ORDER BY points DESC LIMIT 10")
        if not rows:
            return await interaction.response.send_message("لا توجد بيانات لاعبين حتى الآن.", ephemeral=True)
        lines = [f"**{i}. {r[0]}** — {r[1]} نقطة — {r[2]} انتصار" for i, r in enumerate(rows, 1)]
        embed = discord.Embed(title="🏆 متصدرو كلان النشامى", description="\\n".join(lines), color=0x42CFFF)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @discord.ui.button(label="شكوى", style=discord.ButtonStyle.danger, emoji="📨", custom_id="alnashama:complaint")
    async def complaint(self, interaction, button):
        await interaction.response.send_modal(TextRequestModal("تقديم شكوى", "شكوى"))

    @discord.ui.button(label="اقتراح", style=discord.ButtonStyle.secondary, emoji="💡", custom_id="alnashama:suggestion")
    async def suggestion(self, interaction, button):
        await interaction.response.send_modal(TextRequestModal("إرسال اقتراح", "اقتراح"))

    @discord.ui.button(label="طلب غياب", style=discord.ButtonStyle.secondary, emoji="🗓️", custom_id="alnashama:absence")
    async def absence(self, interaction, button):
        await interaction.response.send_modal(AbsenceModal())

@bot.event
async def on_ready():
    log.info("تم تشغيل بوت النشامى باسم %s", bot.user)
    bot.add_view(MainPanel())

@bot.event
async def setup_hook():
    await setup_db()
    if GUILD_ID:
        guild = discord.Object(id=GUILD_ID)
        bot.tree.copy_global_to(guild=guild)
        await bot.tree.sync(guild=guild)
    else:
        await bot.tree.sync()

@bot.tree.command(name="لوحة_النشامى", description="عرض لوحة خدمات كلان النشامى")
async def panel(interaction: discord.Interaction):
    embed = discord.Embed(
        title="💎 بوت النشامى الرسمي",
        description="اختر الخدمة المطلوبة من الأزرار التالية. جميع الخدمات باللغة العربية.",
        color=0x42CFFF
    )
    embed.add_field(name="خدمات اللاعبين", value="بطاقتك • المتصدرون • التقديم • الغياب • الشكاوى والاقتراحات", inline=False)
    await interaction.response.send_message(embed=embed, view=MainPanel())

@bot.tree.command(name="مراجعة_المتقدمين", description="عرض طلبات الانضمام المعلقة للإدارة")
async def pending(interaction: discord.Interaction):
    if not isinstance(interaction.user, discord.Member) or not is_staff(interaction.user):
        return await interaction.response.send_message("هذا الأمر للإدارة فقط.", ephemeral=True)
    rows = await db_all("""SELECT id,user_id,game_name,ff_id,age,game_level,hours,tournament_exp
                           FROM applications WHERE status='قيد المراجعة' ORDER BY id DESC LIMIT 10""")
    if not rows:
        return await interaction.response.send_message("لا توجد طلبات معلقة.", ephemeral=True)
    await interaction.response.send_message(f"يوجد **{len(rows)}** طلبات معلقة. تفاصيلها محفوظة في سجل التقديمات.", ephemeral=True)
    for r in rows:
        embed = discord.Embed(title=f"طلب انضمام رقم {r[0]}", color=0x42CFFF)
        embed.add_field(name="المتقدم", value=f"<@{r[1]}>", inline=True)
        embed.add_field(name="اسم اللعبة", value=r[2], inline=True)
        embed.add_field(name="المعرّف", value=r[3], inline=True)
        embed.add_field(name="العمر", value=str(r[4]), inline=True)
        embed.add_field(name="المستوى", value=r[5], inline=True)
        embed.add_field(name="ساعات اللعب", value=r[6], inline=True)
        embed.add_field(name="خبرة البطولات", value=r[7], inline=False)
        await interaction.channel.send(embed=embed, view=AdminApplicationView(r[0], r[1]))

@bot.command(name="إضافة_نقاط")
async def add_points(ctx, member: discord.Member, amount: int, *, reason="بدون سبب"):
    if not is_staff(ctx.author):
        return await ctx.reply("هذا الأمر للإدارة فقط.")
    if amount <= 0 or amount > 1000:
        return await ctx.reply("يجب أن تكون النقاط بين 1 و1000.")
    await db_exec("INSERT OR IGNORE INTO players(user_id) VALUES(?)", (member.id,))
    await db_exec("UPDATE players SET points=points+? WHERE user_id=?", (amount, member.id))
    await db_exec("INSERT INTO records(user_id,kind,amount,note,actor_id) VALUES(?,?,?,?,?)",
                  (member.id, "إضافة نقاط", amount, reason, ctx.author.id))
    row = await db_one("SELECT points FROM players WHERE user_id=?", (member.id,))
    level, _ = level_for(row[0])
    await ctx.reply(f"تمت إضافة {amount} نقطة إلى {member.mention}. رصيده الآن {row[0]}، ومستواه {level}.")

@bot.command(name="خصم_نقاط")
async def remove_points(ctx, member: discord.Member, amount: int, *, reason="بدون سبب"):
    if not is_staff(ctx.author):
        return await ctx.reply("هذا الأمر للإدارة فقط.")
    if amount <= 0 or amount > 1000:
        return await ctx.reply("يجب أن يكون الخصم بين 1 و1000.")
    await db_exec("INSERT OR IGNORE INTO players(user_id) VALUES(?)", (member.id,))
    await db_exec("UPDATE players SET points=MAX(0,points-?) WHERE user_id=?", (amount, member.id))
    await db_exec("INSERT INTO records(user_id,kind,amount,note,actor_id) VALUES(?,?,?,?,?)",
                  (member.id, "خصم نقاط", amount, reason, ctx.author.id))
    row = await db_one("SELECT points FROM players WHERE user_id=?", (member.id,))
    await ctx.reply(f"تم خصم {amount} نقطة. الرصيد الحالي: {row[0]}.")

@bot.command(name="تسجيل_فوز")
async def add_win(ctx, member: discord.Member, amount: int = 1):
    if not is_staff(ctx.author):
        return await ctx.reply("هذا الأمر للإدارة فقط.")
    if amount < 1 or amount > 100:
        return await ctx.reply("العدد يجب أن يكون بين 1 و100.")
    await db_exec("INSERT OR IGNORE INTO players(user_id) VALUES(?)", (member.id,))
    await db_exec("UPDATE players SET wins=wins+? WHERE user_id=?", (amount, member.id))
    await db_exec("INSERT INTO records(user_id,kind,amount,actor_id) VALUES(?,?,?,?)",
                  (member.id, "تسجيل فوز", amount, ctx.author.id))
    await ctx.reply(f"تم تسجيل {amount} انتصار للاعب {member.mention}.")

@bot.command(name="إنذار")
async def warn(ctx, member: discord.Member, *, reason):
    if not is_staff(ctx.author):
        return await ctx.reply("هذا الأمر للإدارة فقط.")
    await db_exec("INSERT INTO records(user_id,kind,note,actor_id) VALUES(?,?,?,?)",
                  (member.id, "إنذار", reason, ctx.author.id))
    await ctx.reply(f"تم تسجيل إنذار على {member.mention}. السبب: {reason}")

@bot.command(name="جزاء")
async def penalty(ctx, member: discord.Member, *, reason):
    if not is_staff(ctx.author):
        return await ctx.reply("هذا الأمر للإدارة فقط.")
    await db_exec("INSERT INTO records(user_id,kind,note,actor_id) VALUES(?,?,?,?)",
                  (member.id, "جزاء", reason, ctx.author.id))
    await ctx.reply(f"تم تسجيل الجزاء على {member.mention}. السبب: {reason}")

@bot.command(name="سجل_اللاعب")
async def player_history(ctx, member: discord.Member):
    if not is_staff(ctx.author):
        return await ctx.reply("هذا الأمر للإدارة فقط.")
    rows = await db_all("SELECT kind,amount,note,created_at FROM records WHERE user_id=? ORDER BY id DESC LIMIT 10", (member.id,))
    if not rows:
        return await ctx.reply("لا يوجد سجل لهذا اللاعب.")
    lines = [f"• {r[0]} — {r[1]} — {r[2]} ({r[3]})" for r in rows]
    await ctx.reply("**سجل اللاعب:**\\n" + "\\n".join(lines))

@bot.command(name="اعتماد_نتيجة")
async def result(ctx, member: discord.Member, wins: int, *, details="نتيجة مباراة"):
    if not is_staff(ctx.author):
        return await ctx.reply("هذا الأمر للإدارة فقط.")
    if wins < 0 or wins > 100:
        return await ctx.reply("عدد الانتصارات غير صالح.")
    await db_exec("INSERT OR IGNORE INTO players(user_id) VALUES(?)", (member.id,))
    await db_exec("UPDATE players SET wins=wins+? WHERE user_id=?", (wins, member.id))
    await db_exec("INSERT INTO records(user_id,kind,amount,note,actor_id) VALUES(?,?,?,?,?)",
                  (member.id, "اعتماد نتيجة", wins, details, ctx.author.id))
    await ctx.reply(f"تم اعتماد النتيجة للاعب {member.mention}.")

if not TOKEN:
    raise RuntimeError("لم يتم العثور على DISCORD_TOKEN في ملف الإعدادات.")
bot.run(TOKEN)
