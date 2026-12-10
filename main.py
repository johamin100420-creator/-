import asyncio, base64, json, math, os, random, shutil, struct, subprocess, sys, time, wave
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
    image_prompt: str


class MinimalArchivePlan(BaseModel):
    title: str
    description: str
    top_title_1: str
    top_title_2: str
    segments: list[Segment]


ARCHIVE_TOPICS = [
    # 1. 무의식과 잠재의식
    "무의식이 당신의 인생을 바꾸기 시작할 때 나타나는 7가지 신호",
    "잠재의식이 완전히 바뀐 사람들의 공통점 5가지",
    "뇌가 새로운 현실을 받아들이기 시작했다는 6가지 증거",
    "당신의 무의식이 보내는 가장 강력한 경고 5가지",
    "잠들기 전 반복하면 사고방식이 달라지는 7가지 습관",
    "무의식이 당신의 행동을 통제하는 5가지 방식",
    "스스로도 모르게 인생을 망치는 무의식적 습관 7가지",
    "자기 자신에 대한 믿음이 바뀌기 시작할 때 나타나는 현상 5가지",
    "무의식에 깊이 각인된 생각이 행동을 바꾸는 과정",
    "당신의 뇌가 새로운 정체성을 만들어가는 5단계",
    # 2. 인생의 전환점과 변화
    "인생이 크게 바뀌기 직전 나타나는 7가지 신호",
    "성장하기 시작한 사람이 갑자기 혼자가 되는 이유 5가지",
    "인생의 전환점에서 인간관계가 달라지는 이유",
    "예전의 자신이 갑자기 싫어지기 시작하는 이유 5가지",
    "인생이 바뀌는 사람들에게 공통적으로 나타나는 심리 변화 7가지",
    "더 이상 과거의 자신으로 돌아갈 수 없게 되는 순간",
    "인생이 바뀌기 직전 모든 것이 지루해지는 이유",
    "진짜 성장이 시작된 사람에게 나타나는 6가지 변화",
    "어느 순간 사람들의 시선이 신경 쓰이지 않게 되는 이유",
    "자신이 완전히 달라졌다는 것을 깨닫는 순간 5가지",
    # 3. 인간 심리와 뇌과학
    "뇌가 당신을 속이는 가장 흔한 방법 7가지",
    "인간이 자신의 가능성을 스스로 제한하는 이유",
    "뇌가 위험보다 익숙함을 선택하는 이유 5가지",
    "생각이 많아질수록 행동이 어려워지는 이유",
    "인간의 집중력이 극적으로 달라지는 순간",
    "뇌가 특정 생각을 반복해서 떠올리는 이유 5가지",
    "자신감이 높은 사람들의 무의식적 행동 7가지",
    "인간의 뇌가 실패를 두려워하도록 설계된 이유",
    "혼자 있는 시간이 사람의 사고방식에 미치는 영향",
    "뇌가 새로운 습관을 받아들이는 과정 5단계",
    # 4. 성공과 부자의 사고방식
    "부자가 되기 시작한 사람들이 버리는 7가지 생각",
    "성공하는 사람들의 무의식에는 무엇이 있을까?",
    "평범한 사람과 성공하는 사람의 결정적인 사고방식 차이",
    "성공에 미친 사람들이 공통적으로 가진 5가지 특징",
    "목표를 이룬 사람들이 절대 하지 않는 행동 7가지",
    "돈을 벌기 시작하면 인간관계가 달라지는 이유",
    "성공하는 사람들은 왜 혼자 있는 시간을 중요하게 생각할까?",
    "자기 자신을 완전히 통제하는 사람들의 특징 6가지",
    "미래를 바꾸는 사람들의 아침 사고방식",
    "성공에 대한 집착이 강한 사람들의 심리 5가지",
    # 5. 운명, 현실, 인생의 신호
    "인생에서 새로운 기회가 찾아오기 전 나타나는 7가지 변화",
    "운이 좋은 사람들의 공통적인 심리 습관",
    "인생에서 어떤 일이 반복되는 데에는 이유가 있을까?",
    "우연처럼 보이지만 당신의 선택을 바꾸는 사건들",
    "주변 환경이 바뀌면 인생이 달라지는 심리학적 이유",
    "인생에서 모든 것이 무너진 것처럼 느껴지는 시기의 의미",
    "새로운 시작을 앞둔 사람들이 겪는 심리적 변화",
    "당신이 원하는 미래에 가까워지고 있다는 5가지 행동적 증거",
    "인간이 자신의 가능성을 깨닫는 결정적인 순간",
    "과거의 자신과 완전히 결별하게 되는 순간",
    # 6. 고요함, 정신력, 내면의 중심
    "내면이 단단해진 사람들에게 나타나는 7가지 특징",
    "감정에 휘둘리지 않는 사람들의 사고방식",
    "생각이 멈추고 내면이 고요해지는 순간",
    "타인의 인정이 필요 없어지는 사람들의 심리",
    "정신적으로 강해진 사람에게 나타나는 6가지 변화",
    "아무것도 증명하려 하지 않는 사람들의 공통점",
    "혼자 있어도 불안하지 않은 사람들의 특징",
    "자신의 감정을 객관적으로 바라보는 사람들의 습관",
    "내면의 중심을 잃지 않는 사람들의 5가지 원칙",
    "외부 환경에 흔들리지 않는 정신을 만드는 방법",
]

