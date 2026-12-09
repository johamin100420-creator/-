import asyncio, json, math, os, random, shutil, struct, subprocess, sys, time, wave
import requests, edge_tts
from google import genai
from pydantic import BaseModel
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def load_keys_file(path="keys.txt"):
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and v and "여기에_" not in v:
                os.environ[k] = v


class Segment(BaseModel):
    narration: str
    highlight_word: str
    visual_mood: str


class MinimalArchivePlan(BaseModel):
    title: str
    description: str
    top_title_1: str
    top_title_2: str
    segments: list[Segment]


ARCHIVE_TOPICS = [
    "큰 돈과 행운이 들어오기 직전, 내 주변에 반드시 나타나는 소름 돋는 징조 3가지",
    "말 한마디 안 해도 사람들이 절대 만만하게 못 보는 사람의 아우라 특징 3가지",
    "상대방이 나한테 무의식적으로 끌리게 만드는 검증된 뇌과학 심리 법칙 3가지",
    "당신의 뇌가 가난과 불안을 스스로 끌어당기는 최악의 무의식 습관 3가지",
    "잠들기 직전 5분, 원하는 현실을 뇌에 강제로 각인시키는 3가지 방법",
    "AI와 미래 시대에 결국 남들보다 10배 더 대접받고 살아남는 사람의 특징 3가지",
    "양자역학과 뇌과학으로 증명된, 운이 미친 듯이 풀리기 시작하는 3가지 신호",
]

SAFE_VISUAL_MOODS = {
    "night_city": ["night city skyline lights", "rainy neon street night", "car lights bokeh night"],
    "silhouette_walk": ["silhouette walking sunset", "man standing cliff", "person walking fog"],
    "cosmos_galaxy": ["milky way night sky", "deep space nebula", "aurora borealis night"],
    "golden_light": ["sunlight rays forest", "golden dust particles", "sunrise mountain peak"],
    "ocean_waves": ["dark ocean waves", "calm sea sunset reflection", "underwater light rays"],
    "time_clock": ["hourglass sand", "antique clock gears", "pocket watch dark"],
    "candle_fire": ["candle flame dark", "sparks fire night", "incense smoke dark"],
    "rain_window": ["raindrops window night", "rain puddle reflection", "lightning storm clouds"],
    "statue_art": ["marble sculpture museum", "chess board dark", "ancient temple pillars"],
    "mind_eye": ["human eye iris", "light prism dark", "abstract light waves"],
    "luxury_gold": ["gold particles abstract", "sparkling bokeh gold", "modern glass architecture"],
    "misty_forest": ["misty pine forest", "waterfall mist", "autumn forest path"],
    "book_study": ["old library books", "writing pen notebook", "coffee steam morning"],
    "future_tech": ["digital network abstract", "futuristic tunnel light", "earth globe space"],
    "mirror_shadow": ["person looking mirror", "dramatic shadow silhouette", "spiral staircase architecture"],
}


