import asyncio
import base64
import json
import math
import os
import random
import struct
import subprocess
import wave
import requests
import edge_tts
from PIL import Image, ImageDraw, ImageFont
from google import genai
from pydantic import BaseModel
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload


class InfoItem(BaseModel):
    badge: str
    title: str
    desc: str


class RankRow(BaseModel):
    rank: str
    name: str
    metric: str
    note: str


class SceneV8(BaseModel):
    scene_type: str  # "intro_white" | "ai_photo" | "info_card" | "ranking_table"
    focus_row: int   # ranking_table일 때 몇 번째 줄(0~4)을 줌인할지
    narration: str
    image_prompt: str


class ShortsPlanV8(BaseModel):
    title: str
    description: str
    hook_line_1: str
    hook_line_2: str
    intro_highlight_word: str
    info_header: str
    info_items: list[InfoItem]
    table_header: str
    table_rows: list[RankRow]
    visual_style: str
    scenes: list[SceneV8]


TOPICS = [
    "인간의 뇌가 무의식중에 현실을 바꾸는 과학적 메커니즘과 뇌과학 순위",
    "우주와 양자역학에서 가장 소름 돋고 이해 안 되는 현상 TOP 5",
    "잠재의식과 끌어당김의 법칙을 실제로 작동시키는 뇌과학 4단계 원리",
    "사람들이 가장 많이 속는 뇌의 착각과 거짓말 심리 패턴 순위",
    "집사들이 가장 당황하는 고양이의 기이한 행동과 진짜 의미 순위",
]


def generate_script():
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"].strip())
    topic = random.choice(TOPICS)

    prompt = f"""
    너는 'AI 지능 순위 근황' 같은 유튜버 리뷰·정보 쇼츠를 만드는 한국 1티어 크리에이터야.
    오늘의 주제: "{topic}"

    [말투 & 구성 규칙]
    - 딱딱한 번역투나 반말 절대 금지! 실제 유튜버가 화면 보면서 설명하듯 자연스러운 구어체 존댓말(~인데요, ~라고 나오고요, ~보시면 됩니다)로 통일해줘.
    - AI 이미지 검열 걸리는 잔인/선정적 단어 금지.

    [필수 데이터 구조]
    1. hook_line_1, hook_line_2: 상단 2줄 거대 제목. 각각 공백 포함 5~9자 이내. (예: hook_line_1="뇌과학자가 뽑은", hook_line_2="의식의 비밀 순위")
    2. intro_highlight_word: hook_line_1+2 중 인트로 흰 화면에서 파란 형광펜 칠할 첫 단어 1개.
    3. info_header: 요약 카드 제목 (예: "의식 작동 원리, 이렇게 평가합니다")
    4. info_items: 딱 4개의 짧은 요약 항목 (badge="1"~"4", title=8자 이내, desc=22자 이내).
    5. table_header: 순위표 상단 제목 (예: "Brain & Reality Arena 🏆 종합 순위")
    6. table_rows: 딱 5개의 순위 줄 (rank="1"~"5", name=영어/한글 16자 이내 핵심 항목명, metric="+24.5%" 또는 "99점" 형태, note=짧은 설명 15자 이내).
    7. visual_style: ai_photo 장면용 영어 화풍 1문장 (예: "modern realistic photography, clean dramatic lighting, 35mm lens, sharp focus").
    8. scenes: 반드시 아래 7개 순서로 구성해줘!
       - scene 0: scene_type="intro_white", focus_row=0 (제목 던지며 2초 훅)
       - scene 1: scene_type="ai_photo", focus_row=0 (쉽게 말하면 ~라는 내용으로 비유 설명, 4~5초)
       - scene 2: scene_type="info_card", focus_row=0 ("순서는 화면처럼 진행되는데요~" 하며 4가지 요약 카드 설명, 5~6초)
       - scene 3: scene_type="ranking_table", focus_row=0 ("지금 화면에 보이는 건 종합 순위, 1위는 ~" 1위 강조, 4~5초)
       - scene 4: scene_type="ranking_table", focus_row=1 ("2위는 최근 주목받는 ~이고요" 2위 강조, 4초)
       - scene 5: scene_type="ranking_table", focus_row=4 ("그리고 맨 아래 5위가 진짜 소름인데요~" 반전 5위 강조, 5초)
       - scene 6: scene_type="ai_photo", focus_row=0 (핵심 한 줄 정리 + 마무리 여운, 4초)
       ※ narration은 각 장면 길이에 맞춰 공백 포함 18~38자 자연스러운 구어체 1문장으로 작성!
    9. title: 유튜브 제목 (#Shorts 포함 45자 이내).
    10. description: 설명 + 해시태그 (#쇼츠 #정보 #뇌과학 #우주 #순위 #Shorts).
    """

    res = client.interactions.create(
        model="gemini-3.8-flash",
        input=prompt,
        response_format={
            "type": "text",
            "mime_type": "application/json",
            "schema": ShortsPlanV8.model_json_schema(),
        },
    )
    return json.loads(res.output_text)


