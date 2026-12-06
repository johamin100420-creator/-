import asyncio, base64, json, math, os, random, re, struct, subprocess, wave
import requests, edge_tts
from google import genai
from pydantic import BaseModel
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload


class MemeScene(BaseModel):
    caption: str
    image_prompt: str
    sfx_type: str  # "pop" | "boom" | "whoosh" | "ding"


class AnimalWhatIfPlan(BaseModel):
    title: str
    description: str
    top_meme_hook: str
    consistent_style: str
    scenes: list[MemeScene]


IDEAS = [
    "capybara, shiba inu, or cat acting like a stressed corporate worker, stock trader losing money, or negotiating lower rent with its owner",
    "raccoon, penguin, or grumpy cat acting like a mafia boss or evil genius executing an absurd 3 AM heist for snacks",
    "What If scenario: gravity turns off for 5 seconds, or a billionaire spends $100M just to defeat ONE mosquito",
    "What If scenario: your dog or cat becomes the CEO of your house and starts charging YOU rent and taxes",
    "dramatic escalation of a tiny everyday disaster (stepping on Lego, Monday 9AM email, 1% battery) shown through expressive animals",
    "animals secretly hitting the gym, driving sports cars, or DJing at a wild party the moment the owner leaves",
]


def generate_script():
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"].strip())
    prompt = f"""
    You are a viral global Instagram Reels & YouTube Shorts comedy creator.
    Concept: "{random.choice(IDEAS)}"

    Rules:
    1. Build an absurd, hilarious 6-scene story (~12 to 15 seconds total).
    2. consistent_style: ONE hyper-expressive animal/subject + vivid realistic photography style consistent across all 6 scenes.
    3. top_meme_hook: Short punchy 4 to 7 word English header (NO emojis, e.g., "POV: Your cat becomes your landlord").
    4. STRICT CAMERA ANGLE VARIETY (do NOT repeat standing front poses!):
       - Scene 0: extreme close-up macro shot of face/eyes looking furious or shocked
       - Scene 1: wide low-angle dynamic action shot across the room
       - Scene 2: over-the-shoulder or dramatic side profile angle
       - Scene 3: high-angle bird's-eye view looking down at total chaos
       - Scene 4: dramatic tilted dutch-angle close-up lunging toward camera
       - Scene 5: extreme close-up reaction of defeated or smug face in ruined room
    5. Each scene:
       - caption: Ultra-short, punchy 2 to 5 words (NO emojis, easy global English, e.g., "3:00 AM.", "Hires frog mafia.", "Misses completely.").
       - image_prompt: 15-22 words matching that scene's required camera angle + hilarious chaos + "vertical 9:16, no text, no watermark".
       - sfx_type: Use "boom" on scenes 4 and 5 (biggest chaos/punchline!), and "pop", "whoosh", or "ding" on scenes 0-3.
    6. title: Viral English title with #memes #funny #shorts (under 55 chars).
    7. description: Viral hashtags (#memes #funny #animals #cat #reels #shorts #fyp).
    """
    res = client.interactions.create(
        model="gemini-3.8-flash",
        input=prompt,
        response_format={"type": "text", "mime_type": "application/json", "schema": AnimalWhatIfPlan.model_json_schema()},
    )
    return json.loads(res.output_text)


def download_meme_font():
    for fname, url in [
        ("Anton-Regular.ttf", "https://github.com/google/fonts/raw/main/ofl/anton/Anton-Regular.ttf"),
        ("BlackHanSans-Regular.ttf", "https://github.com/google/fonts/raw/main/ofl/blackhansans/BlackHanSans-Regular.ttf"),
    ]:
        try:
            if not os.path.exists(fname):
                r = requests.get(url, timeout=25)
                r.raise_for_status()
                with open(fname, "wb") as f:
                    f.write(r.content)
            fam = subprocess.check_output(["fc-query", "--format=%{family[0]}", fname], text=True).strip()
            if fam:
                print(f"밈 폰트 장착 완료: {fname} -> {fam}")
                return fam
        except Exception as e:
            print(f"폰트 시도 건너뜀({fname}): {e}")
    return "DejaVu Sans"