def generate_script():
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("keys.txt 파일에 GEMINI_API_KEY를 넣어주세요.")
    client = genai.Client(api_key=api_key)
    topic = random.choice(ARCHIVE_TOPICS)
    mood_keys = ", ".join(SAFE_VISUAL_MOODS.keys())

    prompt = f"""
    너는 '인간 심리, 뇌과학, 우주, 끌어당김과 운의 원리'를 다뤄서 스와이프 이탈률을 확 낮추는 대한민국 1티어 쇼츠 PD야.
    오늘의 주제: "{topic}"

    [말투 & 이탈률 방어 규칙 — 매우 중요!]
    - 첫 2초(segment 0)에서 뜸 들이면 시청자가 바로 넘겨버려! 14~20자 이내로 "어? 내 얘기인가?" 하게 바로 찌르고 즉시 "첫 번째"로 들어가야 해.
    - AI 성우가 사람처럼 읽도록 매 문장 끝을 "~습니다"로 도배하지 말고 "~하죠.", "~거든요.", "~입니다.", "~일지도 모릅니다."를 자연스럽게 섞어줘.
    - 전체 길이 22~24초에 맞춰 군더더기 없이 묵직하고 명확하게 써줘.

    [필수 구조: 정확히 5개 segment]
    - segment 0 (초반 2초 훅): 14~20자 이내로 강렬하게 던지기 (예: "큰 돈이 들어오기 전, 꼭 생기는 3가지 징조입니다.")
    - segment 1 (첫 번째): "첫 번째, ..." 로 시작하는 공백 포함 22~30자 문장.
    - segment 2 (두 번째): "두 번째, ..." 로 시작하는 공백 포함 22~30자 문장.
    - segment 3 (세 번째): "세 번째, ..." 로 시작하는 공백 포함 22~30자 문장.
    - segment 4 (마무리 & 저장 유도): 공백 포함 15~22자 한 줄. (예: "이미 시작됐다면, 지금 이 영상을 저장해 두세요.")

    [화면 다양성 규칙]
    - visual_mood는 반드시 [{mood_keys}] 중에서 고르되, 5개 segment가 **전부 서로 다른 visual_mood** 를 가지도록 배치해줘!

    [추가 필드]
    - top_title_1, top_title_2: 상단 2줄 제목. 각 공백 포함 6~10자 이내. (스크롤 멈출 만큼 직관적이고 궁금하게!)
    - highlight_word: 각 segment의 narration 안에 실제로 똑같이 들어있는 핵심 단어 1개 (2~5자).
    - title: 유튜브 제목 (#Shorts 포함 45자 이내).
    - description: 요약 + 해시태그 (#쇼츠 #심리학 #뇌과학 #우주 #끌어당김 #Shorts).
    """

    models_to_try = [
        ("gemini-3.8-flash", 10),
        ("gemini-3.8-flash", 20),
        ("gemini-4-hydrogen", 10),
        ("gemini-4-hydrogen", 20),
    ]
    last_err = None
    for model_name, wait_sec in models_to_try:
        try:
            print(f"제미나이 대본 생성 시도: {model_name}")
            res = client.interactions.create(
                model=model_name,
                input=prompt,
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": MinimalArchivePlan.model_json_schema(),
                },
            )
            return json.loads(res.output_text)
        except Exception as e:
            last_err = e
            print(f"{model_name} 일시 혼잡 -> {wait_sec}초 후 재시도: {e}")
            time.sleep(wait_sec)
    raise last_err


def load_clean_font():
    if os.name == "nt":
        return "Malgun Gothic"
    if shutil.which("fc-query"):
        for fname, url in [
            ("Pretendard-Bold.ttf", "https://github.com/orioncactus/pretendard/raw/main/packages/pretendard/dist/public/static/Pretendard-Bold.ttf"),
            ("NanumGothicBold.ttf", "https://github.com/google/fonts/raw/main/ofl/nanumgothic/NanumGothic-Bold.ttf"),
        ]:
            try:
                if not os.path.exists(fname):
                    r = requests.get(url, timeout=25)
                    if r.ok and len(r.content) > 100000:
                        with open(fname, "wb") as f:
                            f.write(r.content)
                if os.path.exists(fname):
                    fam = subprocess.check_output(["fc-query", "--format=%{family[0]}", fname], text=True).strip()
                    if fam:
                        return fam
            except Exception:
                pass
    return "Noto Sans CJK KR"


def safe_get(url, params=None, headers=None, timeout=30, stream=False):
    for _ in range(2):
        r = requests.get(url, params=params, headers=headers, timeout=timeout, stream=stream)
        if r.status_code == 429:
            time.sleep(4)
            continue
        return r
    return r


def load_used_clip_ids(path="used_clips.txt"):
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        return [x.strip() for x in f if x.strip()]


def save_used_clip_ids(ids_list, path="used_clips.txt"):
    trimmed = ids_list[-120:]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(trimmed))