SAFE_VISUAL_MOODS = {
    "night_city": ["night city skyline lights", "rainy neon street night", "car lights bokeh night"],
    "silhouette_walk": ["silhouette walking sunset", "man standing cliff", "lonely street night"],
    "cosmos_galaxy": ["milky way night sky", "deep space nebula", "aurora borealis night"],
    "golden_light": ["sunlight rays forest", "golden dust particles", "sunrise mountain peak"],
    "ocean_waves": ["dark ocean waves", "calm sea sunset reflection", "underwater light rays"],
    "time_clock": ["hourglass sand", "antique clock gears", "pocket watch dark"],
    "candle_fire": ["bonfire sparks night", "sparks fire night", "incense smoke dark"],
    "rain_window": ["raindrops window night", "rain puddle reflection", "lightning storm clouds"],
    "statue_art": ["marble sculpture museum", "chess board dark", "ancient temple pillars"],
    "mind_eye": ["human eye iris", "light prism dark", "abstract light waves"],
    "luxury_gold": ["gold particles abstract", "sparkling bokeh gold", "modern glass architecture"],
    "misty_forest": ["misty pine forest", "waterfall mist", "autumn forest path"],
    "book_study": ["old library books", "writing pen notebook", "coffee steam morning"],
    "future_tech": ["digital network abstract", "futuristic tunnel light", "earth globe space"],
    "mirror_shadow": ["person looking mirror", "spiral staircase architecture", "dark corridor light"],
}

ELEVENLABS_VOICES = [
    ("Brian", "nPczCjzI2devNBz1zQrb"),
    ("Adam", "pNInz6obpgDQGcFmaJgB"),
    ("Daniel", "onwK4e9ZLuTAKqWW03F9"),
    ("Sarah", "EXAVITQu4vr4xnSDxMaL"),
    ("Charlotte", "XB0fDUnXU5powFXDhCwa"),
]

EDGE_BACKUP_VOICES = [
    "ko-KR-HyunsuMultilingualNeural",
    "ko-KR-InJoonNeural",
    "ko-KR-SunHiNeural",
]


