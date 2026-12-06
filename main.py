import base64, json, math, os, random, re, struct, subprocess, wave
import requests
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
    "dramatic escalation of a tiny everyday disaster (stepping on Lego, checking Monday emails, 1% phone battery) shown through expressive animals",
    "animals secretly hitting the gym, driving sports cars, or DJing at a rave the moment the owner leaves for work",
]


def generate_script():
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"].strip())
    prompt = f"""
    You are a viral global Instagram Reels & YouTube Shorts comedy creator.
    Concept: "{random.choice(IDEAS)}"

    Rules:
    1. Build an absurd, laugh-out-loud 6-scene visual meme story (each cut ~2.2s, total ~13.5s).
    2. consistent_style: Keep ONE funny expressive main animal/subject + hyper-realistic vivid lighting consistent across all 6 scenes (e.g., "hyper-realistic photography, expressive chubby shiba inu wearing a tiny business suit, bright cinematic lighting, shallow depth of field").
    3. top_meme_hook: Punchy 4 to 7 word English meme header (NO emojis, e.g., "POV: Your dog becomes your landlord", "Spending $100M to kill ONE mosquito").
    4. Each scene:
       - caption: Ultra-short, punchy, global easy English (2 to 5 words max, NO emojis, e.g., "3:00 AM.", "Checks the crypto chart.", "Down 99 percent.", "Pack your bags.").
       - image_prompt: Hilarious, hyper-expressive 15-22 word English visual prompt describing exact pose/face/chaos + "vertical 9:16 portrait, no text, no watermark".
       - sfx_type: Pick "pop", "whoosh", "ding", or "boom" ("boom" on the biggest punchline cut!).
    5. title: Viral English title with #memes #funny #shorts (under 55 chars).
    6. description: Viral tags (#memes #funny #animals #cat #reels #shorts #fyp).
    """
    res = client.interactions.create(
        model="gemini-3.8-flash",
        input=prompt,
        response_format={"type": "text", "mime_type": "application/json", "schema": AnimalWhatIfPlan.model_json_schema()},
    )
    return json.loads(res.output_text)


def download_font():
    if not os.path.exists("BlackHanSans-Regular.ttf"):
        r = requests.get("https://github.com/google/fonts/raw/main/ofl/blackhansans/BlackHanSans-Regular.ttf", timeout=25)
        r.raise_for_status()
        with open("BlackHanSans-Regular.ttf", "wb") as f:
            f.write(r.content)
    return subprocess.check_output(["fc-query", "--format=%{family[0]}", "BlackHanSans-Regular.ttf"], text=True).strip()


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


def render_meme_cut(img_path, dur, idx, is_twist=False):
    out = f"scene_{idx}.mp4"
    frames = int(round(dur * 30))
    m = idx % 3
    if m == 0:
        zp = f"zoompan=z='1+0.24*(on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30"
    elif m == 1:
        zp = f"zoompan=z='1.24-0.22*(on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30"
    else:
        zp = f"zoompan=z='1.20':x='(iw-iw/zoom)*min(1,on/{frames})':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30"
    flash = ",fade=t=in:st=0:d=0.05:color=white" if is_twist else ""
    vf = f"scale=2160:3840:force_original_aspect_ratio=increase:flags=lanczos,crop=2160:3840,{zp},setsar=1,eq=contrast=1.08:saturation=1.22:brightness=0.02,unsharp=5:5:0.6:5:5:0.0{flash}"
    subprocess.run(["ffmpeg", "-y", "-i", img_path, "-vf", vf, "-t", f"{dur:.2f}", "-an", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", out], check=True)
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
    return re.sub(r"[^\x20-\x7E가-힣ㄱ-ㅎㅏ-ㅣ]", "", txt).replace("{", "").replace("}", "").strip()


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
Style: TopMeme,{font_name},64,&H00FFFFFF,&H000000FF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,8,3,8,50,50,150,1
Style: CapMeme,{font_name},74,&H0000E6FF,&H000000FF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,10,4,2,55,55,400,1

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


def build_meme_video(scene_videos, sfx_events, bgm_path, total_dur, ass_path="subs.ass", out="final_shorts.mp4"):
    with open("v_concat.txt", "w", encoding="utf-8") as f:
        f.writelines(f"file '{sv}'\n" for sv in scene_videos)
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "v_concat.txt", "-c", "copy", "merged.mp4"], check=True)

    cmd = ["ffmpeg", "-y", "-i", "merged.mp4", "-stream_loop", "-1", "-i", bgm_path]
    fparts = [f"[0:v]drawbox=x=0:y=0:w=1080:h=290:color=black@0.55:t=fill,subtitles=filename={ass_path}:fontsdir=.[vout]", "[1:a]aresample=44100,aformat=channel_layouts=stereo,volume=0.58[bgm]"]
    labels, idx_in = ["[bgm]"], 2
    for i, (t_sec, s_type) in enumerate(sfx_events):
        ms = int(round(t_sec * 1000))
        sf = f"sfx_{s_type}.wav" if os.path.exists(f"sfx_{s_type}.wav") else "sfx_pop.wav"
        cmd.extend(["-i", sf])
        fparts.append(f"[{idx_in}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={ms}|{ms},volume=0.85[s{i}]")
        labels.append(f"[s{i}]")
        idx_in += 1

    fparts.append("".join(labels) + f"amix=inputs={len(labels)}:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.95,afade=t=out:st={max(0.5, total_dur - 0.4):.2f}:d=0.4[aout]")
    cmd.extend(["-filter_complex", ";".join(fparts), "-map", "[vout]", "-map", "[aout]", "-t", f"{total_dur:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-b:a", "192k", "-pix_fmt", "yuv420p", out])
    subprocess.run(cmd, check=True)


def upload_yt(video_path, title, description):
    creds = Credentials(token=None, refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"].strip(), token_uri="https://oauth2.googleapis.com/token", client_id=os.environ["YOUTUBE_CLIENT_ID"].strip(), client_secret=os.environ["YOUTUBE_CLIENT_SECRET"].strip(), scopes=["https://www.googleapis.com/auth/youtube.upload"])
    yt = build("youtube", "v3", credentials=creds)
    req = yt.videos().insert(part="snippet,status", body={"snippet": {"title": title[:95], "description": description, "tags": ["memes", "funny", "animals", "shorts"], "categoryId": "23"}, "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False}}, media_body=MediaFileUpload(video_path, chunksize=-1, resumable=True))
    print("유튜브 업로드 완료!", req.execute()["id"])


if __name__ == "__main__":
    font_name = download_font()
    bgm_path = prepare_meme_audio()
    plan = generate_script()
    print("제목:", plan["title"], "| 캐릭터/화풍:", plan["consistent_style"])

    svids, timings, sfx_events, cur = [], [], [], 0.0
    for idx, sc in enumerate(plan["scenes"]):
        dur = 2.5 if idx == len(plan["scenes"]) - 1 else 2.2
        img = generate_meme_image(f"{plan['consistent_style']}, {sc['image_prompt']}", idx)
        svids.append(render_meme_cut(img, dur, idx, is_twist=(sc["sfx_type"] == "boom")))
        sfx_events.append((cur, sc["sfx_type"]))
        timings.append((sc["caption"], dur))
        cur += dur

    create_meme_ass(plan["top_meme_hook"], timings, font_name, cur)
    build_meme_video(svids, sfx_events, bgm_path, cur)
    try:
        upload_yt("final_shorts.mp4", plan["title"], plan["description"])
    except Exception as e:
        print("업로드 건너뜀:", e)
