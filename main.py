import base64, json, math, os, random, struct, subprocess, wave
import requests
from google import genai
from pydantic import BaseModel
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload


class VisualCut(BaseModel):
    image_prompt: str
    sfx_type: str  # "pop" | "boing" | "whoosh" | "ding" | "boom"


class SilentCatPlan(BaseModel):
    title: str
    description: str
    cat_character: str
    scenes: list[VisualCut]


COMEDY_PLOTS = [
    "cat ignoring an expensive luxury cat bed and squeezing its chubby body into a tiny ripped cardboard box until it explodes, then sleeping happily inside the ruins",
    "cat disgusted by healthy diet food in its bowl, sneaking to steal a giant whole pizza at 3 AM, getting caught red-handed covered in cheese with zero remorse",
    "cat puffing up its fur to fight a robot vacuum cleaner, launching a dramatic flying karate kick, getting spun around, and hiding in shock",
    "cat trying to act like a serious chef in a kitchen, dropping eggs, setting a frying pan dramatically on fire, and proudly serving burnt toast",
    "cat trying to do heavy gym workouts (lifting tiny dumbbells, staring in mirror flexing, getting exhausted and falling asleep on the bench)",
]


def generate_script():
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"].strip())
    prompt = f"""
    You create pure VISUAL slapstick cat comedy Reels/Shorts with ZERO words or subtitles.
    Plot idea: "{random.choice(COMEDY_PLOTS)}"

    Rules:
    1. Design a crystal-clear 7-scene visual gag where ANY human on Earth understands the joke instantly just from the pictures!
    2. cat_character: ONE hyper-expressive funny cat kept consistent across all 7 scenes (e.g., "chubby expressive orange tabby cat, hyper-realistic photography, bright vivid natural lighting, funny wide eyes").
    3. STRICT ANGLE & ESCALATION (NO repetitive poses!):
       - Scene 0: wide establishing shot showing the setup
       - Scene 1: close-up suspicious side-eye look
       - Scene 2: dynamic mid-action lunge or sneaky movement
       - Scene 3: over-the-shoulder or high-angle hilarious mistake
       - Scene 4: dramatic tilted close-up mid-chaos disaster
       - Scene 5: extreme zoom-in shocked or panicked face
       - Scene 6: smug / proud / totally unbothered aftermath close-up
    4. Each scene:
       - image_prompt: Vivid 18-25 word English prompt describing the exact physical comedy pose, props, and facial expression + "vertical 9:16 portrait, no text, no words, no watermark".
       - sfx_type: Pick "pop", "whoosh", "ding", "boing" (cartoon spring), or "boom" (use "boom" or "boing" on scenes 4 & 5!).
    5. title: Catchy English title with #cat #catmemes #funny #shorts (under 55 chars).
    6. description: Viral global tags (#cat #funnycats #catmemes #cute #reels #shorts #fyp).
    """
    res = client.interactions.create(
        model="gemini-3.8-flash",
        input=prompt,
        response_format={"type": "text", "mime_type": "application/json", "schema": SilentCatPlan.model_json_schema()},
    )
    return json.loads(res.output_text)


def generate_cat_image(prompt, idx):
    acc, tok = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip(), os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    out = f"cat_{idx}.png"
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
        r3 = requests.get("https://pixabay.com/api/", params={"key": pk, "q": "funny cat", "image_type": "photo", "orientation": "vertical", "per_page": 15}, timeout=30)
        if r3.ok and r3.json().get("hits"):
            with open(out, "wb") as f:
                f.write(requests.get(random.choice(r3.json()["hits"])["largeImageURL"], timeout=30).content)
            return out
    raise RuntimeError("고양이 이미지 생성 실패")


