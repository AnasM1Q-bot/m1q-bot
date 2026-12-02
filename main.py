import discord
from discord.ext import commands
from discord import app_commands
import os, asyncio, subprocess, wave

TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = 1373248691443335238
intents = discord.Intents.default()
intents.voice_states = True
intents.message_content = True
intents.members = True
bot = commands.Bot(command_prefix="!", intents=intents)

user_filter = 0
user_volume = "normal"
current_sink = None
is_recording = False
live_echo = False
echo_task = None

FILTER_NAMES = {
    0: "بدون فلتر - طبيعي 100%",
    1: "خفيف - يشيل ضوضاء خفيفة",
    2: "متوسط - يشيل ضوضاء اعلى",
    3: "قوي - يشيل ضوضاء كامل + فلتر عالي",
    4: "صدى Echo"
}

def get_ffmpeg_filter():
    vol = "volume=1.8" if user_volume == "high" else "volume=0.5" if user_volume == "low" else "volume=1.0"
    if user_filter == 0: return vol
    if user_filter == 1: return f"afftdn=nr=8,{vol}"
    if user_filter == 2: return f"afftdn=nr=20,{vol}"
    if user_filter == 3: return f"highpass=f=200,afftdn=nr=35,lowpass=f=8000,{vol}"
    if user_filter == 4: return f"aecho=0.8:0.7:60:0.3|0.8:0.5:120:0.25,{vol}"
    return vol