def generate_script():
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("keys.txt 파일에 GEMINI_API_KEY를 넣어주세요.")
    client = genai.Client(api_key=api_key)
    topic = random.choice(ARCHIVE_TOPICS)
    mood_keys = ", ".join(SAFE_VISUAL_MOODS.keys())

    prompt = f"""
    너는 '무의식, 뇌과학, 인생의 전환점, 운의 원리'를 깊이 있고 차분하게 전하는 대한민국 최고 퀄리티 쇼츠 내레이터야.
    오늘의 주제: "{topic}"

    [말투 & 45초 황금 리듬 규칙 — 매우 중요!]
    - 주제에 '5가지/6가지/7가지'라고 적혀 있어도, 쇼츠(45초)에서는 핵심 4가지만 압축해서 깊이 있게 다뤄줘.
    - 첫 2초(segment 0)에서 뜸 들이지 말고 15~22자 이내로 핵심 훅을 바로 던지고 즉시 본론으로 들어가야 해.
    - 1~4번 항목(segment 1~4)은 반드시 [핵심 내용 1문장 + 왜 그런지/인생 통찰 1문장]으로 구성해서 공백 포함 45~58자로 묵직하게 써줘.
    - AI 성우가 사람처럼 읽도록 매 문장 끝을 "~습니다"로 도배하지 말고 "~하죠.", "~거든요.", "~입니다.", "~일지도 모릅니다."를 자연스럽게 섞어줘.
    - 전체 영상 길이가 약 42~48초(절대 55초 초과 금지)가 되도록 리듬을 맞춰줘.

    [필수 구조: 정확히 6개 segment]
    - segment 0 (초반 2.5초 훅): 공백 포함 15~22자
    - segment 1 (첫 번째): "첫 번째, ..." 로 시작하는 공백 포함 45~58자 (2문장)
    - segment 2 (두 번째): "두 번째, ..." 로 시작하는 공백 포함 45~58자 (2문장)
    - segment 3 (세 번째): "세 번째, ..." 로 시작하는 공백 포함 45~58자 (2문장)
    - segment 4 (네 번째): "네 번째, ..." 로 시작하는 공백 포함 45~58자 (2문장)
    - segment 5 (마무리 & 저장 유도): 공백 포함 18~26자 여운 한 줄 (예: "지금 이 변화가 시작됐다면, 영상을 저장해 두고 지켜보세요.")

    [화면 구성 규칙]
    - visual_mood: 반드시 [{mood_keys}] 중에서 고르되, 6개 segment가 전부 서로 다른 값을 가지도록 배치해줘.
    - image_prompt: 각 segment 내용과 어울리는 어둡고 몽환적인 다크 시네마틱 아트워크 영어 프롬프트 (예: "dark surreal minimalist art of glowing golden neural pathways inside a human silhouette, deep shadows, cinematic moody lighting, vertical 9:16, no text").

    [추가 필드]
    - top_title_1, top_title_2: 상단 2줄 제목. 각 공백 포함 6~10자 이내.
    - highlight_word: 각 segment의 narration 안에 실제로 똑같이 들어있는 핵심 단어 1개 (2~6자).
    - title: 유튜브 제목 (#Shorts 포함 45자 이내).
    - description: 차분한 요약 + 해시태그 (#쇼츠 #무의식 #심리학 #뇌과학 #인생조언 #Shorts).
    """

    attempts = [
        ("models", "gemini-3.5-flash-lite", 5),
        ("interactions", "gemini-3.8-flash", 8),
        ("interactions", "gemini-3.5-flash-lite", 8),
        ("interactions", "gemini-4-hydrogen", 12),
        ("models", "gemini-3.5-flash-lite", 15),
    ]
    last_err = None
    for api_mode, model_name, wait_sec in attempts:
        try:
            print(f"제미나이 대본 생성 시도: {model_name} ({api_mode})")
            if api_mode == "interactions":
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
            else:
                res = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config={
                        "response_mime_type": "application/json",
                        "response_schema": MinimalArchivePlan.model_json_schema(),
                    },
                )
                return json.loads(res.text.strip())
        except Exception as e:
            last_err = e
            print(f"{model_name} 일시 혼잡/오류 -> {wait_sec}초 후 재시도: {e}")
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