def generate_meme_image(prompt, idx):
    acc, tok = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip(), os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    out = f"meme_{idx}.png"
    if acc and tok:
        headers = {"Authorization": f"Bearer {tok}"}
        try:
            r = requests.post(
                f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/@cf/black-forest-labs/flux-2-klein-4b",
                headers=headers,
                files={"prompt": (None, prompt), "width": (None, "576"), "height": (None, "1024")},
                timeout=90,
            )
            if r.ok:
                data = r.content if "image/" in r.headers.get("content-type", "") else base64.b64decode(r.json()["result"]["image"])
                with open(out, "wb") as f:
                    f.write(data)
                return out
        except Exception as e:
            print("FLUX.2 fallback:", e)

        try:
            r2 = requests.post(
                f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/@cf/black-forest-labs/flux-1-schnell",
                headers=headers,
                json={"prompt": prompt, "steps": 6},
                timeout=90,
            )
            if r2.ok:
                data = r2.content if "image/" in r2.headers.get("content-type", "") else base64.b64decode(r2.json()["result"]["image"])
                with open(out, "wb") as f:
                    f.write(data)
                return out
        except Exception as e:
            print("FLUX.1 fallback:", e)

    pk = os.environ.get("PIXABAY_API_KEY", "").strip()
    if pk:
        r3 = requests.get("https://pixabay.com/api/", params={"key": pk, "q": "funny animal", "image_type": "photo", "orientation": "vertical", "per_page": 15}, timeout=30)
        if r3.ok and r3.json().get("hits"):
            url = random.choice(r3.json()["hits"])["largeImageURL"]
            with open(out, "wb") as f:
                f.write(requests.get(url, timeout=30).content)
            return out
    raise RuntimeError("밈 이미지 생성 실패")


def get_duration(path):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", path], text=True).strip())


async def generate_deadpan_voice(caption, idx, is_twist=False, is_last=False):
    raw_mp3, clean_wav = f"v_{idx}_raw.mp3", f"v_{idx}.wav"
    speech = re.sub(r"[^\x20-\x7E]", "", caption).strip()
    try:
        await edge_tts.Communicate(speech, voice="en-US-BrianNeural", rate="+22%", pitch="-5Hz").save(raw_mp3)
    except Exception:
        await edge_tts.Communicate(speech, voice="en-US-GuyNeural", rate="+22%", pitch="-5Hz").save(raw_mp3)

    af = "silenceremove=start_periods=1:start_silence=0.01:start_threshold=-42dB,areverse,silenceremove=start_periods=1:start_silence=0.03:start_threshold=-42dB,areverse,aresample=44100"
    extra_pad = 0.45 if is_last else (0.28 if is_twist else 0.14)
    af += f",apad=pad_dur={extra_pad}"
    subprocess.run(["ffmpeg", "-y", "-i", raw_mp3, "-af", af, "-ac", "2", clean_wav], check=True)
    dur = max(1.35, get_duration(clean_wav))
    return clean_wav, dur