async def echo_loop(vc):
    global live_echo
    while live_echo and vc.is_connected():
        try:
            if current_sink and current_sink.audio_data:
                for uid, audio in list(current_sink.audio_data.items()):
                    data = audio.file.getvalue()
                    if len(data) > 48000:
                        chunk = data[-48000:]
                        with open("echo_chunk.wav", "wb") as wf:
                            wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(48000)
                            wf.writeframes(chunk)
                        subprocess.run(["ffmpeg","-y","-i","echo_chunk.wav","-af","aecho=0.8:0.7:60:0.3,volume=0.6","echo_out.wav"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                        if not vc.is_playing() and os.path.exists("echo_out.wav"):
                            vc.play(discord.FFmpegPCMAudio("echo_out.wav"))
            await asyncio.sleep(0.6)
        except Exception as e:
            print(f"Echo error: {e}")
            await asyncio.sleep(0.6)

@bot.event
async def on_ready():
    print(f"Bot is online as {bot.user}")
    guild = discord.Object(id=GUILD_ID)
    bot.tree.copy_global_to(guild=guild)
    synced = await bot.tree.sync(guild=guild)
    print(f"Synced {len(synced)} commands")

@bot.tree.command(name="join", description="يدخل ويسجل علطول")
async def join(interaction: discord.Interaction):
    global current_sink, is_recording
    if not interaction.user.voice:
        await interaction.response.send_message("ادخل روم صوتي اول!", ephemeral=True); return
    await interaction.response.defer(ephemeral=True)
    channel = interaction.user.voice.channel
    vc = interaction.guild.voice_client
    if vc:
        try: await vc.disconnect(force=True)
        except: pass
        await asyncio.sleep(1)
    vc = await channel.connect()
    is_recording = True
    current_sink = discord.sinks.WaveSink()
    vc.start_recording(current_sink, lambda s, e: None, interaction.channel)
    await interaction.followup.send(f"✅ دخلت **{channel.name}** وبدأت التسجيل!", ephemeral=True)

@bot.tree.command(name="stop", description="يوقف ويطلع ويعطيك ملف لكل واحد + ملف مجمع")
async def stop(interaction: discord.Interaction):
    global is_recording, live_echo, echo_task
    vc = interaction.guild.voice_client
    if not vc:
        await interaction.response.send_message("البوت مو في روم!", ephemeral=True); return
    await interaction.response.defer(ephemeral=True)
    live_echo = False
    if echo_task: echo_task.cancel()
    try:
        if is_recording:
            vc.stop_recording()
            await asyncio.sleep(1)
    except: pass
    is_recording = False

    files_to_send = []
    filt = get_ffmpeg_filter()
    try:
        if current_sink and current_sink.audio_data:
            # 1. ملف لكل واحد لحاله - زي Craig
            single_mp3s = []
            for uid, audio in current_sink.audio_data.items():
                member = interaction.guild.get_member(uid)
                name = member.display_name if member else f"User-{uid}"
                # نظف الاسم من رموز تخرب اسم الملف
                safe_name = "".join(c for c in name if c.isalnum() or c in ("_", "-", " "))
                raw_path = f"raw_{uid}.wav"
                mp3_path = f"{safe_name}.mp3"
                with wave.open(raw_path, "wb") as wf:
                    wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(48000)
                    wf.writeframes(audio.file.getvalue())
                subprocess.run(["ffmpeg","-y","-i",raw_path,"-af",filt,"-ar","48000","-ac","2",mp3_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
                if os.path.exists(mp3_path):
                    single_mp3s.append(mp3_path)
                    files_to_send.append(discord.File(mp3_path))
            # 2. ملف مجمع - الكل مع بعض
            if len(single_mp3s) > 1:
                inputs = []
                for f in single_mp3s:
                    inputs.extend(["-i", f])
                # دمج الكل مع بعض بصوت متساوي
                subprocess.run(["ffmpeg","-y"] + inputs + ["-filter_complex", f"amix=inputs={len(single_mp3s)}:duration=longest", "-ar", "48000", "-ac", "2", "M1Q-ALL.mp3"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
                if os.path.exists("M1Q-ALL.mp3"):
                    files_to_send.insert(0, discord.File("M1Q-ALL.mp3"))
            elif len(single_mp3s) == 1:
                # اذا واحد بس، المجمع هو نفسه ملفه
                pass
    except Exception as e:
        print(f"Stop error: {e}")

    if files_to_send:
        msg = f"🎧 **تسجيلاتك جاهزة - زي Craig**\n\n**📁 حمل اللي تبيه:**\n"
        for f in files_to_send:
            msg += f"• `{f.filename}`\n"
        msg += f"\nفلتر: {FILTER_NAMES[user_filter]}"
        await interaction.followup.send(msg, files=files_to_send)
    else:
        await interaction.followup.send("التسجيل فاضي - ما كان فيه صوت", ephemeral=True)
    try: await vc.disconnect(force=True)
    except: pass
    # تنظيف
    for f in os.listdir("."):
        if f.startswith("raw_") or f.endswith(".mp3") or f in ["echo_chunk.wav","echo_out.wav"]:
            try: os.remove(f)
            except: pass

@bot.tree.command(name="filter", description="اختر فلتر الصوت")
@app_commands.choices(level=[
    app_commands.Choice(name="1 - بدون فلتر | طبيعي 100%", value=0),
    app_commands.Choice(name="2 - خفيف | يشيل ضوضاء خفيفة", value=1),
    app_commands.Choice(name="3 - متوسط | يشيل ضوضاء اعلى", value=2),
    app_commands.Choice(name="4 - قوي | يشيل ضوضاء كامل + فلتر عالي", value=3),
    app_commands.Choice(name="5 - صدى Echo", value=4),
])
async def filter_cmd(interaction: discord.Interaction, level: int):
    global user_filter
    user_filter = level
    await interaction.response.send_message(f"✅ فلتر: **{FILTER_NAMES[level]}**", ephemeral=True)

@bot.tree.command(name="settings", description="صوت عالي او منخفض للكل")
@app_commands.choices(level=[
    app_commands.Choice(name="صوت عالي - للكل", value="high"),
    app_commands.Choice(name="صوت طبيعي", value="normal"),
    app_commands.Choice(name="صوت منخفض - للكل", value="low"),
])
async def settings(interaction: discord.Interaction, level: str):
    global user_volume
    user_volume = level
    await interaction.response.send_message(f"✅ الصوت: **{level}** للكل", ephemeral=True)

@bot.tree.command(name="echo", description="شغل / طفي الصدى اللايف اللي يسمعونه اخوياك")
@app_commands.choices(mode=[
    app_commands.Choice(name="شغل الصدى اللايف 🔥", value="on"),
    app_commands.Choice(name="طفي الصدى اللايف", value="off"),
])
async def echo_cmd(interaction: discord.Interaction, mode: str):
    global live_echo, echo_task
    vc = interaction.guild.voice_client
    if not vc:
        await interaction.response.send_message("سوي /join اول!", ephemeral=True); return
    if mode == "on":
        live_echo = True
        echo_task = asyncio.create_task(echo_loop(vc))
        await interaction.response.send_message("🔥 **الصدى اللايف شغال!**\nالكل لازم يلبس سماعات\nعشان تطفيه: `/echo` -> طفي", ephemeral=True)
    else:
        live_echo = False
        if echo_task: echo_task.cancel()
        if vc.is_playing(): vc.stop()
        await interaction.response.send_message("✅ طفيت الصدى اللايف", ephemeral=True)

bot.run(TOKEN)