def generate_dark_ai_image(prompt_en, idx):
    acc_id = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if not acc_id or not token:
        return None

    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    full_prompt = f"{prompt_en[:280]}, dark moody cinematic artwork, deep shadows, subtle golden rim light, no text"
    models = [
        "@cf/black-forest-labs/flux-1-schnell",
        "@cf/bytedance/stable-diffusion-xl-lightning",
    ]
    for model in models:
        url = f"https://api.cloudflare.com/client/v4/accounts/{acc_id}/ai/run/{model}"
        try:
            r = requests.post(url, headers=headers, json={"prompt": full_prompt}, timeout=45)
            if not r.ok:
                print(f"Cloudflare({model}) 응답({r.status_code}): {r.text[:120]}")
                continue
            ctype = r.headers.get("Content-Type", "")
            out_img = f"ai_img_{idx}.png"
            if "application/json" in ctype:
                b64 = r.json().get("result", {}).get("image")
                if not b64:
                    continue
                with open(out_img, "wb") as f:
                    f.write(base64.b64decode(b64))
            else:
                with open(out_img, "wb") as f:
                    f.write(r.content)
            print(f"다크 AI 아트워크 생성 완료 (장면 {idx+1}): {model}")
            return out_img
        except Exception as e:
            print(f"AI 이미지 예외({e})")
    return None


def load_used_clip_ids(path="used_clips.txt"):
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        return [x.strip() for x in f if x.strip()]


def save_used_clip_ids(ids_list, path="used_clips.txt"):
    trimmed = ids_list[-120:]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(trimmed))


def fetch_single_mood_video(mkey, idx, recent_ids, recent_set, used_urls):
    api_key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("keys.txt 파일에 PIXABAY_API_KEY를 넣어주세요.")
    headers = {"User-Agent": "Mozilla/5.0"}

    queries = list(SAFE_VISUAL_MOODS.get(mkey, SAFE_VISUAL_MOODS["night_city"]))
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
    pool = fresh_vert + fresh_land + old_pool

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
            print(f"실사 시네마틱 영상 확보 (장면 {idx+1}): {mkey} [ID:{vid_id}]")
            return fname
        except Exception as e:
            print(f"영상 재시도({e})")
    return None


def prepare_hybrid_visuals(segments):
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
    visuals = []

    for idx, seg in enumerate(segments):
        if idx % 2 == 0:
            ai_img = generate_dark_ai_image(seg["image_prompt"], idx)
            if ai_img:
                visuals.append(("image", ai_img))
                continue

        vid = fetch_single_mood_video(final_moods[idx], idx, recent_ids, recent_set, used_urls)
        if vid:
            visuals.append(("video", vid))
        elif visuals:
            visuals.append(visuals[-1])
        else:
            raise RuntimeError("영상/이미지 소스를 가져오지 못했습니다. API 키를 확인하세요.")

    save_used_clip_ids(recent_ids)
    return visuals


def get_duration(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", path],
        text=True,
    ).strip()
    return float(out)


def tts_elevenlabs(speech, out_mp3, voice_id):
    api_key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    if not api_key:
        return False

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

    for vid in [voice_id, "nPczCjzI2devNBz1zQrb"]:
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


async def generate_human_voice(narration, idx, el_voice_name, el_voice_id, backup_voice, is_last=False):
    raw_mp3 = f"voice_raw_{idx}.mp3"
    clean_wav = f"voice_{idx}.wav"
    speech = narration.replace("*", "").strip()

    used_el = tts_elevenlabs(speech, raw_mp3, el_voice_id)
    if used_el:
        print(f"음성 {idx+1}: ElevenLabs ({el_voice_name}) 적용")
    else:
        print(f"음성 {idx+1}: 백업 원음 성우 ({backup_voice}) 적용")
        try:
            await edge_tts.Communicate(speech, voice=backup_voice, rate="+8%").save(raw_mp3)
        except Exception:
            await edge_tts.Communicate(speech, voice="ko-KR-InJoonNeural", rate="+8%").save(raw_mp3)

    trimmed_wav = f"voice_trim_{idx}.wav"
    subprocess.run([
        "ffmpeg", "-y", "-i", raw_mp3,
        "-af", "silenceremove=start_periods=1:start_silence=0.02:start_threshold=-46dB,areverse,silenceremove=start_periods=1:start_silence=0.07:start_threshold=-46dB,areverse,aresample=44100",
        "-ac", "2", trimmed_wav
    ], check=True)

    raw_dur = get_duration(trimmed_wav)
    pause = 0.70 if is_last else 0.30
    snapped_dur = round(math.ceil((raw_dur + pause) * 10) / 10.0, 1)

    subprocess.run([
        "ffmpeg", "-y", "-i", trimmed_wav,
        "-af", f"apad,atrim=0:{snapped_dur:.1f}",
        "-ar", "44100", "-ac", "2", clean_wav
    ], check=True)
    return clean_wav, snapped_dur