def render_meme_cut(img_path, dur, idx, is_shake=False):
    out = f"scene_{idx}.mp4"
    frames = max(24, int(round(dur * 30)))
    m = idx % 3
    if m == 0:
        zp = f"zoompan=z='1+0.26*(on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1160x2060:fps=30"
    elif m == 1:
        zp = f"zoompan=z='1.26-0.24*(on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1160x2060:fps=30"
    else:
        zp = f"zoompan=z='1.22':x='(iw-iw/zoom)*min(1,on/{frames})':y='ih/2-(ih/zoom/2)':d={frames}:s=1160x2060:fps=30"

    if is_shake:
        crop_f = "crop=1080:1920:40+26*sin(n*1.9)*exp(-n/12):70+26*cos(n*2.3)*exp(-n/12),fade=t=in:st=0:d=0.05:color=white"
    else:
        crop_f = "crop=1080:1920:40:70"

    vf = f"scale=2320:4120:force_original_aspect_ratio=increase:flags=lanczos,crop=2320:4120,{zp},setsar=1,{crop_f},eq=contrast=1.10:saturation=1.24:brightness=0.02,unsharp=5:5:0.65:5:5:0.0"
    subprocess.run(["ffmpeg", "-y", "-i", img_path, "-vf", vf, "-t", f"{dur:.3f}", "-an", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", out], check=True)
    return out


def prepare_meme_audio():
    sr = 44100
    sfx_urls = {
        "sfx_pop.wav": ("https://assets.mixkit.co/active_storage/sfx/2356/2356-preview.mp3", 0.5),
        "sfx_boom.wav": ("https://assets.mixkit.co/active_storage/sfx/2908/2908-preview.mp3", 1.2),
        "sfx_whoosh.wav": ("https://assets.mixkit.co/active_storage/sfx/1490/1490-preview.mp3", 0.6),
        "sfx_ding.wav": ("https://assets.mixkit.co/active_storage/sfx/586/586-preview.mp3", 0.8),
    }
    for fname, (url, ms) in sfx_urls.items():
        try:
            r = requests.get(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://mixkit.co/"}, timeout=20)
            r.raise_for_status()
            with open(f"raw_{fname}.mp3", "wb") as f:
                f.write(r.content)
            subprocess.run(["ffmpeg", "-y", "-i", f"raw_{fname}.mp3", "-af", "silenceremove=start_periods=1:start_threshold=-38dB", "-t", str(ms), "-ar", "44100", "-ac", "2", fname], check=True)
        except Exception:
            with wave.open(fname, "wb") as wf:
                wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr)
                wf.writeframes(b"".join(struct.pack("<h", int(math.sin(2 * math.pi * 800 * (i / sr)) * math.exp(-(i / sr) * 10) * 20000)) for i in range(int(sr * 0.25))))

    bgm_urls = ["https://assets.mixkit.co/music/130/130.mp3", "https://assets.mixkit.co/music/32/32.mp3", "https://assets.mixkit.co/music/10/10.mp3"]
    random.shuffle(bgm_urls)
    for b_url in bgm_urls:
        try:
            r = requests.get(b_url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://mixkit.co/"}, timeout=25)
            if r.ok and len(r.content) > 5000:
                with open("bgm_raw.mp3", "wb") as f:
                    f.write(r.content)
                subprocess.run(["ffmpeg", "-y", "-i", "bgm_raw.mp3", "-ar", "44100", "-ac", "2", "bgm.wav"], check=True)
                return "bgm.wav"
        except Exception:
            pass
    raise RuntimeError("BGM 다운로드 실패")


def clean_ascii(txt):
    return re.sub(r"[^\x20-\x7E]", "", txt).replace("{", "").replace("}", "").strip()


def cs_to_ass(cs):
    return f"{cs // 360000}:{(cs % 360000) // 6000:02d}:{(cs % 6000) // 100:02d}.{cs % 100:02d}"


def create_meme_ass(top_hook, timings, font_name, total_dur, ass_path="subs.ass"):
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: TopMeme,{font_name},72,&H00FFFFFF,&H000000FF,&H00000000,&H90000000,0,0,0,0,100,100,1,0,1,8,3,8,50,50,140,1
Style: CapMeme,{font_name},84,&H0000E6FF,&H000000FF,&H00000000,&H90000000,0,0,0,0,100,100,1,0,1,10,4,2,55,55,400,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header, f"Dialogue: 1,0:00:00.00,{cs_to_ass(int(round(total_dur * 100)))},TopMeme,,0,0,0,,{clean_ascii(top_hook)}\n"]
    cur = 0.0
    for cap, dur in timings:
        s_cs, e_cs = int(round(cur * 100)) + 2, int(round((cur + dur) * 100)) - 3
        lines.append(f"Dialogue: 0,{cs_to_ass(s_cs)},{cs_to_ass(e_cs)},CapMeme,,0,0,0,,{clean_ascii(cap)}\n")
        cur += dur
    with open(ass_path, "w", encoding="utf-8") as f:
        f.writelines(lines)


def build_meme_video(scene_videos, voice_files, sfx_events, bgm_path, total_dur, ass_path="subs.ass", out="final_shorts.mp4"):
    with open("v_concat.txt", "w", encoding="utf-8") as f:
        f.writelines(f"file '{sv}'\n" for sv in scene_videos)
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "v_concat.txt", "-c", "copy", "merged.mp4"], check=True)

    v_in = [x for vf in voice_files for x in ("-i", vf)]
    subprocess.run(["ffmpeg", "-y", *v_in, "-filter_complex", "".join(f"[{i}:a]" for i in range(len(voice_files))) + f"concat=n={len(voice_files)}:v=0:a=1[aout]", "-map", "[aout]", "-ar", "44100", "-ac", "2", "voice_full.wav"], check=True)

    cmd = ["ffmpeg", "-y", "-i", "merged.mp4", "-i", "voice_full.wav", "-stream_loop", "-1", "-i", bgm_path]
    fparts = [
        f"[0:v]drawbox=x=0:y=0:w=1080:h=290:color=black@0.58:t=fill,subtitles=filename={ass_path}:fontsdir=.[vout]",
        "[1:a]aresample=44100,aformat=channel_layouts=stereo,volume=1.65[voice]",
        "[2:a]aresample=44100,aformat=channel_layouts=stereo,volume=0.22[bgm]",
    ]
    labels, idx_in = ["[voice]", "[bgm]"], 3
    for i, (t_sec, s_type) in enumerate(sfx_events):
        ms = int(round(t_sec * 1000))
        sf = f"sfx_{s_type}.wav" if os.path.exists(f"sfx_{s_type}.wav") else "sfx_pop.wav"
        cmd.extend(["-i", sf])
        fparts.append(f"[{idx_in}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={ms}|{ms},volume=0.78[s{i}]")
        labels.append(f"[s{i}]")
        idx_in += 1

    fparts.append("".join(labels) + f"amix=inputs={len(labels)}:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.95,afade=t=out:st={max(0.5, total_dur - 0.4):.2f}:d=0.4[aout]")
    cmd.extend(["-filter_complex", ";".join(fparts), "-map", "[vout]", "-map", "[aout]", "-t", f"{total_dur:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-b:a", "192k", "-pix_fmt", "yuv420p", out])
    subprocess.run(cmd, check=True)