def load_system_fonts():
    if not os.path.exists("BlackHanSans-Regular.ttf"):
        r = requests.get(
            "https://github.com/google/fonts/raw/main/ofl/blackhansans/BlackHanSans-Regular.ttf",
            timeout=25,
        )
        r.raise_for_status()
        with open("BlackHanSans-Regular.ttf", "wb") as f:
            f.write(r.content)

    bhs_family = subprocess.check_output(
        ["fc-query", "--format=%{family[0]}", "BlackHanSans-Regular.ttf"], text=True
    ).strip()

    noto_info = subprocess.check_output(
        ["fc-match", "Noto Sans CJK KR:bold", "-f", "%{file}|%{index}"], text=True
    ).strip()
    noto_path, noto_idx = noto_info.split("|")
    return {
        "bhs_file": "BlackHanSans-Regular.ttf",
        "bhs_family": bhs_family,
        "noto_file": noto_path,
        "noto_index": int(noto_idx),
    }


def wrap_text(text, font, max_w):
    words = text.split()
    lines, cur = [], ""
    for w in words:
        test = f"{cur} {w}".strip()
        if font.getlength(test) <= max_w:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines or [text]


def render_intro_white_card(hook1, hook2, hl_word, fonts, out_path):
    W, H = 2160, 1960
    img = Image.new("RGB", (W, H), (246, 247, 250))
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(fonts["noto_file"], 118, index=fonts["noto_index"])

    full_title = f"{hook1} {hook2}".strip()
    tw = font.getlength(full_title)
    if tw > W - 240:
        font = ImageFont.truetype(fonts["noto_file"], 94, index=fonts["noto_index"])
        tw = font.getlength(full_title)

    x0 = (W - tw) / 2
    y0 = (H - 130) / 2

    if hl_word and hl_word in full_title:
        before = full_title.split(hl_word)[0]
        bx = x0 + font.getlength(before)
        bw = font.getlength(hl_word)
        draw.rectangle([bx - 12, y0 - 10, bx + bw + 12, y0 + 135], fill=(162, 206, 250))

    draw.text((x0, y0), full_title, font=font, fill=(18, 20, 26))
    img.save(out_path)
    return 0.5


