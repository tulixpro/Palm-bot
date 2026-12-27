import os, random, sqlite3, logging
from datetime import datetime, timezone
import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = int(os.getenv("GUILD_ID", "0") or 0)
STAFF_ROLE_ID = int(os.getenv("STAFF_ROLE_ID", "0") or 0)
DISPATCH_CHANNEL_ID = int(os.getenv("DISPATCH_CHANNEL_ID", "0") or 0)
APPLICATION_CHANNEL_ID = int(os.getenv("APPLICATION_CHANNEL_ID", "0") or 0)
TICKET_CATEGORY_ID = int(os.getenv("TICKET_CATEGORY_ID", "0") or 0)
LOG_CHANNEL_ID = int(os.getenv("LOG_CHANNEL_ID", "0") or 0)
DB_PATH = os.getenv("DATABASE_PATH", "notruf_hamburg.sqlite3")
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("notruf-hamburg")

def db():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    c.executescript("""
    CREATE TABLE IF NOT EXISTS profiles(guild INTEGER,user INTEGER,roblox TEXT,callsign TEXT DEFAULT '',faction TEXT DEFAULT 'Zivilist',PRIMARY KEY(guild,user));
    CREATE TABLE IF NOT EXISTS calls(id INTEGER PRIMARY KEY AUTOINCREMENT,guild INTEGER,user INTEGER,location TEXT,description TEXT,priority TEXT,status TEXT DEFAULT 'Offen',assigned TEXT DEFAULT '',created TEXT,department TEXT DEFAULT 'Allgemein');
    CREATE TABLE IF NOT EXISTS applications(id INTEGER PRIMARY KEY AUTOINCREMENT,guild INTEGER,user INTEGER,roblox TEXT,faction TEXT,experience TEXT,motivation TEXT,status TEXT DEFAULT 'Offen');
    CREATE TABLE IF NOT EXISTS duty(guild INTEGER,user INTEGER,faction TEXT,callsign TEXT,started TEXT,status TEXT DEFAULT 'Verfügbar',PRIMARY KEY(guild,user));
    CREATE TABLE IF NOT EXISTS warnings(id INTEGER PRIMARY KEY AUTOINCREMENT,guild INTEGER,user INTEGER,staff INTEGER,reason TEXT);
    CREATE TABLE IF NOT EXISTS vehicles(id INTEGER PRIMARY KEY AUTOINCREMENT,guild INTEGER,user INTEGER,vehicle TEXT,plate TEXT);
    """)
    for table, column, definition in [("calls", "department", "TEXT DEFAULT 'Allgemein'"), ("duty", "status", "TEXT DEFAULT 'Verfügbar'")]:
        cols = {row["name"] for row in c.execute(f"PRAGMA table_info({table})")}
        if column not in cols:
            c.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    return c

def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def is_staff(i):
    return isinstance(i.user, discord.Member) and (
        i.user.guild_permissions.administrator or i.user.guild_permissions.manage_guild or
        (STAFF_ROLE_ID and any(r.id == STAFF_ROLE_ID for r in i.user.roles))
    )

async def staff(i):
    if not is_staff(i):
        await i.response.send_message("⛔ Dafür benötigst du Teamrechte.", ephemeral=True)
        return False
    return True

async def log_to(g, message):
    ch = g.get_channel(LOG_CHANNEL_ID) if LOG_CHANNEL_ID else None
    if isinstance(ch, discord.TextChannel):
        await ch.send(message)

intents = discord.Intents.default()
intents.members = True
intents.voice_states = True
bot = commands.Bot(command_prefix="!", intents=intents)

