import discord
from discord.ext import tasks
from discord import app_commands
import requests
from bs4 import BeautifulSoup
import os
from dotenv import load_dotenv
from datetime import datetime

load_dotenv()

TOKEN      = os.getenv("DISCORD_TOKEN")
CHANNEL_ID = int(os.getenv("CHANNEL_ID"))

# ═══════════════════════════════════════════════════════════
# ✅ 설정 영역
# ═══════════════════════════════════════════════════════════
ADMIN_ROLE_NAMES = ["관리자", "Admin", "운영진", "Potato"]
# ═══════════════════════════════════════════════════════════

intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)
tree   = app_commands.CommandTree(client)

last_message = None
cached_rate  = None


# ── 네이버 환율 스크래핑 ──────────────────────────────────
def get_rate() -> float | None:
    try:
        headers = {"User-Agent": "Mozilla/5.0"}
        url = "https://finance.naver.com/marketindex/exchangeDetail.naver?marketindexCd=FX_USDKRW"
        r = requests.get(url, headers=headers, timeout=10)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        tag = soup.select_one("span.rate")
        if tag:
            return float(tag.text.strip().replace(",", ""))
    except Exception as e:
        print(f"[네이버 실패] {e}")
    # 백업 API
    try:
        r = requests.get("https://open.er-api.com/v6/latest/USD", timeout=10)
        return float(r.json()["rates"]["KRW"])
    except:
        return None


# ── Embed 빌드 ────────────────────────────────────────────
# ── Embed 빌드 ────────────────────────────────────────────
def build_main_embed(rate: float) -> discord.Embed:
    now = datetime.now().strftime("%p %I:%M").replace("AM", "오전").replace("PM", "오후").lstrip("0")
    e = discord.Embed(
        title="환율계산",
        color=0x23272A
    )
    e.add_field(
        name="환율 안내",
        value=f"```\n\n   1 USD  =  {rate:,.2f}  KRW   \n\n```",
        inline=False
    )
    e.add_field(name="마지막 업데이트", value=now, inline=True)
    e.set_footer(text="네이버 환율 기준  •  5분마다 자동 갱신")
    return e



def build_fee_embed(method: str, amount: float, fee_pct: float, rate: float) -> discord.Embed:
    if method == "usd_to_krw":
        base    = amount * rate
        fee_amt = base * fee_pct / 100
        result  = base - fee_amt
        method_str = "USD → KRW"
        input_str  = f"$ {amount:,.2f}"
        fee_str    = f"-₩ {fee_amt:,.0f}"
        result_str = f"₩ {result:,.0f}"
    else:
        base    = amount / rate
        fee_amt = base * fee_pct / 100
        result  = base - fee_amt
        method_str = "KRW → USD"
        input_str  = f"₩ {amount:,.0f}"
        fee_str    = f"-$ {fee_amt:,.4f}"
        result_str = f"$ {result:,.4f}"

    block = (
        f"\n"
        f"  계산 방식    {method_str}\n"
        f"  기준 환율    {rate:,.2f} 원\n"
        f"  입력 금액    {input_str}\n"
        f"  ─────────────────────────────\n"
        f"  수수료 {fee_pct}%   {fee_str}\n"
        f"  ─────────────────────────────\n"
        f"  최종 금액    {result_str}\n"
    )

    e = discord.Embed(title="수수료 계산 결과", color=0x23272A)
    e.description = f"```\n{block}```"
    e.set_footer(text="네이버 환율 기준")
    return e

# ══════════════════════════════════════════════════════════
# Modal — 금액 입력
# ══════════════════════════════════════════════════════════
class AmountModal(discord.ui.Modal, title="금액 입력"):
    amount_input = discord.ui.TextInput(
        label="금액",
        placeholder="",
        min_length=1,
        max_length=15,
    )

    def __init__(self, method: str, fee_pct: float):
        super().__init__()
        self.method  = method
        self.fee_pct = fee_pct

    async def on_submit(self, interaction: discord.Interaction):
        try:
            amount = float(self.amount_input.value.replace(",", ""))
        except ValueError:
            await interaction.response.send_message("❌ 숫자만 입력해주세요.", ephemeral=True)
            return

        rate = cached_rate
        if rate is None:
            await interaction.response.send_message("❌ 환율 정보 없음.", ephemeral=True)
            return

        embed = build_fee_embed(self.method, amount, self.fee_pct, rate)
        await interaction.response.edit_message(embed=embed, view=None)


# ══════════════════════════════════════════════════════════
# Select — 수수료율
# ══════════════════════════════════════════════════════════
class FeeSelect(discord.ui.Select):
    def __init__(self, method: str):
        self.method = method
        options = [
            discord.SelectOption(label="수수료 없음 (0%)", value="0"),
            discord.SelectOption(label="0.5%",             value="0.5"),
            discord.SelectOption(label="1.0%",             value="1.0"),
            discord.SelectOption(label="1.5%",             value="1.5"),
            discord.SelectOption(label="2.0%",             value="2.0"),
            discord.SelectOption(label="2.5%",             value="2.5"),
            discord.SelectOption(label="3.0%",             value="3.0"),
            discord.SelectOption(label="3.5%",             value="3.5"),
            discord.SelectOption(label="4.0%",             value="4.0"),
            discord.SelectOption(label="4.5%",             value="4.5"),
            discord.SelectOption(label="5.0%",             value="5.0"),
            discord.SelectOption(label="5.5%",             value="5.5"),
            discord.SelectOption(label="6.0%",             value="6.0"),
            discord.SelectOption(label="6.5%",             value="6.5"),
            discord.SelectOption(label="7.0%",             value="7.0"),
            discord.SelectOption(label="7.5%",             value="7.5"),
            discord.SelectOption(label="8.0%",             value="8.0"),
        ]
        super().__init__(placeholder="② 수수료율 선택", options=options)

    async def callback(self, interaction: discord.Interaction):
        fee_pct = float(self.values[0])
        await interaction.response.send_modal(AmountModal(self.method, fee_pct))