def render_info_card(header_text, items, fonts, out_path):
    W, H = 2160, 1960
    img = Image.new("RGB", (W, H), (248, 249, 252))
    draw = ImageDraw.Draw(img)

    f_head = ImageFont.truetype(fonts["noto_file"], 86, index=fonts["noto_index"])
    f_sub = ImageFont.truetype(fonts["noto_file"], 46, index=fonts["noto_index"])
    f_badge = ImageFont.truetype(fonts["noto_file"], 54, index=fonts["noto_index"])
    f_title = ImageFont.truetype(fonts["noto_file"], 56, index=fonts["noto_index"])
    f_desc = ImageFont.truetype(fonts["noto_file"], 42, index=fonts["noto_index"])

    hw = f_head.getlength(header_text)
    if hw > W - 160:
        f_head = ImageFont.truetype(fonts["noto_file"], 68, index=fonts["noto_index"])
        hw = f_head.getlength(header_text)
    draw.text(((W - hw) / 2, 110), header_text, font=f_head, fill=(15, 23, 42))

    sub = "핵심 작동 과정 4단계 요약"
    sw = f_sub.getlength(sub)
    draw.text(((W - sw) / 2, 230), sub, font=f_sub, fill=(100, 116, 139))

    colors = [(59, 130, 246), (245, 158, 11), (16, 185, 129), (139, 92, 246)]
    card_w, card_h = 920, 680
    positions = [(120, 360), (1120, 360), (120, 1110), (1120, 1110)]

    for i, item in enumerate(items[:4]):
        cx, cy = positions[i]
        col = colors[i % len(colors)]
        draw.rounded_rectangle([cx, cy, cx + card_w, cy + card_h], radius=44, fill=(255, 255, 255), outline=(226, 232, 240), width=5)
        draw.ellipse([cx + 55, cy + 55, cx + 155, cy + 155], fill=col)
        bw = f_badge.getlength(item["badge"])
        draw.text((cx + 105 - bw / 2, cy + 72), item["badge"], font=f_badge, fill=(255, 255, 255))

        t_lines = wrap_text(item["title"], f_title, card_w - 110)
        ty = cy + 205
        for tl in t_lines[:2]:
            draw.text((cx + 55, ty), tl, font=f_title, fill=(15, 23, 42))
            ty += 74

        d_lines = wrap_text(item["desc"], f_desc, card_w - 110)
        dy = cy + 390
        for dl in d_lines[:3]:
            draw.text((cx + 55, dy), dl, font=f_desc, fill=(71, 85, 105))
            dy += 58

    img.save(out_path)
    return 0.5


def draw_mouse_cursor(draw, cx, cy):
    pts = [
        (cx, cy),
        (cx, cy + 92),
        (cx + 26, cy + 70),
        (cx + 46, cy + 110),
        (cx + 64, cy + 101),
        (cx + 44, cy + 62),
        (cx + 76, cy + 62),
    ]
    draw.polygon(pts, fill=(255, 255, 255), outline=(15, 23, 42), width=6)


def render_ranking_table(header_text, rows, focus_row, fonts, out_path):
    W, H = 2160, 1960
    img = Image.new("RGB", (W, H), (13, 17, 23))
    draw = ImageDraw.Draw(img)

    f_top = ImageFont.truetype(fonts["noto_file"], 68, index=fonts["noto_index"])
    f_col = ImageFont.truetype(fonts["noto_file"], 40, index=fonts["noto_index"])
    f_rank = ImageFont.truetype(fonts["noto_file"], 62, index=fonts["noto_index"])
    f_name = ImageFont.truetype(fonts["noto_file"], 56, index=fonts["noto_index"])
    f_note = ImageFont.truetype(fonts["noto_file"], 40, index=fonts["noto_index"])
    f_metric = ImageFont.truetype(fonts["noto_file"], 54, index=fonts["noto_index"])

    draw.text((100, 95), header_text, font=f_top, fill=(248, 250, 252))
    draw.line([90, 210, W - 90, 210], fill=(48, 54, 61), width=4)

    draw.text((120, 240), "Rank", font=f_col, fill=(139, 148, 158))
    draw.text((340, 240), "항목 / 핵심 요인", font=f_col, fill=(139, 148, 158))
    draw.text((W - 360, 240), "영향력 지수", font=f_col, fill=(139, 148, 158))

    focus_idx = max(0, min(len(rows) - 1, focus_row))
    row_h = 285
    start_y = 330
    focus_y_ratio = 0.5

    for i, r in enumerate(rows[:5]):
        ry = start_y + i * (row_h + 22)
        is_focus = (i == focus_idx)
        bg = (28, 39, 58) if is_focus else (22, 27, 34)
        border = (56, 189, 248) if is_focus else (48, 54, 61)
        bw = 7 if is_focus else 3

        draw.rounded_rectangle([90, ry, W - 90, ry + row_h], radius=28, fill=bg, outline=border, width=bw)

        rank_col = (250, 204, 21) if i == 0 else ((56, 189, 248) if is_focus else (201, 209, 217))
        draw.text((145, ry + 95), r["rank"], font=f_rank, fill=rank_col)

        draw.text((340, ry + 55), r["name"], font=f_name, fill=(255, 255, 255))
        draw.text((340, ry + 145), r["note"], font=f_note, fill=(148, 163, 184))

        mw = f_metric.getlength(r["metric"])
        m_col = (74, 222, 128) if "+" in r["metric"] or "9" in r["metric"] else (250, 204, 21)
        draw.text((W - 140 - mw, ry + 98), r["metric"], font=f_metric, fill=m_col)

        if is_focus:
            focus_y_ratio = (ry + row_h / 2) / H
            draw_mouse_cursor(draw, 860, ry + 110)

    img.save(out_path)
    return focus_y_ratio