def upload_yt(video_path, title, description):
    creds = Credentials(token=None, refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"].strip(), token_uri="https://oauth2.googleapis.com/token", client_id=os.environ["YOUTUBE_CLIENT_ID"].strip(), client_secret=os.environ["YOUTUBE_CLIENT_SECRET"].strip(), scopes=["https://www.googleapis.com/auth/youtube.upload"])
    yt = build("youtube", "v3", credentials=creds)
    req = yt.videos().insert(part="snippet,status", body={"snippet": {"title": title[:95], "description": description, "tags": ["memes", "funny", "animals", "shorts"], "categoryId": "23"}, "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False}}, media_body=MediaFileUpload(video_path, chunksize=-1, resumable=True))
    print("유튜브 업로드 완료!", req.execute()["id"])


if __name__ == "__main__":
    font_name = download_meme_font()
    bgm_path = prepare_meme_audio()
    plan = generate_script()
    print("제목:", plan["title"], "| 캐릭터/화풍:", plan["consistent_style"])

    svids, vfiles, timings, sfx_events, cur = [], [], [], [], 0.0
    total_sc = len(plan["scenes"])
    for idx, sc in enumerate(plan["scenes"]):
        is_tw = (sc["sfx_type"] == "boom")
        is_last = (idx == total_sc - 1)
        vp, dur = asyncio.run(generate_deadpan_voice(sc["caption"], idx, is_twist=is_tw, is_last=is_last))
        img = generate_meme_image(f"{plan['consistent_style']}, {sc['image_prompt']}", idx)
        svids.append(render_meme_cut(img, dur, idx, is_shake=is_tw))
        vfiles.append(vp)
        sfx_events.append((cur, sc["sfx_type"]))
        timings.append((sc["caption"], dur))
        cur += dur

    create_meme_ass(plan["top_meme_hook"], timings, font_name, cur)
    build_meme_video(svids, vfiles, sfx_events, bgm_path, cur)
    try:
        upload_yt("final_shorts.mp4", plan["title"], plan["description"])
    except Exception as e:
        print("업로드 건너뜀:", e)