def render_visual_clip(vtype, path, dur, fade_overlap, idx, is_last=False):
    out_mp4 = f"scene_{idx}.mp4"
    render_len = dur if is_last else round(dur + fade_overlap, 1)

    if vtype == "image":
        frames = int(round(render_len * 30))
        vf = (
            "scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,"
            "crop=1080:1920,"
            f"zoompan=z='min(zoom+0.0008,1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30,"
            "eq=contrast=1.08:saturation=0.92:brightness=-0.03,"
            "drawbox=x=0:y=0:w=1080:h=380:color=black@0.48:t=fill,"
            "drawbox=x=0:y=380:w=1080:h=120:color=black@0.22:t=fill,"
            "vignette=PI/7,setsar=1,settb=1/30000"
        )
        subprocess.run([
            "ffmpeg", "-y", "-i", path,
            "-t", f"{render_len:.1f}", "-vf", vf, "-an",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-video_track_timescale", "30000",
            out_mp4,
        ], check=True)
        return out_mp4

    src_dur = get_duration(path)
    vf = (
        "scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,"
        "crop=1080:1920,setsar=1,fps=30,"
        "eq=contrast=1.08:saturation=0.92:brightness=-0.03,"
        "drawbox=x=0:y=0:w=1080:h=380:color=black@0.48:t=fill,"
        "drawbox=x=0:y=380:w=1080:h=120:color=black@0.22:t=fill,"
        "vignette=PI/7,settb=1/30000"
    )
    if src_dur > render_len + 1.5:
        ss = round((idx * 2.3) % max(0.3, src_dur - render_len - 0.5), 2)
        cmd = [
            "ffmpeg", "-y", "-ss", f"{ss:.2f}", "-i", path,
            "-t", f"{render_len:.1f}", "-vf", vf, "-an",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-video_track_timescale", "30000",
            out_mp4,
        ]
    else:
        cmd = [
            "ffmpeg", "-y", "-stream_loop", "-1", "-i", path,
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
        pause = 0.70 if idx == len(seg_data) - 1 else 0.30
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
                "tags": ["Shorts", "쇼츠", "무의식", "심리학", "뇌과학", "인생조언"],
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

    el_voice_name, el_voice_id = random.choice(ELEVENLABS_VOICES)
    backup_voice = random.choice(EDGE_BACKUP_VOICES)
    print(f"선택된 이번 영상 성우: {el_voice_name} (백업: {backup_voice})")

    print("1. 60개 아카이브 대본 생성 중...")
    plan = generate_script()
    print("제목:", plan["title"])

    visuals = prepare_hybrid_visuals(plan["segments"])

    scene_videos, durations, voice_files, seg_data = [], [], [], []
    total_segs = len(plan["segments"])
    for idx, seg in enumerate(plan["segments"]):
        is_last = (idx == total_segs - 1)
        vp, dur = asyncio.run(
            generate_human_voice(seg["narration"], idx, el_voice_name, el_voice_id, backup_voice, is_last=is_last)
        )
        vtype, vpath = visuals[idx]
        sv = render_visual_clip(vtype, vpath, dur, FADE_SEC, idx, is_last=is_last)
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