def generate_cloudflare_image(prompt, out_path):
    acc_id = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if not acc_id or not token:
        raise RuntimeError("❌ CLOUDFLARE_ACCOUNT_ID 또는 CLOUDFLARE_API_TOKEN이 없습니다!")

    headers = {"Authorization": f"Bearer {token}"}
    try:
        url1 = f"https://api.cloudflare.com/client/v4/accounts/{acc_id}/ai/run/@cf/black-forest-labs/flux-2-klein-4b"
        files = {"prompt": (None, prompt), "width": (None, "1024"), "height": (None, "960")}
        r = requests.post(url1, headers=headers, files=files, timeout=90)
        if r.ok:
            if "image/" in r.headers.get("content-type", ""):
                with open(out_path, "wb") as f:
                    f.write(r.content)
                return 0.5
            b64 = r.json().get("result", {}).get("image")
            if b64:
                with open(out_path, "wb") as f:
                    f.write(base64.b64decode(b64))
                return 0.5
    except Exception as e:
        print(f"FLUX.2 예외: {e}")

    url2 = f"https://api.cloudflare.com/client/v4/accounts/{acc_id}/ai/run/@cf/black-forest-labs/flux-1-schnell"
    r2 = requests.post(url2, headers=headers, json={"prompt": prompt, "steps": 6}, timeout=90)
    r2.raise_for_status()
    if "image/" in r2.headers.get("content-type", ""):
        with open(out_path, "wb") as f:
            f.write(r2.content)
    else:
        b64 = r2.json()["result"]["image"]
        with open(out_path, "wb") as f:
            f.write(base64.b64decode(b64))
    return 0.5


def get_duration(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", path],
        text=True,
    ).strip()
    return float(out)


async def generate_natural_voice(narration, idx, is_last=False):
    raw_mp3 = f"audio_{idx}_raw.mp3"
    clean_wav = f"audio_{idx}.wav"
    speech = narration.replace("*", "").strip()

    try:
        comm = edge_tts.Communicate(speech, voice="ko-KR-HyunsuMultilingualNeural", rate="+16%", pitch="+1Hz")
        await comm.save(raw_mp3)
    except Exception:
        comm = edge_tts.Communicate(speech, voice="ko-KR-InJoonNeural", rate="+16%", pitch="+1Hz")
        await comm.save(raw_mp3)

    af = "silenceremove=start_periods=1:start_silence=0.01:start_threshold=-42dB,areverse,silenceremove=start_periods=1:start_silence=0.06:start_threshold=-42dB,areverse,aresample=44100"
    if is_last:
        af += ",apad=pad_dur=0.5"

    subprocess.run(["ffmpeg", "-y", "-i", raw_mp3, "-af", af, "-ac", "2", clean_wav], check=True)
    return clean_wav, get_duration(clean_wav)


def render_center_scene(media_path, dur, idx, scene_type, focus_y_ratio):
    out_path = f"scene_{idx}.mp4"
    frames = max(24, int(round(dur * 30)))

    if scene_type == "ranking_table":
        zp = (
            f"zoompan=z='1+0.26*min(1,on/{frames})':"
            f"x='iw/2-(iw/zoom/2)':"
            f"y='max(0,min(ih-ih/zoom,{focus_y_ratio:.3f}*ih-(ih/zoom/2)))':"
            f"d={frames}:s=1080x980:fps=30"
        )
    elif scene_type == "intro_white":
        zp = f"zoompan=z='1+0.08*(on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x980:fps=30"
    elif idx % 2 == 0:
        zp = f"zoompan=z='1+0.14*(on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x980:fps=30"
    else:
        zp = f"zoompan=z='1.14-0.14*(on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x980:fps=30"

    vf = (
        "scale=2160:1960:force_original_aspect_ratio=increase:flags=lanczos,"
        "crop=2160:1960,"
        f"{zp},setsar=1,pad=1080:1920:0:430:black"
    )
    subprocess.run([
        "ffmpeg", "-y", "-i", media_path,
        "-vf", vf,
        "-t", f"{dur:.3f}",
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
        out_path,
    ], check=True)
    return out_path


