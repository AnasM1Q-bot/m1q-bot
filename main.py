import discord
from discord.ext import commands
from discord import app_commands
import os, asyncio, subprocess, wave

TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = 1373248691443335238
intents = discord.Intents.default()
intents.voice_states = True
intents.members = True
bot = commands.Bot(command_prefix="!", intents=intents)

user_filter = 0
user_volume = "normal"
current_sink = None
is_recording = False
live_echo = False
echo_task = None
last_combined = None
last_singles = []

FILTER_NAMES = {0:"بدون فلتر - طبيعي 100%",1:"خفيف",2:"متوسط",3:"قوي - يشيل ضوضاء كامل",4:"صدى Echo"}

def get_filter():
    vol = "volume=1.8" if user_volume=="high" else "volume=0.5" if user_volume=="low" else "volume=1.0"
    if user_filter==0: return vol
    if user_filter==1: return f"afftdn=nr=8,{vol}"
    if user_filter==2: return f"afftdn=nr=20,{vol}"
    if user_filter==3: return f"highpass=f=200,afftdn=nr=35,lowpass=f=8000,{vol}"
    if user_filter==4: return f"aecho=0.8:0.7:60:0.3|0.8:0.5:120:0.25,{vol}"
    return vol

class DownloadView(discord.ui.View):
    def __init__(self): super().__init__(timeout=300)
    @discord.ui.button(label="📁 ملف واحد للكل", style=discord.ButtonStyle.primary)
    async def all_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if last_combined and os.path.exists(last_combined):
            await interaction.response.send_message("🎧 ملف الكل:", file=discord.File(last_combined), ephemeral=True)
        else: await interaction.response.send_message("ما فيه ملف!", ephemeral=True)
    @discord.ui.button(label="👥 ملف لكل واحد", style=discord.ButtonStyle.success)
    async def singles_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not last_singles:
            await interaction.response.send_message("ما فيه ملفات!", ephemeral=True); return
        files=[discord.File(p) for _,p in last_singles if os.path.exists(p)]
        names="\n".join([f"• {n}" for n,_ in last_singles])
        await interaction.response.send_message(f"🎧 ملف لكل واحد:\n{names}", files=files, ephemeral=True)

