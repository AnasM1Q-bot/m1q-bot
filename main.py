import discord
from discord.ext import commands
from discord import app_commands
import os
import asyncio
import subprocess

TOKEN = os.getenv("DISCORD_TOKEN")

settings = {
    "filter": "بدون",
    "volume": 100,
    "format": "mp3"
}

intents = discord.Intents.default()
intents.message_content = True
intents.voice_states = True
intents.guilds = True

bot = commands.Bot(command_prefix="!", intents=intents)
voice_clients = {}
recordings = {}

def apply_filter(input_file, output_file, filter_type):
    if filter_type == "بدون":
        subprocess.run(["ffmpeg", "-y", "-i", input_file, output_file], capture_output=True)
    elif filter_type == "خفيف":
        subprocess.run(["ffmpeg", "-y", "-i", input_file, "-af", "highpass=f=80, loudnorm, volume=1.2", output_file], capture_output=True)
    elif filter_type == "ثقيل":
        subprocess.run(["ffmpeg", "-y", "-i", input_file, "-af", "highpass=f=100, lowpass=f=8000, afftdn, loudnorm, compressor, volume=1.5", output_file], capture_output=True)

@bot.event
async def on_ready():
    print(f"Bot is online as {bot.user}")
    try:
        synced = await bot.tree.sync()
        print(f"Synced {len(synced)} commands")
    except Exception as e:
        print(e)

@bot.tree.command(name="join", description="يدخل رومك ويبدأ يسجل علطول")
async def join(interaction: discord.Interaction):
    if not interaction.user.voice:
        await interaction.response.send_message("ادخل روم صوتي اول!", ephemeral=True)
        return
    channel = interaction.user.voice.channel
    vc = await channel.connect()
    voice_clients[interaction.guild.id] = vc
    vc.start_recording(discord.sinks.WaveSink(), lambda sink, *args: recordings.update({interaction.guild.id: sink}))
    await interaction.response.send_message(f"دخلت روم {channel.name} وبدأت اسجل علطول 🎙️✅\nالفلتر الحالي: {settings['filter']}")

@bot.tree.command(name="leave", description="يطلع من الروم")
async def leave(interaction: discord.Interaction):
    vc = voice_clients.get(interaction.guild.id)
    if vc:
        await vc.disconnect()
        await interaction.response.send_message("طلعت من الروم 👋")
    else:
        await interaction.response.send_message("انا مو داخل روم!", ephemeral=True)

@bot.tree.command(name="start", description="يبدأ تسجيل الصوت")
async def start(interaction: discord.Interaction):
    vc = voice_clients.get(interaction.guild.id)
    if not vc:
        await interaction.response.send_message("اكتب /join اول!", ephemeral=True)
        return
    vc.start_recording(discord.sinks.WaveSink(), lambda sink, *args: recordings.update({interaction.guild.id: sink}))
    await interaction.response.send_message(f"بدأ التسجيل 🎙️ الفلتر الحالي: {settings['filter']}")

@bot.tree.command(name="stop", description="يوقف التسجيل ويرسل لك الملف")
async def stop(interaction: discord.Interaction):
    vc = voice_clients.get(interaction.guild.id)
    if not vc:
        await interaction.response.send_message("انا مو قاعد اسجل!", ephemeral=True)
        return
    await interaction.response.send_message("قاعد احفظ واعالج الصوت... ثواني ⏳")
    vc.stop_recording()
    await asyncio.sleep(2)
    sink = recordings.get(interaction.guild.id)
    if sink:
        for user_id, audio in sink.audio_data.items():
            with open(f"raw_{user_id}.wav", "wb") as f:
                f.write(audio.file.getbuffer())
        files = [f for f in os.listdir(".") if f.startswith("raw_")]
        if files:
            out = f"record_{interaction.guild.id}.mp3"
            apply_filter(files[0], out, settings["filter"])
            await interaction.followup.send(f"خلص التسجيل ✅ الفلتر: {settings['filter']}", file=discord.File(out))
            for f in files: os.remove(f)
            if os.path.exists(out): os.remove(out)

@bot.tree.command(name="filter", description="تغيير فلتر الصوت")
@app_commands.choices(نوع=[
    app_commands.Choice(name="بدون - صوت خام مثل ما هو", value="بدون"),
    app_commands.Choice(name="خفيف - تنظيف بسيط بدون حذف كلمات", value="خفيف"),
    app_commands.Choice(name="ثقيل - ازالة ضوضاء قوية", value="ثقيل"),
])
async def filter_cmd(interaction: discord.Interaction, نوع: app_commands.Choice[str]):
    settings["filter"] = نوع.value
    await interaction.response.send_message(f"تم ✅ الفلتر الحين: **{نوع.value}**")

@bot.tree.command(name="settings", description="يطلع لك اعداداتك")
async def settings_cmd(interaction: discord.Interaction):
    embed = discord.Embed(title="⚙️ اعدادات التسجيل", color=0x00ff00)
    embed.add_field(name="الفلتر", value=settings["filter"], inline=False)
    embed.add_field(name="الصوت", value=f"{settings['volume']}%", inline=False)
    embed.add_field(name="الصيغة", value=settings["format"], inline=False)
    embed.add_field(name="الاوامر", value="/join - /leave - /start - /stop - /filter - /settings", inline=False)
    await interaction.response.send_message(embed=embed)

bot.run(TOKEN)