def write_wav(path, samples, sr=44100):
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for s in samples:
            val = max(-32767, min(32767, int(s * 32767)))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))


def download_audio_to_wav(url, out_wav, max_sec=None, trim_silence=True):
    headers = {"User-Agent": "Mozilla/5.0", "Referer": "https://mixkit.co/"}
    r = requests.get(url, headers=headers, timeout=25)
    r.raise_for_status()
    if len(r.content) < 2000:
        raise RuntimeError("빈 파일")
    raw_mp3 = f"raw_{out_wav}.mp3"
    with open(raw_mp3, "wb") as f:
        f.write(r.content)
    cmd = ["ffmpeg", "-y", "-i", raw_mp3]
    if trim_silence:
        cmd.extend(["-af", "silenceremove=start_periods=1:start_threshold=-38dB"])
    if max_sec:
        cmd.extend(["-t", str(max_sec)])
    cmd.extend(["-ar", "44100", "-ac", "2", out_wav])
    subprocess.run(cmd, check=True)


def prepare_studio_audio():
    sr = 44100
    sfx_sources = {
        "sfx_pop.wav": ("https://assets.mixkit.co/active_storage/sfx/2356/2356-preview.mp3", 0.5, True),
        "sfx_whoosh.wav": ("https://assets.mixkit.co/active_storage/sfx/1490/1490-preview.mp3", 0.65, True),
        "sfx_ding.wav": ("https://assets.mixkit.co/active_storage/sfx/586/586-preview.mp3", 1.0, True),
    }
    for fname, (url, max_s, trim_s) in sfx_sources.items():
        try:
            download_audio_to_wav(url, fname, max_sec=max_s, trim_silence=trim_s)
        except Exception:
            arr = [math.sin(2 * math.pi * 880 * (i / sr)) * math.exp(-(i / sr) * 10) * 0.6 for i in range(int(sr * 0.25))]
            write_wav(fname, arr, sr)

    # 마우스 클릭 효과음 (순위표 이동 시 찰칵!)
    click_arr = []
    for i in range(int(sr * 0.08)):
        t = i / sr
        click_arr.append((math.sin(2 * math.pi * 2400 * t) * 0.5 + random.uniform(-1, 1) * 0.4) * math.exp(-t * 85))
    write_wav("sfx_click.wav", click_arr, sr)

    if os.path.exists("bgm.mp3"):
        subprocess.run(["ffmpeg", "-y", "-i", "bgm.mp3", "-ar", "44100", "-ac", "2", "bgm_ready.wav"], check=True)
        return "bgm_ready.wav"

    bgm_urls = [
        "https://assets.mixkit.co/music/130/130.mp3",
        "https://assets.mixkit.co/music/32/32.mp3",
        "https://assets.mixkit.co/music/10/10.mp3",
        "https://assets.mixkit.co/music/132/132.mp3",
        "https://files.freemusicarchive.org/storage-freemusicarchive-org/tracks/0BJeQ5LxFZFAwUdexbeR3sVentOpAZSevoDgzTPc.mp3",
    ]
    for b_url in bgm_urls:
        try:
            download_audio_to_wav(b_url, "bgm_ready.wav", trim_silence=False)
            return "bgm_ready.wav"
        except Exception:
            pass

    arr = [
        math.sin(2 * math.pi * 1200 * (i / sr % 0.5)) * math.exp(-(i / sr % 0.5) * 45) * 0.25
        + math.sin(2 * math.pi * 110 * (i / sr)) * math.exp(-(i / sr % 0.5) * 6) * 0.35
        for i in range(int(sr * 4.0))
    ]
    write_wav("bgm_ready.wav", arr, sr)
    return "bgm_ready.wav"