async def echo_loop(vc):
    global live_echo
    while live_echo and vc.is_connected():
        try:
            if current_sink and current_sink.audio_data:
                for uid, audio in list(current_sink.audio_data.items()):
                    data=audio.file.getvalue()
                    if len(data)>48000:
                        with open("ec.wav","wb") as wf:
                            wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(48000); wf.writeframes(data[-48000:])
                        subprocess.run(["ffmpeg","-y","-i","ec.wav","-af","aecho=0.8:0.7:60:0.3,volume=0.6","ec_out.wav"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                        if not vc.is_playing() and os.path.exists("ec_out.wav"):
                            vc.play(discord.FFmpegPCMAudio("ec_out.wav"))
            await asyncio.sleep(0.6)
        except: await asyncio.sleep(0.6)

@bot.event
async def on_ready():
    print(f"Bot online {bot.user}")
    guild=discord.Object(id=GUILD_ID)
    # مزامنة سريعة للسيرفر فقط - بدون نسخ عشان ما يتكرر
    await bot.tree.sync(guild=guild)
    print("Synced - جاهز")

@bot.tree.command(name="join", description="يدخل ويسجل علطول")
async def join(interaction: discord.Interaction):
    global current_sink, is_recording
    if not interaction.user.voice:
        await interaction.response.send_message("ادخل روم صوتي اول!", ephemeral=True); return
    # رد سريع علطول - ما ننتظر
    await interaction.response.send_message("داخل الحين...", ephemeral=True)
    channel=interaction.user.voice.channel
    vc=interaction.guild.voice_client
    if vc:
        try: await vc.disconnect(force=True)
        except: pass
    try:
        vc=await asyncio.wait_for(channel.connect(), timeout=8)
    except:
        await interaction.followup.send("❌ ما قدرت ادخل، تأكد ان عندي Connect و Speak", ephemeral=True); return
    is_recording=True
    current_sink=discord.sinks.WaveSink()
    vc.start_recording(current_sink, lambda s,e: None, interaction.channel)
    await interaction.followup.send(f"✅ دخلت **{channel.name}** وبدأت التسجيل!", ephemeral=True)

@bot.tree.command(name="stop", description="يوقف ويطلع ويعطيك قائمة تحميل")
async def stop(interaction: discord.Interaction):
    global is_recording, live_echo, echo_task, last_combined, last_singles
    vc=interaction.guild.voice_client
    if not vc:
        await interaction.response.send_message("البوت مو في روم!", ephemeral=True); return
    await interaction.response.send_message("اوقف واطلع الحين...", ephemeral=True)
    live_echo=False
    if echo_task: echo_task.cancel()
    try:
        if is_recording: vc.stop_recording()
    except: pass
    is_recording=False
    # اطلع علطول قبل ما نجهز الملف - عشان يكون سريع
    sink_data = dict(current_sink.audio_data) if current_sink and current_sink.audio_data else {}
    try: await vc.disconnect(force=True)
    except: pass
    # جهز الملفات في الخلفية - بدون ما تعلق
    filt=get_filter()
    last_combined=None; last_singles=[]
    def make_files():
        global last_combined
        singles=[]
        for uid, audio in sink_data.items():
            member=interaction.guild.get_member(uid)
            name=member.display_name if member else f"User-{uid}"
            safe="".join(c for c in name if c.isalnum() or c in ("_","-"," "))
            raw=f"raw_{uid}.wav"; mp3=f"{safe}.mp3"
            with wave.open(raw,"wb") as wf:
                wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(48000); wf.writeframes(audio.file.getvalue())
            subprocess.run(["ffmpeg","-y","-i",raw,"-af",filt,"-ar","48000","-ac","2",mp3], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if os.path.exists(mp3):
                singles.append(mp3); last_singles.append((safe, mp3))
        if len(singles)>1:
            inp=[]
            for f in singles: inp.extend(["-i", f])
            subprocess.run(["ffmpeg","-y"]+inp+["-filter_complex",f"amix=inputs={len(singles)}:duration=longest","-ar","48000","-ac","2","M1Q-ALL.mp3"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if os.path.exists("M1Q-ALL.mp3"): last_combined="M1Q-ALL.mp3"
        elif len(singles)==1: last_combined=singles[0]
    await asyncio.to_thread(make_files)
    if last_combined or last_singles:
        await interaction.followup.send(f"🎧 **خلصت وطلعت**\nفلتر: {FILTER_NAMES[user_filter]}\n**اختر وش تبي تحمل:**", view=DownloadView(), ephemeral=True)
    else:
        await interaction.followup.send("التسجيل فاضي - ما كان فيه صوت", ephemeral=True)

@bot.tree.command(name="filter", description="اختر فلتر")
@app_commands.choices(level=[app_commands.Choice(name="1 - بدون فلتر طبيعي 100%",value=0),app_commands.Choice(name="2 - خفيف",value=1),app_commands.Choice(name="3 - متوسط",value=2),app_commands.Choice(name="4 - قوي يشيل ضوضاء كامل",value=3),app_commands.Choice(name="5 - صدى Echo",value=4)])
async def filter_cmd(interaction: discord.Interaction, level: int):
    global user_filter; user_filter=level
    await interaction.response.send_message(f"✅ فلتر: {FILTER_NAMES[level]}", ephemeral=True)

@bot.tree.command(name="settings", description="صوت عالي او منخفض للكل")
@app_commands.choices(level=[app_commands.Choice(name="صوت عالي",value="high"),app_commands.Choice(name="صوت طبيعي",value="normal"),app_commands.Choice(name="صوت منخفض",value="low")])
async def settings(interaction: discord.Interaction, level: str):
    global user_volume; user_volume=level
    await interaction.response.send_message(f"✅ الصوت: {level} للكل", ephemeral=True)

@bot.tree.command(name="echo", description="صدى لايف")
@app_commands.choices(mode=[app_commands.Choice(name="شغل الصدى اللايف 🔥",value="on"),app_commands.Choice(name="طفي الصدى",value="off")])
async def echo_cmd(interaction: discord.Interaction, mode: str):
    global live_echo, echo_task
    vc=interaction.guild.voice_client
    if not vc:
        await interaction.response.send_message("سوي /join اول!", ephemeral=True); return
    if mode=="on":
        live_echo=True; echo_task=asyncio.create_task(echo_loop(vc))
        await interaction.response.send_message("🔥 الصدى اللايف شغال! الكل يلبس سماعات", ephemeral=True)
    else:
        live_echo=False
        if echo_task: echo_task.cancel()
        if vc.is_playing(): vc.stop()
        await interaction.response.send_message("✅ طفيت الصدى", ephemeral=True)

bot.run(TOKEN)