def fetch_mood_videos(segments):
    api_key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("keys.txt 파일에 PIXABAY_API_KEY를 넣어주세요.")
    headers = {"User-Agent": "Mozilla/5.0"}

    # 한 영상 안에서 같은 분위기 중복 방지
    all_keys = list(SAFE_VISUAL_MOODS.keys())
    used_moods = set()
    final_moods = []
    for seg in segments:
        mkey = seg["visual_mood"] if seg["visual_mood"] in SAFE_VISUAL_MOODS else random.choice(all_keys)
        if mkey in used_moods:
            avail = [k for k in all_keys if k not in used_moods]
            mkey = random.choice(avail) if avail else mkey
        used_moods.add(mkey)
        final_moods.append(mkey)

    recent_ids = load_used_clip_ids()
    recent_set = set(recent_ids)
    used_urls = set()
    chosen_files = []

    def search_pool(mood_key):
        queries = list(SAFE_VISUAL_MOODS.get(mood_key, SAFE_VISUAL_MOODS["night_city"]))
        random.shuffle(queries)
        fresh_vert, fresh_land, old_pool = [], [], []

        for q in queries:
            order = random.choice(["popular", "latest"])
            page = random.choice([1, 2])
            time.sleep(0.6)
            r = safe_get(
                "https://pixabay.com/api/videos/",
                params={
                    "key": api_key,
                    "q": q,
                    "video_type": "film",
                    "order": order,
                    "page": page,
                    "per_page": 20,
                    "safesearch": "true",
                },
                headers=headers,
            )
            hits = r.json().get("hits", []) if r.ok else []
            if not hits and page > 1:
                time.sleep(0.5)
                r = safe_get(
                    "https://pixabay.com/api/videos/",
                    params={"key": api_key, "q": q, "video_type": "film", "order": "popular", "page": 1, "per_page": 20, "safesearch": "true"},
                    headers=headers,
                )
                hits = r.json().get("hits", []) if r.ok else []

            for h in hits:
                vid_id = str(h.get("id", ""))
                v = h.get("videos", {}).get("large") or h.get("videos", {}).get("medium")
                if not v or not v.get("url") or v["url"] in used_urls:
                    continue
                item = (vid_id, v["url"])
                if vid_id in recent_set:
                    old_pool.append(item)
                elif v.get("height", 0) >= v.get("width", 1):
                    fresh_vert.append(item)
                else:
                    fresh_land.append(item)

        random.shuffle(fresh_vert)
        random.shuffle(fresh_land)
        random.shuffle(old_pool)
        return fresh_vert + fresh_land + old_pool

    for idx, mkey in enumerate(final_moods):
        pool = search_pool(mkey)
        if not pool:
            pool = search_pool(random.choice(all_keys))

        downloaded = None
        while pool:
            vid_id, url = pool.pop(0)
            if url in used_urls:
                continue
            try:
                time.sleep(0.5)
                fname = f"raw_clip_{idx}.mp4"
                with safe_get(url, headers=headers, timeout=60, stream=True) as vr:
                    vr.raise_for_status()
                    with open(fname, "wb") as f:
                        for ch in vr.iter_content(8192):
                            f.write(ch)
                used_urls.add(url)
                if vid_id:
                    recent_ids.append(vid_id)
                    recent_set.add(vid_id)
                downloaded = fname
                print(f"시네마틱 영상 확보 ({idx+1}/{len(final_moods)}): {mkey} [ID:{vid_id}]")
                break
            except Exception as e:
                print(f"영상 재시도({e})")

        if not downloaded:
            if chosen_files:
                downloaded = chosen_files[-1]
            else:
                raise RuntimeError("Pixabay에서 영상을 가져오지 못했습니다. PIXABAY_API_KEY를 확인하세요.")
        chosen_files.append(downloaded)

    save_used_clip_ids(recent_ids)
    return chosen_files


def get_duration(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", path],
        text=True,
    ).strip()
    return float(out)