def cs_to_ass(cs):
    h = cs // 360000
    m = (cs % 360000) // 6000
    s = (cs % 6000) // 100
    c = cs % 100
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def split_clean_lines(text, max_chars=16):
    words = text.split()
    chunks, cur = [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > max_chars:
            chunks.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        chunks.append(cur)
    return chunks


def create_ass_subtitles(hook1, hook2, scene_data, total_dur, fonts, ass_path="subs.ass"):
    clean1 = hook1.replace("{", "").replace("}", "").strip()
    clean2 = hook2.replace("{", "").replace("}", "").strip()
    total_cs = int(round(total_dur * 100))

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: TopTitle,{fonts['bhs_family']},114,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,8,40,40,130,1
Style: MainSub,Noto Sans CJK KR,58,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,4,2,2,45,45,390,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    top_text = f"{{\\c&HFFFFFF&}}{clean1}\\N{{\\c&H00E6FF&}}{clean2}"
    lines.append(f"Dialogue: 1,0:00:00.00,{cs_to_ass(total_cs)},TopTitle,,0,0,0,,{top_text}\n")

    cur_sec = 0.0
    prev_end_cs = 0
    total_scenes = len(scene_data)

    for s_idx, (text, dur) in enumerate(scene_data):
        speak_dur = max(0.5, dur - 0.5) if s_idx == total_scenes - 1 else dur
        chunks = split_clean_lines(text, max_chars=16)
        weights = [max(1, len(c.replace(" ", ""))) for c in chunks]
        total_w = sum(weights)

        scene_start_cs = int(round(cur_sec * 100))
        scene_end_cs = int(round((cur_sec + speak_dur) * 100))
        t_ptr = cur_sec

        for idx_c, (c, w) in enumerate(zip(chunks, weights)):
            c_dur = speak_dur * (w / total_w)
            raw_start_cs = int(round(t_ptr * 100))
            raw_end_cs = int(round((t_ptr + c_dur) * 100))

            s_cs = max(prev_end_cs + 3, raw_start_cs if idx_c > 0 else scene_start_cs)
            e_cs = min(scene_end_cs - 2, max(s_cs + 15, raw_end_cs - 3))
            if s_cs >= e_cs:
                e_cs = s_cs + 15

            clean_c = c.replace("{", "").replace("}", "")
            lines.append(
                f"Dialogue: 0,{cs_to_ass(s_cs)},{cs_to_ass(e_cs)},MainSub,,0,0,0,,{clean_c}\n"
            )
            prev_end_cs = e_cs
            t_ptr += c_dur
        cur_sec += dur

    with open(ass_path, "w", encoding="utf-8") as f:
        f.writelines(lines)


def build_final_video(scene_videos, audio_files, scene_starts, scene_types, total_dur, bgm_path, ass_path="subs.ass", output_path="final_shorts.mp4"):
    with open("v_concat.txt", "w", encoding="utf-8") as f:
        for sv in scene_videos:
            f.write(f"file '{sv}'\n")
    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "v_concat.txt",
        "-c", "copy", "video_merged.mp4"
    ], check=True)

    a_inputs = []
    for af in audio_files:
        a_inputs.extend(["-i", af])
    n = len(audio_files)
    concat_filter = "".join([f"[{i}:a]" for i in range(n)]) + f"concat=n={n}:v=0:a=1[aout]"
    subprocess.run([
        "ffmpeg", "-y", *a_inputs, "-filter_complex", concat_filter,
        "-map", "[aout]", "-ar", "44100", "-ac", "2", "voice_full.wav"
    ], check=True)

    total_dur = max(1.0, total_dur)
    cmd = [
        "ffmpeg", "-y",
        "-i", "video_merged.mp4",
        "-i", "voice_full.wav",
        "-stream_loop", "-1", "-i", bgm_path,
        "-i", "sfx_pop.wav",
    ]
    filter_parts = [
        f"[0:v]subtitles=filename={ass_path}:fontsdir=.[vout]",
        "[1:a]aresample=44100,aformat=channel_layouts=stereo,volume=1.60[voice]",
        "[2:a]aresample=44100,aformat=channel_layouts=stereo,highpass=f=45,volume=0.17[bgm]",
        "[3:a]aresample=44100,aformat=channel_layouts=stereo,volume=0.75[open_sfx]",
    ]
    mix_labels = ["[voice]", "[bgm]", "[open_sfx]"]
    input_idx = 4

    for s_idx, (start_sec, stype) in enumerate(zip(scene_starts[1:], scene_types[1:]), start=1):
        ms = int(round(start_sec * 1000))
        if stype == "ranking_table":
            cmd.extend(["-i", "sfx_click.wav"])
            filter_parts.append(
                f"[{input_idx}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={ms}|{ms},volume=0.85[sfx{s_idx}]"
            )
        elif stype == "info_card":
            cmd.extend(["-i", "sfx_ding.wav"])
            filter_parts.append(
                f"[{input_idx}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={ms}|{ms},volume=0.60[sfx{s_idx}]"
            )
        else:
            cmd.extend(["-i", "sfx_whoosh.wav"])
            filter_parts.append(
                f"[{input_idx}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={ms}|{ms},volume=0.68[sfx{s_idx}]"
            )
        mix_labels.append(f"[sfx{s_idx}]")
        input_idx += 1

    fade_start = max(0.5, total_dur - 0.5)
    filter_parts.append(
        "".join(mix_labels) + f"amix=inputs={len(mix_labels)}:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.95,afade=t=out:st={fade_start:.2f}:d=0.5[aout]"
    )

    cmd.extend([
        "-filter_complex", ";".join(filter_parts),
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-c:a", "aac", "-b:a", "192k", "-pix_fmt", "yuv420p",
        output_path,
    ])
    subprocess.run(cmd, check=True)