class FeeView(discord.ui.View):
    def __init__(self, method: str):
        super().__init__(timeout=60)
        self.add_item(FeeSelect(method))


# ══════════════════════════════════════════════════════════
# Select — 계산 방식
# ══════════════════════════════════════════════════════════
class MethodSelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label="USD → KRW  (달러 → 원화)", value="usd_to_krw"),
            discord.SelectOption(label="KRW → USD  (원화 → 달러)", value="krw_to_usd"),
        ]
        super().__init__(placeholder="① 계산 방식 선택", options=options)

    async def callback(self, interaction: discord.Interaction):
        method = self.values[0]
        view   = FeeView(method)
        await interaction.response.edit_message(
            content="**② 수수료율**을 선택해주세요 👇",
            view=view
        )


class MethodView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=60)
        self.add_item(MethodSelect())


# ══════════════════════════════════════════════════════════
# 메인 메시지 버튼
# ══════════════════════════════════════════════════════════
class MainView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="수수료 계산", style=discord.ButtonStyle.success, custom_id="fee_calc_btn")
    async def fee_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        view = MethodView()
        await interaction.response.send_message(
            "**① 계산 방식**을 선택해주세요 👇",
            view=view,
            ephemeral=True
        )


# ══════════════════════════════════════════════════════════
# 봇 이벤트
# ══════════════════════════════════════════════════════════
@client.event
async def on_ready():
    global cached_rate, last_message
    await tree.sync()
    print(f"✅ 로그인: {client.user}")
    print(f"📌 채널: {CHANNEL_ID}")

    # 봇 재시작 시 채널의 기존 봇 메시지 전부 삭제
    channel = client.get_channel(CHANNEL_ID)
    if channel:
        try:
            async for msg in channel.history(limit=50):
                if msg.author == client.user:
                    await msg.delete()
            print("🗑️ 기존 환율 메시지 삭제 완료")
        except Exception as e:
            print(f"[삭제오류] {e}")

    last_message = None
    cached_rate = get_rate()

    # 시작하자마자 바로 1회 전송
    if cached_rate and channel:
        last_message = await channel.send(embed=build_main_embed(cached_rate), view=MainView())
        print(f"🚀 첫 환율 메시지 전송: {cached_rate:,.2f} KRW")

    update_rate.start()



@tasks.loop(minutes=5)
async def update_rate():
    global last_message, cached_rate

    channel = client.get_channel(CHANNEL_ID)
    if not channel:
        return

    rate = get_rate()
    if rate is None:
        return
    cached_rate = rate

    embed = build_main_embed(rate)
    view  = MainView()

    # 메시지 있으면 수정, 없으면 새로 전송
    if last_message:
        try:
            await last_message.edit(embed=embed, view=view)
            print(f"[{datetime.now().strftime("%H:%M:%S")}] 환율 수정: {rate:,.2f} KRW")
            return
        except (discord.NotFound, discord.HTTPException):
            last_message = None

    last_message = await channel.send(embed=embed, view=view)
    print(f"[{datetime.now().strftime("%H:%M:%S")}] 환율 전송: {rate:,.2f} KRW")



@update_rate.before_loop
async def before_loop():
    await client.wait_until_ready()


def is_admin(member: discord.Member) -> bool:
    if member.guild_permissions.administrator:
        return True
    return any(r.name in ADMIN_ROLE_NAMES for r in member.roles)


@client.event
async def on_message(message):
    if message.author.bot:
        return
    if message.channel.id != CHANNEL_ID:
        return
    if not is_admin(message.author):
        return

    cmd = message.content.strip()

    if cmd == "!환율":
        rate = get_rate()
        if not rate:
            return
        await message.channel.send(embed=build_main_embed(rate), view=MainView())

    elif cmd == "!도움말":
        e = discord.Embed(color=0x5865F2, title="📖 명령어")
        e.add_field(name="!환율",   value="즉시 환율 조회",  inline=False)
        e.add_field(name="!도움말", value="명령어 목록",      inline=False)
        e.set_footer(text="🔒 관리자 전용  •  네이버 환율 기준  •  5분 자동갱신")
        await message.channel.send(embed=e)



@client.event
async def on_message_delete(message):
    """환율 메시지 삭제되면 자동 복구"""
    global last_message
    if last_message and message.id == last_message.id:
        channel = client.get_channel(CHANNEL_ID)
        if channel:
            rate = cached_rate
            if rate:
                last_message = await channel.send(embed=build_main_embed(rate), view=MainView())
                print(f"[복구] 환율 메시지 삭제 감지 → 재전송")

client.run(TOKEN)