def tts_elevenlabs(speech, out_mp3):
    api_key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    if not api_key:
        return False

    preferred_voice = os.environ.get("ELEVENLABS_VOICE_ID", "").strip() or "nPczCjzI2devNBz1zQrb"
    headers = {
        "xi-api-key": api_key,
        "Content-Type": "application/json",
        "Accept": "audio/mpeg",
    }
    payload = {
        "text": speech,
        "model_id": "eleven_multilingual_v2",
        "voice_settings": {
            "stability": 0.45,
            "similarity_boost": 0.78,
            "style": 0.25,
            "use_speaker_boost": True,
        },
    }

    for vid in [preferred_voice, "pNInz6obpgDQGcFmaJgB"]:
        try:
            r = requests.post(
                f"https://api.elevenlabs.io/v1/text-to-speech/{vid}",
                headers=headers,
                json=payload,
                timeout=45,
            )
            if r.ok and len(r.content) > 1500:
                with open(out_mp3, "wb") as f:
                    f.write(r.content)
                return True
            print(f"ElevenLabs 응답({r.status_code}): {r.text[:160]}")
        except Exception as e:
            print(f"ElevenLabs 예외: {e}")

    try:
        vr = requests.get("https://api.elevenlabs.io/v1/voices", headers={"xi-api-key": api_key}, timeout=20)
        if vr.ok and vr.json().get("voices"):
            first_id = vr.json()["voices"][0]["voice_id"]
            r2 = requests.post(
                f"https://api.elevenlabs.io/v1/text-to-speech/{first_id}",
                headers=headers,
                json=payload,
                timeout=45,
            )
            if r2.ok and len(r2.content) > 1500:
                with open(out_mp3, "wb") as f:
                    f.write(r2.content)
                return True
    except Exception:
        pass

    return False


async def generate_human_voice(narration, idx, is_last=False):
    raw_mp3 = f"voice_raw_{idx}.mp3"
    clean_wav = f"voice_{idx}.wav"
    speech = narration.replace("*", "").strip()

    used_el = tts_elevenlabs(speech, raw_mp3)
    if used_el:
        print(f"음성 {idx+1}: ElevenLabs 사람 성우 적용")
    else:
        print(f"음성 {idx+1}: 백업 원음 성우 적용 (pitch 변조 없음)")
        try:
            await edge_tts.Communicate(speech, voice="ko-KR-HyunsuMultilingualNeural", rate="+10%").save(raw_mp3)
        except Exception:
            await edge_tts.Communicate(speech, voice="ko-KR-InJoonNeural", rate="+10%").save(raw_mp3)

    trimmed_wav = f"voice_trim_{idx}.wav"
    subprocess.run([
        "ffmpeg", "-y", "-i", raw_mp3,
        "-af", "silenceremove=start_periods=1:start_silence=0.02:start_threshold=-46dB,areverse,silenceremove=start_periods=1:start_silence=0.07:start_threshold=-46dB,areverse,aresample=44100",
        "-ac", "2", trimmed_wav
    ], check=True)

    raw_dur = get_duration(trimmed_wav)
    pause = 0.70 if is_last else 0.25
    snapped_dur = round(math.ceil((raw_dur + pause) * 10) / 10.0, 1)

    subprocess.run([
        "ffmpeg", "-y", "-i", trimmed_wav,
        "-af", f"apad,atrim=0:{snapped_dur:.1f}",
        "-ar", "44100", "-ac", "2", clean_wav
    ], check=True)
    return clean_wav, snapped_dur


def render_cinematic_clip(raw_mp4, dur, fade_overlap, idx, is_last=False):
    out_mp4 = f"scene_{idx}.mp4"
    render_len = dur if is_last else round(dur + fade_overlap, 1)
    src_dur = get_duration(raw_mp4)

    # 과하게 어둡게 뭉개지 않도록 조정해 장면별 색감 차이 유지
    vf = (
        "scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,"
        "crop=1080:1920,setsar=1,fps=30,"
        "eq=contrast=1.08:saturation=0.92:brightness=-0.03,"
        "vignette=PI/7,settb=1/30000"
    )

    if src_dur > render_len + 1.5:
        ss = round((idx * 2.3) % max(0.3, src_dur - render_len - 0.5), 2)
        cmd = [
            "ffmpeg", "-y", "-ss", f"{ss:.2f}", "-i", raw_mp4,
            "-t", f"{render_len:.1f}", "-vf", vf, "-an",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-video_track_timescale", "30000",
            out_mp4,
        ]
    else:
        cmd = [
            "ffmpeg", "-y", "-stream_loop", "-1", "-i", raw_mp4,
            "-t", f"{render_len:.1f}", "-vf", vf, "-an",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-video_track_timescale", "30000",
            out_mp4,
        ]
    subprocess.run(cmd, check=True)
    return out_mp4