class CloseTicket(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Ticket schließen", style=discord.ButtonStyle.danger, emoji="🔒", custom_id="nh:close")
    async def close(self, i, button):
        ch = i.channel
        owner_ok = isinstance(ch, discord.TextChannel) and ch.name.endswith(str(i.user.id))
        if not is_staff(i) and not owner_ok:
            return await i.response.send_message("Nur Ersteller oder Team können schließen.", ephemeral=True)
        if not isinstance(ch, discord.TextChannel) or not ch.name.startswith("ticket-"):
            return await i.response.send_message("Kein Ticket-Kanal.", ephemeral=True)
        await i.response.send_message("Ticket wird geschlossen.")
        await log_to(i.guild, f"Ticket {ch.name} geschlossen von {i.user}.")
        await ch.delete()

class TicketPanel(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Support-Ticket öffnen", style=discord.ButtonStyle.primary, emoji="🎫", custom_id="nh:open")
    async def open(self, i, button):
        g = i.guild
        old = discord.utils.get(g.text_channels, name=f"ticket-{i.user.id}")
        if old:
            return await i.response.send_message(f"Du hast bereits {old.mention}", ephemeral=True)
        cat = g.get_channel(TICKET_CATEGORY_ID) if TICKET_CATEGORY_ID else None
        if not isinstance(cat, discord.CategoryChannel):
            cat = None
        ow = {
            g.default_role: discord.PermissionOverwrite(view_channel=False),
            i.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)
        }
        if g.me:
            ow[g.me] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)
        role = g.get_role(STAFF_ROLE_ID) if STAFF_ROLE_ID else None
        if role:
            ow[role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)
        ch = await g.create_text_channel(f"ticket-{i.user.id}", category=cat, overwrites=ow)
        await ch.send(f"Hallo {i.user.mention}! Beschreibe dein Anliegen. Das Team hilft dir hier.", view=CloseTicket())
        await i.response.send_message(f"Ticket erstellt: {ch.mention}", ephemeral=True)

