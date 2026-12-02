import discord
from discord.ext import commands
from discord import app_commands
import os, asyncio, subprocess, wave, io

TOKEN = os.getenv("DISCORD_TOKEN")
intents = discord.Intents.default()
intents.voice_states = True
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)

# الاعدادات الافتراضية
user_filter = 0  # 0=طبيعي 1=خفيف 2=متوسط 3=قوي 4=صدى
user_volume = "normal"  # high / low / normal
segments = []  # مقاطع التسجيل للايقاف المؤقت
current_sink = None
is_paused = False
is_recording = False

FILTER_NAMES = {
    0: "بدون فلتر - طبيعي 100%",
    1: "فلتر خفيف - يشيل ضوضاء خفيفة",
    2: "فلتر متوسط - يشيل ضوضاء اعلى",
    3: "فلتر قوي - يشيل ضوضاء كامل + فلتر عالي",
    4: "صدى - Echo"
}

def get_ffmpeg_filter():
    vol = "volume=1.8" if user_volume == "high" else "volume=0.5" if user_volume == "low" else "volume=1.0"
    if user_filter == 0:
        return vol
    if user_filter == 1:
        return f"afftdn=nr=8,{vol}"
    if user_filter == 2:
        return f"afftdn=nr=20,{vol}"
    if user_filter == 3:
        return f"highpass=f=200,afftdn=nr=35,lowpass=f=8000,{vol}"
    if user_filter == 4:
        return f"aecho=0.8:0.7:60:0.3|0.8:0.5:120:0.25,{vol}"
    return vol

def apply_filter(input_path, output_path):
    filt = get_ffmpeg_filter()
    cmd = ["ffmpeg", "-y", "-i", input_path, "-af", filt, "-ar", "48000", "-ac", "2", output_path]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
    return os.path.exists(output_path)

def save_sink_to_wav(sink, path):
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(48000)
        for user_id, audio in sink.audio_data.items():
            wf.writeframes(audio.file.getvalue())

@bot.event
async def on_ready():
    print(f"Bot is online as {bot.user}")
    try:
        synced = await bot.tree.sync()
        print(f"Synced {len(synced)} commands")
    except Exception as e:
        print(f"Sync error: {e}")

@bot.tree.command(name="join", description="يدخل الروم ويسجل علطول")
async def join(interaction: discord.Interaction):
    global current_sink, is_recording, is_paused, segments
    if not interaction.user.voice:
        await interaction.response.send_message("ادخل روم صوتي اول!", ephemeral=True); return
    await interaction.response.defer(ephemeral=True)
    channel = interaction.user.voice.channel
    vc = interaction.guild.voice_client
    if vc and vc.is_connected():
        await vc.move_to(channel)
    else:
        vc = await channel.connect()
    segments = []
    is_paused = False
    is_recording = True
    current_sink = discord.sinks.WaveSink()
    vc.start_recording(current_sink, lambda s, e: None, interaction.channel)
    await interaction.followup.send(f"✅ دخلت **{channel.name}** وبدأت التسجيل علطول!\nفلتر حالي: {FILTER_NAMES[user_filter]} | صوت: {user_volume}", ephemeral=True)

@bot.tree.command(name="stop", description="يوقف التسجيل ويطلع ويعطيك الملف")
async def stop(interaction: discord.Interaction):
    global is_recording, is_paused
    vc = interaction.guild.voice_client
    if not vc or not vc.is_connected():
        await interaction.response.send_message("البوت مو في روم!", ephemeral=True); return
    await interaction.response.defer(ephemeral=True)
    if is_recording and not is_paused:
        vc.stop_recording()
        await asyncio.sleep(1)
        if current_sink:
            save_sink_to_wav(current_sink, "part.wav")
            segments.append("part.wav")
    is_recording = False
    is_paused = False
    # دمج المقاطع
    if len(segments) == 1:
        final_in = segments[0]
    else:
        with open("list.txt", "w") as f:
            for s in segments:
                f.write(f"file '{s}'\n")
        subprocess.run(["ffmpeg","-y","-f","concat","-safe","0","-i","list.txt","-c","copy","merged.wav"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        final_in = "merged.wav"
    out = "M1Q-Recording.mp3"
    if apply_filter(final_in, out):
        await interaction.followup.send(f"🎧 تم! هذا تسجيلك - فلتر: {FILTER_NAMES[user_filter]}", file=discord.File(out))
    else:
        await interaction.followup.send("صار خطأ في معالجة الصوت", ephemeral=True)
    await vc.disconnect()
    for f in segments + ["list.txt","merged.wav"]:
        try: os.remove(f)
        except: pass

@bot.tree.command(name="filter", description="اختر فلتر الصوت - 5 خيارات")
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
    await interaction.response.send_message(f"✅ تم اختيار: **{FILTER_NAMES[level]}**\nبيطبق على التسجيل الجاي وعلى /stop", ephemeral=True)

@bot.tree.command(name="settings", description="تحكم في علو صوت التسجيل")
@app_commands.choices(level=[
    app_commands.Choice(name="صوت عالي - للكل", value="high"),
    app_commands.Choice(name="صوت طبيعي", value="normal"),
    app_commands.Choice(name="صوت منخفض - للكل", value="low"),
])
async def settings(interaction: discord.Interaction, level: str):
    global user_volume
    user_volume = level
    await interaction.response.send_message(f"✅ تم ضبط الصوت على: **{level}** لجميع الاطراف في الروم", ephemeral=True)

@bot.tree.command(name="suspend", description="ايقاف مؤقت - Temporary suspension")
async def suspend(interaction: discord.Interaction):
    global is_paused, current_sink
    vc = interaction.guild.voice_client
    if not vc or not is_recording:
        await interaction.response.send_message("مافيه تسجيل شغال!", ephemeral=True); return
    vc.stop_recording()
    await asyncio.sleep(1)
    if current_sink:
        p = f"seg_{len(segments)}.wav"
        save_sink_to_wav(current_sink, p)
        segments.append(p)
    is_paused = True
    await interaction.response.send_message("⏸️ تم الايقاف المؤقت - اكتب /start عشان تكمل", ephemeral=True)

@bot.tree.command(name="start", description="يكمل التسجيل بعد الايقاف المؤقت")
async def start(interaction: discord.Interaction):
    global current_sink, is_paused, is_recording
    vc = interaction.guild.voice_client
    if not vc:
        await interaction.response.send_message("البوت مو في روم! سوي /join اول", ephemeral=True); return
    if not is_paused:
        await interaction.response.send_message("التسجيل مو موقف مؤقت!", ephemeral=True); return
    current_sink = discord.sinks.WaveSink()
    vc.start_recording(current_sink, lambda s, e: None, interaction.channel)
    is_paused = False
    is_recording = True
    await interaction.response.send_message("▶️ كملنا التسجيل!", ephemeral=True)

bot.run(TOKEN)