def prepare_ambient_bgm():
    if os.path.exists("bgm.mp3"):
        subprocess.run(["ffmpeg", "-y", "-i", "bgm.mp3", "-ar", "44100", "-ac", "2", "bgm.wav"], check=True)
        return "bgm.wav"

    bgm_urls = [
        "https://assets.mixkit.co/music/132/132.mp3",
        "https://assets.mixkit.co/music/239/239.mp3",
        "https://assets.mixkit.co/music/736/736.mp3",
        "https://files.freemusicarchive.org/storage-freemusicarchive-org/tracks/0BJeQ5LxFZFAwUdexbeR3sVentOpAZSevoDgzTPc.mp3",
    ]
    for url in bgm_urls:
        try:
            r = requests.get(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://mixkit.co/"}, timeout=25)
            if r.ok and len(r.content) > 5000:
                with open("bgm_raw.mp3", "wb") as f:
                    f.write(r.content)
                subprocess.run(["ffmpeg", "-y", "-i", "bgm_raw.mp3", "-ar", "44100", "-ac", "2", "bgm.wav"], check=True)
                print("감성 BGM 로드 완료!")
                return "bgm.wav"
        except Exception:
            pass

    sr = 44100
    chords = [
        [220.0, 261.63, 329.63, 392.0],
        [174.61, 220.0, 261.63, 329.63],
        [130.81, 196.0, 246.94, 329.63],
        [196.0, 246.94, 293.66, 329.63],
    ]
    samples = []
    chord_sec = 3.0
    total_s = len(chords) * chord_sec
    for i in range(int(sr * total_s)):
        t = i / sr
        c_idx = int(t // chord_sec) % len(chords)
        ct = t % chord_sec
        env = math.sin(min(1.0, ct / 0.6) * math.pi / 2) * math.sin(min(1.0, (chord_sec - ct) / 0.6) * math.pi / 2)
        val = sum(math.sin(2 * math.pi * f * t) for f in chords[c_idx]) / 4.0
        samples.append(val * 0.45 * env)

    with wave.open("bgm_pad.wav", "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr)
        wf.writeframes(b"".join(struct.pack("<h", max(-32767, min(32767, int(s * 32767)))) for s in samples))
    subprocess.run(["ffmpeg", "-y", "-i", "bgm_pad.wav", "-af", "lowpass=f=600", "-ar", "44100", "-ac", "2", "bgm.wav"], check=True)
    return "bgm.wav"


def cs_to_ass(cs):
    return f"{cs // 360000}:{(cs % 360000) // 6000:02d}:{(cs % 6000) // 100:02d}.{cs % 100:02d}"


def split_clean_phrases(text, max_chars=12):
    raw_clauses = [p.strip() for p in text.replace("?", "?|").replace(".", ".|").replace(",", ",|").split("|") if p.strip()]
    chunks = []
    for clause in raw_clauses:
        words = clause.split()
        cur = ""
        for w in words:
            if cur and len(cur) + 1 + len(w) > max_chars:
                chunks.append(cur)
                cur = w
            else:
                cur = f"{cur} {w}".strip()
        if cur:
            chunks.append(cur)
    merged = []
    for ch in chunks:
        if merged and len(ch.replace(",", "").replace(".", "")) <= 2:
            merged[-1] = f"{merged[-1]} {ch}"
        else:
            merged.append(ch)
    return merged or [text]


def highlight_rich_gold(text, hw):
    clean = text.replace("{", "").replace("}", "")
    hw = (hw or "").replace("{", "").replace("}", "").strip()
    if hw and hw in clean:
        return clean.replace(hw, f"{{\\c&H38CCFF&}}{hw}{{\\c&HFFFFFF&}}")
    for p in hw.split():
        if len(p) >= 2 and p in clean:
            return clean.replace(p, f"{{\\c&H38CCFF&}}{p}{{\\c&HFFFFFF&}}")
    return clean


def create_minimal_ass(top1, top2, seg_data, total_dur, font_name, ass_path="subs.ass"):
    c1, c2 = top1.replace("{", "").replace("}", "").strip(), top2.replace("{", "").replace("}", "").strip()
    total_cs = int(round(total_dur * 100))

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: TopHeader,{font_name},74,&H00FFFFFF,&H000000FF,&H00000000,&H90000000,-1,0,0,0,100,100,1,0,1,5,3,8,60,60,185,1
Style: CleanSub,{font_name},74,&H00FFFFFF,&H000000FF,&H00000000,&H90000000,-1,0,0,0,100,100,1,0,1,5,3,2,70,70,360,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [
        header,
        f"Dialogue: 1,0:00:00.00,{cs_to_ass(total_cs)},TopHeader,,0,0,0,,{{\\fad(350,450)\\c&HFFFFFF&}}{c1}\\N{{\\c&H38CCFF&}}{c2}\n",
    ]

    cur_sec = 0.0
    prev_end_cs = 0
    for idx, (text, hw, dur) in enumerate(seg_data):
        pause = 0.70 if idx == len(seg_data) - 1 else 0.25
        speak_dur = max(0.6, dur - pause)
        chunks = split_clean_phrases(text, max_chars=12)
        weights = [max(1, len(c.replace(" ", ""))) for c in chunks]
        total_w = sum(weights)

        seg_start_cs = int(round(cur_sec * 100))
        seg_end_cs = int(round((cur_sec + speak_dur) * 100))
        t_ptr = cur_sec

        for ic, (c, w) in enumerate(zip(chunks, weights)):
            cd = speak_dur * (w / total_w)
            s_cs = max(prev_end_cs + 3, int(round(t_ptr * 100)) if ic > 0 else seg_start_cs)
            e_cs = min(seg_end_cs - 2, max(s_cs + 15, int(round((t_ptr + cd) * 100)) - 3))
            if s_cs >= e_cs:
                e_cs = s_cs + 15
            styled = highlight_rich_gold(c, hw)
            lines.append(f"Dialogue: 0,{cs_to_ass(s_cs)},{cs_to_ass(e_cs)},CleanSub,,0,0,0,,{{\\fad(80,60)}}{styled}\n")
            prev_end_cs = e_cs
            t_ptr += cd
        cur_sec += dur

    with open(ass_path, "w", encoding="utf-8") as f:
        f.writelines(lines)


def build_final_minimal(scene_videos, durations, voice_files, bgm_path, fade_overlap, ass_path="subs.ass", out="final_shorts.mp4"):
    total_dur = round(sum(durations), 1)
    n = len(scene_videos)

    if n == 1:
        subprocess.run(["ffmpeg", "-y", "-i", scene_videos[0], "-c", "copy", "video_merged.mp4"], check=True)
    else:
        v_inputs = [x for sv in scene_videos for x in ("-i", sv)]
        xf_parts = []
        cum = 0.0
        prev_lbl = "[0:v]"
        for i in range(1, n):
            cum = round(cum + durations[i - 1], 1)
            out_lbl = "[vmerged]" if i == n - 1 else f"[vx{i}]"
            xf_parts.append(f"{prev_lbl}[{i}:v]xfade=transition=fade:duration={fade_overlap:.1f}:offset={cum:.1f}{out_lbl}")
            prev_lbl = out_lbl

        subprocess.run([
            "ffmpeg", "-y", *v_inputs,
            "-filter_complex", ";".join(xf_parts),
            "-map", "[vmerged]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "video_merged.mp4",
        ], check=True)

    a_inputs = [x for vf in voice_files for x in ("-i", vf)]
    subprocess.run([
        "ffmpeg", "-y", *a_inputs,
        "-filter_complex", "".join(f"[{i}:a]" for i in range(n)) + f"concat=n={n}:v=0:a=1[aout]",
        "-map", "[aout]", "-ar", "44100", "-ac", "2", "voice_full.wav",
    ], check=True)

    fade_start = max(0.5, total_dur - 1.0)
    subprocess.run([
        "ffmpeg", "-y",
        "-i", "video_merged.mp4",
        "-i", "voice_full.wav",
        "-stream_loop", "-1", "-i", bgm_path,
        "-filter_complex",
        f"[0:v]subtitles=filename={ass_path}:fontsdir=.[vout];"
        "[1:a]aresample=44100,aformat=channel_layouts=stereo,volume=1.45[voice];"
        "[2:a]aresample=44100,aformat=channel_layouts=stereo,volume=0.18[bgm];"
        f"[voice][bgm]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.95,afade=t=out:st={fade_start:.2f}:d=1.0[aout]",
        "-map", "[vout]", "-map", "[aout]",
        "-t", f"{total_dur:.1f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-c:a", "aac", "-b:a", "192k", "-pix_fmt", "yuv420p",
        out,
    ], check=True)


def upload_yt(video_path, title, description):
    rt = os.environ.get("YOUTUBE_REFRESH_TOKEN", "").strip()
    cid = os.environ.get("YOUTUBE_CLIENT_ID", "").strip()
    cs = os.environ.get("YOUTUBE_CLIENT_SECRET", "").strip()
    if not rt or not cid or not cs:
        print("유튜브 키가 비어 있어 내 컴퓨터 폴더 저장(final_shorts.mp4)만 완료합니다.")
        return

    creds = Credentials(
        token=None,
        refresh_token=rt,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=cid,
        client_secret=cs,
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    yt = build("youtube", "v3", credentials=creds)
    req = yt.videos().insert(
        part="snippet,status",
        body={
            "snippet": {
                "title": title[:95],
                "description": description,
                "tags": ["Shorts", "쇼츠", "심리학", "뇌과학", "우주", "끌어당김"],
                "categoryId": "22",
            },
            "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False},
        },
        media_body=MediaFileUpload(video_path, chunksize=-1, resumable=True),
    )
    print("유튜브 업로드 완료! Video ID:", req.execute()["id"])


if __name__ == "__main__":
    load_keys_file("keys.txt")
    FADE_SEC = 0.4
    print("0. 폰트 & 감성 앰비언트 BGM 준비 중...")
    font_name = load_clean_font()
    bgm_path = prepare_ambient_bgm()

    print("1. 아카이브 22~24초 고완주율 대본 생성 중...")
    plan = generate_script()
    print("제목:", plan["title"])

    raw_clips = fetch_mood_videos(plan["segments"])

    scene_videos, durations, voice_files, seg_data = [], [], [], []
    total_segs = len(plan["segments"])
    for idx, seg in enumerate(plan["segments"]):
        is_last = (idx == total_segs - 1)
        vp, dur = asyncio.run(generate_human_voice(seg["narration"], idx, is_last=is_last))
        sv = render_cinematic_clip(raw_clips[idx], dur, FADE_SEC, idx, is_last=is_last)
        scene_videos.append(sv)
        durations.append(dur)
        voice_files.append(vp)
        seg_data.append((seg["narration"], seg["highlight_word"], dur))

    total_dur = round(sum(durations), 1)
    print(f"2. 선명한 골드 강조 자막 생성 중 (총 길이 {total_dur}초)...")
    create_minimal_ass(plan["top_title_1"], plan["top_title_2"], seg_data, total_dur, font_name)

    print("3. 디졸브 전환 & 최종 렌더링 중...")
    build_final_minimal(scene_videos, durations, voice_files, bgm_path, FADE_SEC)

    print("4. 유튜브 업로드 확인 중...")
    try:
        upload_yt("final_shorts.mp4", plan["title"], plan["description"])
    except Exception as e:
        print("업로드 건너뜀 (final_shorts.mp4 파일은 폴더에 정상 저장됨):", e)