class ReviewButtons(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Annehmen", style=discord.ButtonStyle.success, custom_id="nh:accept")
    async def accept(self, i, button):
        await self.decide(i, "Angenommen")

    @discord.ui.button(label="Ablehnen", style=discord.ButtonStyle.danger, custom_id="nh:reject")
    async def reject(self, i, button):
        await self.decide(i, "Abgelehnt")

    async def decide(self, i, status):
        if not await staff(i):
            return
        e = i.message.embeds[0] if i.message.embeds else None
        if not e:
            return await i.response.send_message("Bewerbung nicht gefunden.", ephemeral=True)
        aid = next((f.value for f in e.fields if f.name == "Bewerbungs-ID"), "")
        if not aid.isdigit():
            return await i.response.send_message("ID fehlt.", ephemeral=True)
        c = db()
        c.execute("UPDATE applications SET status=? WHERE id=? AND guild=?", (status, int(aid), i.guild_id))
        c.commit()
        c.close()
        e.add_field(name="Entscheidung", value=f"{status} von {i.user.mention}", inline=False)
        await i.message.edit(embed=e, view=None)
        await i.response.send_message(f"Bewerbung #{aid}: {status}.", ephemeral=True)

@bot.event
async def on_ready():
    bot.add_view(TicketPanel())
    bot.add_view(CloseTicket())
    bot.add_view(ReviewButtons())
    if GUILD_ID:
        g = discord.Object(id=GUILD_ID)
        bot.tree.copy_global_to(guild=g)
        await bot.tree.sync(guild=g)
    else:
        await bot.tree.sync()
    log.info("Online als %s", bot.user)

@bot.tree.command(name="hilfe", description="Zeigt die Bot-Befehle.")
async def hilfe(i):
    e = discord.Embed(title="Notruf Hamburg | Bot-Hilfe", color=discord.Color.blurple())
    e.description = "Spieler: /profil /notruf /whitelist /fahrzeug /würfel\nLeitstelle: /dienst /status /dienstliste /leitstelle /einsatzliste /einsatzstatus /einsatzzuweisen /einsatzabschluss\nTeam: /move /ticketpanel /bewerbungen /fraktion /verwarnen /serverinfo"
    await i.response.send_message(embed=e, ephemeral=True)

@bot.tree.command(name="profil", description="Speichert deinen Roblox-Namen und Funkrufnamen.")
async def profil(i, roblox_name: str, rufname: str = ""):
    c = db()
    c.execute("INSERT INTO profiles(guild,user,roblox,callsign) VALUES(?,?,?,?) ON CONFLICT(guild,user) DO UPDATE SET roblox=excluded.roblox,callsign=excluded.callsign", (i.guild_id, i.user.id, roblox_name[:40], rufname[:24]))
    c.commit()
    c.close()
    await i.response.send_message(f"Roblox-Profil gespeichert: {roblox_name} | Rufname: {rufname or '–'}", ephemeral=True)

@bot.tree.command(name="notruf", description="Meldet einen fiktiven RP-Notruf an die Leitstelle.")
@app_commands.choices(prioritaet=[app_commands.Choice(name="Normal", value="Normal"), app_commands.Choice(name="Dringend", value="Dringend"), app_commands.Choice(name="Kritisch (RP)", value="Kritisch")])
@app_commands.choices(bereich=[app_commands.Choice(name="Polizei", value="Polizei"), app_commands.Choice(name="Feuerwehr", value="Feuerwehr"), app_commands.Choice(name="Rettungsdienst", value="Rettungsdienst"), app_commands.Choice(name="Alle Bereiche", value="Alle Bereiche")])
async def notruf(i, ort: str, beschreibung: str, prioritaet: app_commands.Choice[str], bereich: app_commands.Choice[str]):
    c = db()
    cur = c.execute("INSERT INTO calls(guild,user,location,description,priority,created,department) VALUES(?,?,?,?,?,?,?)", (i.guild_id, i.user.id, ort[:100], beschreibung[:900], prioritaet.value, stamp(), bereich.value))
    cid = cur.lastrowid
    c.commit()
    c.close()
    e = discord.Embed(title=f"RP-Notruf #{cid}", description=beschreibung[:900], color=discord.Color.red())
    e.add_field(name="Ort", value=ort[:100])
    e.add_field(name="Priorität", value=prioritaet.value)
    e.add_field(name="Zuständiger Bereich", value=bereich.value)
    e.add_field(name="Melder", value=i.user.mention)
    ch = i.guild.get_channel(DISPATCH_CHANNEL_ID) if DISPATCH_CHANNEL_ID else None
    if isinstance(ch, discord.TextChannel):
        await ch.send("Neuer RP-Notruf für die Leitstelle", embed=e)
    await i.response.send_message(f"RP-Notruf #{cid} an die Leitstelle übermittelt.", ephemeral=True)
    await log_to(i.guild, f"RP-Notruf #{cid} von {i.user.mention}")

@bot.tree.command(name="einsatzliste", description="Zeigt offene RP-Einsätze.")
async def einsatzliste(i):
    c = db()
    rows = c.execute("SELECT * FROM calls WHERE guild=? AND status!='Abgeschlossen' ORDER BY id DESC LIMIT 12", (i.guild_id,)).fetchall()
    c.close()
    if not rows:
        return await i.response.send_message("Keine offenen Einsätze.", ephemeral=True)
    e = discord.Embed(title="Offene RP-Einsätze", color=discord.Color.orange())
    for r in rows:
        e.add_field(name=f"#{r['id']} · {r['priority']} · {r['status']}", value=f"Ort: {r['location']} | Einheit: {r['assigned'] or 'Offen'}", inline=False)
    await i.response.send_message(embed=e, ephemeral=True)

@bot.tree.command(name="einsatzzuweisen", description="Weist einem RP-Einsatz eine Einheit zu.")
async def zuweisen(i, einsatz_id: int, einheit: str):
    if not await staff(i):
        return
    c = db()
    cur = c.execute("UPDATE calls SET assigned=?,status='Zugewiesen' WHERE id=? AND guild=? AND status!='Abgeschlossen'", (einheit[:80], einsatz_id, i.guild_id))
    c.commit()
    changed = cur.rowcount
    c.close()
    if not changed:
        return await i.response.send_message("Einsatz nicht gefunden oder geschlossen.", ephemeral=True)
    await i.response.send_message(f"Einsatz #{einsatz_id} an {einheit} zugewiesen.")
    await log_to(i.guild, f"Einsatz #{einsatz_id} zugewiesen: {einheit}")

@bot.tree.command(name="einsatzabschluss", description="Schließt einen RP-Einsatz mit Bericht ab.")
async def einsatzabschluss(i, einsatz_id: int, bericht: str = "Kein Bericht"):
    if not await staff(i):
        return
    c = db()
    cur = c.execute("UPDATE calls SET status='Abgeschlossen' WHERE id=? AND guild=? AND status!='Abgeschlossen'", (einsatz_id, i.guild_id))
    c.commit()
    changed = cur.rowcount
    c.close()
    if not changed:
        return await i.response.send_message("Offener Einsatz nicht gefunden.", ephemeral=True)
    await i.response.send_message(f"Einsatz #{einsatz_id} abgeschlossen. Bericht: {bericht[:700]}")
    await log_to(i.guild, f"Einsatz #{einsatz_id} abgeschlossen: {bericht[:500]}")


@app_commands.choices(neuer_status=[app_commands.Choice(name="Zugewiesen", value="Zugewiesen"), app_commands.Choice(name="Auf Anfahrt", value="Auf Anfahrt"), app_commands.Choice(name="Vor Ort", value="Vor Ort"), app_commands.Choice(name="In Bearbeitung", value="In Bearbeitung")])
@bot.tree.command(name="einsatzstatus", description="Ändert den Status eines RP-Einsatzes.")
async def einsatzstatus(i, einsatz_id: int, neuer_status: app_commands.Choice[str]):
    if not await staff(i):
        return
    c = db()
    cur = c.execute("UPDATE calls SET status=? WHERE id=? AND guild=? AND status!='Abgeschlossen'",
                    (neuer_status.value, einsatz_id, i.guild_id))
    c.commit()
    changed = cur.rowcount
    c.close()
    if not changed:
        return await i.response.send_message("Offener Einsatz nicht gefunden.", ephemeral=True)
    await i.response.send_message(f"Einsatz #{einsatz_id}: {neuer_status.value}")
    await log_to(i.guild, f"Einsatz #{einsatz_id}: Status geändert auf {neuer_status.value}.")

@bot.tree.command(name="leitstelle", description="Zeigt die aktuelle Leitstellen- und Einheitenübersicht.")
async def leitstelle(i):
    c = db()
    calls = c.execute("SELECT * FROM calls WHERE guild=? AND status!='Abgeschlossen' ORDER BY id DESC LIMIT 10", (i.guild_id,)).fetchall()
    units = c.execute("SELECT * FROM duty WHERE guild=? ORDER BY faction,callsign", (i.guild_id,)).fetchall()
    c.close()
    e = discord.Embed(title="Notruf Hamburg | Leitstelle", color=discord.Color.dark_blue())
    if calls:
        for r in calls:
            e.add_field(name=f"Einsatz #{r['id']} | {r['priority']} | {r['status']}",
                        value=f"Bereich: {r['department']} | Ort: {r['location']}\nEinheit: {r['assigned'] or 'Noch offen'}",
                        inline=False)
    else:
        e.description = "Aktuell keine offenen RP-Einsätze."
    if units:
        unit_text = "\n".join(f"- {r['faction']} | {r['callsign']} | {r['status']}" for r in units[:20])
        e.add_field(name="Aktive Einheiten", value=unit_text[:1024], inline=False)
    else:
        e.add_field(name="Aktive Einheiten", value="Keine Einheiten im Dienst.", inline=False)
    await i.response.send_message(embed=e, ephemeral=True)

@bot.tree.command(name="dienst", description="Meldet Dienstbeginn oder Dienstende.")
@app_commands.choices(aktion=[app_commands.Choice(name="Dienstbeginn", value="start"), app_commands.Choice(name="Dienstende", value="stop")])
async def dienst(i, aktion: app_commands.Choice[str], fraktion: str = "Polizei", rufname: str = "Ohne Rufname"):
    c = db()
    if aktion.value == "start":
        c.execute("INSERT INTO duty(guild,user,faction,callsign,started,status) VALUES(?,?,?,?,?, 'Verfügbar') ON CONFLICT(guild,user) DO UPDATE SET faction=excluded.faction,callsign=excluded.callsign,started=excluded.started,status='Verfügbar'", (i.guild_id, i.user.id, fraktion[:60], rufname[:30], stamp()))
        msg = f"{i.user.mention} ist im Dienst: {fraktion} | {rufname}"
    else:
        cur = c.execute("DELETE FROM duty WHERE guild=? AND user=?", (i.guild_id, i.user.id))
        if not cur.rowcount:
            c.close()
            return await i.response.send_message("Du bist nicht im Dienst.", ephemeral=True)
        msg = f"{i.user.mention} hat den Dienst beendet."
    c.commit()
    c.close()
    await i.response.send_message(msg)
    await log_to(i.guild, msg)

@bot.tree.command(name="status", description="Setzt deinen Leitstellen-Status.")
@app_commands.choices(status=[app_commands.Choice(name="Verfügbar", value="Verfügbar"), app_commands.Choice(name="Im Einsatz", value="Im Einsatz"), app_commands.Choice(name="Pause", value="Pause")])
async def status(i, status: app_commands.Choice[str]):
    c = db()
    row = c.execute("SELECT faction,callsign FROM duty WHERE guild=? AND user=?", (i.guild_id, i.user.id)).fetchone()
    if not row:
        c.close()
        return await i.response.send_message("Melde dich zuerst mit /dienst an.", ephemeral=True)
    c.execute("UPDATE duty SET status=? WHERE guild=? AND user=?", (status.value, i.guild_id, i.user.id))
    c.commit()
    c.close()
    await i.response.send_message(f"{row['callsign']} ({row['faction']}): {status.value}")
    await log_to(i.guild, f"{i.user.mention}: Status {status.value}")

@bot.tree.command(name="dienstliste", description="Zeigt alle aktiven RP-Diensteinheiten.")
async def dienstliste(i):
    c = db()
    rows = c.execute("SELECT * FROM duty WHERE guild=?", (i.guild_id,)).fetchall()
    c.close()
    if not rows:
        return await i.response.send_message("Niemand ist aktuell im Dienst.", ephemeral=True)
    e = discord.Embed(title="Aktive Diensteinheiten", color=discord.Color.blue())
    for r in rows:
        m = i.guild.get_member(r["user"])
        e.add_field(name=f"{r['faction']} · {r['callsign']}", value=f"{m.mention if m else r['user']}\nStatus: **{r['status']}**", inline=False)
    await i.response.send_message(embed=e)

@bot.tree.command(name="whitelist", description="Reicht eine RP-Fraktionsbewerbung ein.")
async def whitelist(i, roblox_name: str, fraktion: str, erfahrung: str, motivation: str):
    c = db()
    cur = c.execute("INSERT INTO applications(guild,user,roblox,faction,experience,motivation) VALUES(?,?,?,?,?,?)", (i.guild_id, i.user.id, roblox_name[:40], fraktion[:60], erfahrung[:500], motivation[:700]))
    aid = cur.lastrowid
    c.commit()
    c.close()
    e = discord.Embed(title="Neue Whitelist-Bewerbung", description=motivation[:700], color=discord.Color.blurple())
    for name, val in [("Bewerbungs-ID", str(aid)), ("Discord", i.user.mention), ("Roblox", roblox_name[:40]), ("Fraktion", fraktion[:60]), ("Erfahrung", erfahrung[:500])]:
        e.add_field(name=name, value=val, inline=False)
    ch = i.guild.get_channel(APPLICATION_CHANNEL_ID) if APPLICATION_CHANNEL_ID else None
    if isinstance(ch, discord.TextChannel):
        await ch.send(embed=e, view=ReviewButtons())
    await i.response.send_message(f"Bewerbung #{aid} eingereicht.", ephemeral=True)

@bot.tree.command(name="bewerbungen", description="Zeigt offene Whitelist-Bewerbungen.")
async def bewerbungen(i):
    if not await staff(i):
        return
    c = db()
    rows = c.execute("SELECT id,roblox,faction FROM applications WHERE guild=? AND status='Offen' ORDER BY id DESC LIMIT 15", (i.guild_id,)).fetchall()
    c.close()
    if not rows:
        return await i.response.send_message("Keine offenen Bewerbungen.", ephemeral=True)
    e = discord.Embed(title="Offene Bewerbungen", color=discord.Color.blurple())
    for r in rows:
        e.add_field(name=f"#{r['id']} · {r['roblox']}", value=r["faction"], inline=False)
    await i.response.send_message(embed=e, ephemeral=True)

@bot.tree.command(name="fraktion", description="Setzt die RP-Fraktion eines Mitglieds.")
async def fraktion(i, mitglied: discord.Member, name: str):
    if not await staff(i):
        return
    c = db()
    c.execute("INSERT INTO profiles(guild,user,roblox,faction) VALUES(?,?,?,?) ON CONFLICT(guild,user) DO UPDATE SET faction=excluded.faction", (i.guild_id, mitglied.id, mitglied.display_name, name[:60]))
    c.commit()
    c.close()
    await i.response.send_message(f"Fraktion von {mitglied.mention}: {name}")
    await log_to(i.guild, f"{i.user.mention} setzte {mitglied.mention} auf {name}")

@bot.tree.command(name="verwarnen", description="Dokumentiert eine Verwarnung.")
async def verwarnen(i, mitglied: discord.Member, grund: str):
    if not await staff(i):
        return
    c = db()
    cur = c.execute("INSERT INTO warnings(guild,user,staff,reason) VALUES(?,?,?,?)", (i.guild_id, mitglied.id, i.user.id, grund[:500]))
    wid = cur.lastrowid
    c.commit()
    c.close()
    await i.response.send_message(f"Verwarnung #{wid} für {mitglied.mention} dokumentiert.")
    await log_to(i.guild, f"Verwarnung #{wid}: {mitglied.mention} | {i.user.mention} | {grund[:500]}")

@bot.tree.command(name="fahrzeug", description="Registriert ein Fahrzeug deines RP-Charakters.")
async def fahrzeug(i, modell: str, kennzeichen: str):
    c = db()
    p = c.execute("SELECT roblox FROM profiles WHERE guild=? AND user=?", (i.guild_id, i.user.id)).fetchone()
    if not p:
        c.close()
        return await i.response.send_message("Erstelle zuerst /profil.", ephemeral=True)
    cur = c.execute("INSERT INTO vehicles(guild,user,vehicle,plate) VALUES(?,?,?,?)", (i.guild_id, i.user.id, modell[:80], kennzeichen[:20]))
    vid = cur.lastrowid
    c.commit()
    c.close()
    await i.response.send_message(f"RP-Fahrzeug #{vid}: {modell} | {kennzeichen}", ephemeral=True)

@bot.tree.command(name="move", description="Verschiebt ein Mitglied in einen Sprachkanal.")
async def move(i, mitglied: discord.Member, kanal: discord.VoiceChannel):
    if not await staff(i):
        return
    if not i.guild.me.guild_permissions.move_members:
        return await i.response.send_message("Bot braucht die Berechtigung Mitglieder verschieben.", ephemeral=True)
    if not mitglied.voice:
        return await i.response.send_message("Mitglied ist in keinem Sprachkanal.", ephemeral=True)
    await mitglied.move_to(kanal, reason=f"Teamaktion von {i.user}")
    await i.response.send_message(f"{mitglied.mention} wurde nach {kanal.mention} verschoben.")
    await log_to(i.guild, f"{i.user.mention} verschob {mitglied.mention} nach {kanal.mention}")

@bot.tree.command(name="ticketpanel", description="Postet das private Support-Ticket-Panel.")
async def ticketpanel(i):
    if not await staff(i):
        return
    e = discord.Embed(title="Notruf Hamburg | Support", description="Öffne hier ein privates Ticket für Fragen und Probleme.", color=discord.Color.blurple())
    await i.channel.send(embed=e, view=TicketPanel())
    await i.response.send_message("Ticketpanel erstellt.", ephemeral=True)

@bot.tree.command(name="serverinfo", description="Zeigt Server- und Bot-Informationen.")
async def serverinfo(i):
    g = i.guild
    e = discord.Embed(title=g.name, color=discord.Color.blurple())
    e.add_field(name="Mitglieder", value=str(g.member_count or "?"))
    e.add_field(name="Textkanäle", value=str(len(g.text_channels)))
    e.add_field(name="Sprachkanäle", value=str(len(g.voice_channels)))
    e.add_field(name="Latenz", value=f"{round(bot.latency * 1000)} ms")
    await i.response.send_message(embed=e, ephemeral=True)

@bot.tree.command(name="würfel", description="Würfelt einen W20 im RP.")
async def wuerfel(i):
    await i.response.send_message(f"{i.user.mention} würfelt {random.randint(1,20)}/20")

if not TOKEN:
    raise RuntimeError("DISCORD_TOKEN fehlt. .env.example kopieren und Token eintragen.")
bot.run(TOKEN)