def render_cat_cut(img_path, dur, idx, is_shake=False):
    out = f"scene_{idx}.mp4"
    frames = int(round(dur * 30))
    m = idx % 3
    if m == 0:
        zp = f"zoompan=z='1+0.26*(on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1160x2060:fps=30"
    elif m == 1:
        zp = f"zoompan=z='1.26-0.24*(on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1160x2060:fps=30"
    else:
        zp = f"zoompan=z='1.22':x='(iw-iw/zoom)*min(1,on/{frames})':y='ih/2-(ih/zoom/2)':d={frames}:s=1160x2060:fps=30"

    crop_f = "crop=1080:1920:40+28*sin(n*2.0)*exp(-n/10):70+28*cos(n*2.4)*exp(-n/10),fade=t=in:st=0:d=0.05:color=white" if is_shake else "crop=1080:1920:40:70"
    vf = f"scale=2320:4120:force_original_aspect_ratio=increase:flags=lanczos,crop=2320:4120,{zp},setsar=1,{crop_f},eq=contrast=1.08:saturation=1.24:brightness=0.02,unsharp=5:5:0.65:5:5:0.0"
    subprocess.run(["ffmpeg", "-y", "-i", img_path, "-vf", vf, "-t", f"{dur:.2f}", "-an", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", out], check=True)
    return out


def write_wav(path, samples, sr=44100):
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr)
        wf.writeframes(b"".join(struct.pack("<h", max(-32767, min(32767, int(s * 32767)))) for s in samples))


def prepare_comic_audio():
    sr = 44100
    for fname, url, ms in [
        ("sfx_pop.wav", "https://assets.mixkit.co/active_storage/sfx/2356/2356-preview.mp3", 0.45),
        ("sfx_boom.wav", "https://assets.mixkit.co/active_storage/sfx/2908/2908-preview.mp3", 1.0),
        ("sfx_whoosh.wav", "https://assets.mixkit.co/active_storage/sfx/1490/1490-preview.mp3", 0.55),
        ("sfx_ding.wav", "https://assets.mixkit.co/active_storage/sfx/586/586-preview.mp3", 0.7),
    ]:
        try:
            r = requests.get(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://mixkit.co/"}, timeout=20)
            r.raise_for_status()
            with open(f"raw_{fname}.mp3", "wb") as f:
                f.write(r.content)
            subprocess.run(["ffmpeg", "-y", "-i", f"raw_{fname}.mp3", "-af", "silenceremove=start_periods=1:start_threshold=-38dB", "-t", str(ms), "-ar", "44100", "-ac", "2", fname], check=True)
        except Exception:
            write_wav(fname, [math.sin(2 * math.pi * 850 * (i / sr)) * math.exp(-(i / sr) * 10) * 0.6 for i in range(int(sr * 0.25))], sr)

    # 카툰 "띠용~" 스프링 효과음 합성
    boing, ph = [], 0.0
    for i in range(int(sr * 0.36)):
        t = i / sr
        f = 320 + 260 * math.sin(2 * math.pi * 16 * t) * math.exp(-t * 3) + 180 * t
        ph += 2 * math.pi * f / sr
        boing.append(math.sin(ph) * 0.75 * math.exp(-t * 5))
    write_wav("tmp_boing.wav", boing, sr)
    subprocess.run(["ffmpeg", "-y", "-i", "tmp_boing.wav", "-ar", "44100", "-ac", "2", "sfx_boing.wav"], check=True)

    if os.path.exists("bgm.mp3"):
        subprocess.run(["ffmpeg", "-y", "-i", "bgm.mp3", "-ar", "44100", "-ac", "2", "bgm.wav"], check=True)
        return "bgm.wav"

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


def build_silent_comedy(scene_videos, sfx_events, bgm_path, total_dur, out="final_shorts.mp4"):
    with open("v_concat.txt", "w", encoding="utf-8") as f:
        f.writelines(f"file '{sv}'\n" for sv in scene_videos)
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "v_concat.txt", "-c", "copy", "merged.mp4"], check=True)

    cmd = ["ffmpeg", "-y", "-i", "merged.mp4", "-stream_loop", "-1", "-i", bgm_path]
    fparts = ["[1:a]aresample=44100,aformat=channel_layouts=stereo,volume=0.62[bgm]"]
    labels, idx_in = ["[bgm]"], 2
    for i, (t_sec, s_type) in enumerate(sfx_events):
        ms = int(round(t_sec * 1000))
        sf = f"sfx_{s_type}.wav" if os.path.exists(f"sfx_{s_type}.wav") else "sfx_pop.wav"
        cmd.extend(["-i", sf])
        fparts.append(f"[{idx_in}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={ms}|{ms},volume=0.90[s{i}]")
        labels.append(f"[s{i}]")
        idx_in += 1

    fparts.append("".join(labels) + f"amix=inputs={len(labels)}:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.95,afade=t=out:st={max(0.5, total_dur - 0.35):.2f}:d=0.35[aout]")
    cmd.extend(["-filter_complex", ";".join(fparts), "-map", "0:v", "-map", "[aout]", "-t", f"{total_dur:.2f}", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", out])
    subprocess.run(cmd, check=True)


def upload_yt(video_path, title, description):
    creds = Credentials(token=None, refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"].strip(), token_uri="https://oauth2.googleapis.com/token", client_id=os.environ["YOUTUBE_CLIENT_ID"].strip(), client_secret=os.environ["YOUTUBE_CLIENT_SECRET"].strip(), scopes=["https://www.googleapis.com/auth/youtube.upload"])
    yt = build("youtube", "v3", credentials=creds)
    req = yt.videos().insert(part="snippet,status", body={"snippet": {"title": title[:95], "description": description, "tags": ["cat", "catmemes", "funny", "shorts"], "categoryId": "15"}, "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False}}, media_body=MediaFileUpload(video_path, chunksize=-1, resumable=True))
    print("유튜브 업로드 완료!", req.execute()["id"])


if __name__ == "__main__":
    bgm_path = prepare_comic_audio()
    plan = generate_script()
    print("제목:", plan["title"], "| 고양이:", plan["cat_character"])

    svids, sfx_events, cur = [], [], 0.0
    for idx, sc in enumerate(plan["scenes"]):
        dur = 2.1 if idx >= len(plan["scenes"]) - 2 else 1.5
        img = generate_cat_image(f"{plan['cat_character']}, {sc['image_prompt']}", idx)
        svids.append(render_cat_cut(img, dur, idx, is_shake=(sc["sfx_type"] in ("boom", "boing"))))
        sfx_events.append((cur, sc["sfx_type"]))
        cur += dur

    build_silent_comedy(svids, sfx_events, bgm_path, cur)
    try:
        upload_yt("final_shorts.mp4", plan["title"], plan["description"])
    except Exception as e:
        print("업로드 건너뜀:", e)