def upload_to_youtube(video_path, title, description):
    creds = Credentials(
        token=None,
        refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"].strip(),
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YOUTUBE_CLIENT_ID"].strip(),
        client_secret=os.environ["YOUTUBE_CLIENT_SECRET"].strip(),
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    youtube = build("youtube", "v3", credentials=creds)

    body = {
        "snippet": {
            "title": title[:95],
            "description": description,
            "tags": ["Shorts", "쇼츠", "정보", "순위", "뇌과학"],
            "categoryId": "22",
        },
        "status": {
            "privacyStatus": "private",
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(video_path, chunksize=-1, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = request.execute()
    print("유튜브 업로드 완료! Video ID:", response["id"])


if __name__ == "__main__":
    print("0. 폰트 및 스튜디오 오디오 세팅 중...")
    fonts = load_system_fonts()
    bgm_path = prepare_studio_audio()

    print("1. 제미나이 v8 리뷰/순위/인포그래픽 대본 생성 중...")
    plan = generate_script()
    print("제목:", plan["title"])

    scene_videos = []
    audio_files = []
    scene_data = []
    scene_starts = []
    scene_types = []
    cur_sec = 0.0
    total_scenes = len(plan["scenes"])

    for idx, sc in enumerate(plan["scenes"]):
        stype = sc["scene_type"]
        img_path = f"media_{idx}.png"
        print(f"2-{idx+1}. 장면 생성 ({stype}): {sc['narration']}")

        if stype == "intro_white":
            fy = render_intro_white_card(plan["hook_line_1"], plan["hook_line_2"], plan["intro_highlight_word"], fonts, img_path)
        elif stype == "info_card":
            fy = render_info_card(plan["info_header"], plan["info_items"], fonts, img_path)
        elif stype == "ranking_table":
            fy = render_ranking_table(plan["table_header"], plan["table_rows"], sc["focus_row"], fonts, img_path)
        else:
            full_prompt = f"{plan['visual_style']}, {sc['image_prompt']}, no text, no words, no watermark"
            fy = generate_cloudflare_image(full_prompt, img_path)

        a_path, dur = asyncio.run(generate_natural_voice(sc["narration"], idx, is_last=(idx == total_scenes - 1)))
        v_path = render_center_scene(img_path, dur, idx, stype, fy)

        scene_starts.append(cur_sec)
        scene_types.append(stype)
        cur_sec += dur
        scene_videos.append(v_path)
        audio_files.append(a_path)
        scene_data.append((sc["narration"], dur))

    print(f"3. 1줄 깔끔 자막 + 상단 거대 제목 생성 중 (총 {cur_sec:.1f}초)...")
    create_ass_subtitles(plan["hook_line_1"], plan["hook_line_2"], scene_data, cur_sec, fonts)

    print("4. v8 최종 렌더링 중...")
    build_final_video(scene_videos, audio_files, scene_starts, scene_types, cur_sec, bgm_path)

    print("5. 유튜브 업로드 중...")
    upload_to_youtube("final_shorts.mp4", plan["title"], plan["description"])
