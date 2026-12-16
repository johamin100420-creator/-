import asyncio, base64, glob, json, math, os, random, shutil, struct, subprocess, sys, time, wave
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
    image_prompt: str
    clip_file: str


class LongformPlan(BaseModel):
    title: str
    description: str
    intro_title: str
    segments: list[Segment]


LONGFORM_TOPICS = [
    "아무도 너를 구하러 오지 않는다. 결국 혼자 일어서야 하는 이유",
    "네가 무너져도 세상은 단 1초도 멈추지 않고 계속 돌아간다",
    "인생에서 완벽히 혼자가 되었을 때만 들리는 진짜 내면의 목소리",
    "누군가의 위로와 구원을 기다리는 순간, 너는 이미 약해지고 있다",
    "바닥까지 떨어져 아무것도 남지 않았을 때 비로소 시작되는 각성",
    "조용히 입을 다물고 혼자 버텨낸 시간만이 끝내 너를 배신하지 않는다",
    "착하고 만만하게 살수록 가장 먼저 이용당하고 버려지는 차가운 현실",
    "결국 마지막 순간에 나를 지켜줄 수 있는 건 오직 나 자신뿐이다",
    "남들 시선에 맞춰 사느라 내 진짜 인생을 버리고 있던 시간들",
    "아무도 봐주지 않는 고독한 밤을 견뎌낸 사람만 살아남는다",
    "모든 기대를 내려놓고 홀로 섰을 때, 비로소 아무것도 두렵지 않아진다",
    "기댈 곳 하나 없는 절대 고독 속에서 깨어나는 인간의 진짜 힘",
]

FREE_LONG_VOICE = "ko-KR-HyunsuMultilingualNeural"
FREE_LONG_BACKUP = "ko-KR-InJoonNeural"


def pick_next_topic():
    run_num = os.environ.get("GITHUB_RUN_NUMBER", "").strip()
    n = len(LONGFORM_TOPICS)
    if run_num.isdigit():
        idx_global = int(run_num)
        cycle = idx_global // n
        pos = idx_global % n
        order = list(range(n))
        random.Random(7070 + cycle).shuffle(order)
        return LONGFORM_TOPICS[order[pos]]

    used = []
    if os.path.exists("used_long_topics.txt"):
        with open("used_long_topics.txt", "r", encoding="utf-8") as f:
            used = [x.strip() for x in f if x.strip()]
    avail = [t for t in LONGFORM_TOPICS if t not in used]
    if not avail:
        used = []
        avail = list(LONGFORM_TOPICS)
    chosen = random.choice(avail)
    used.append(chosen)
    with open("used_long_topics.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(used))
    return chosen


def find_long_clips():
    exts = (".mp4", ".mov", ".mkv", ".webm", ".png", ".jpg", ".jpeg")
    found = []
    if os.path.isdir("long_clips"):
        for root, _, files in os.walk("long_clips"):
            for name in sorted(files):
                if name.lower().endswith(exts):
                    found.append(os.path.join(root, name).replace("\\", "/"))
    return found


def generate_long_script(topic, available_clips):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("keys.txt 파일에 GEMINI_API_KEY를 넣어주세요.")
    client = genai.Client(api_key=api_key)

    clip_guide = "\n".join(f"- {c}" for c in available_clips) if available_clips else "(없음 - 모두 빈 문자열로 둘 것)"

    prompt = f"""
    너는 '아무도 너를 구하러 오지 않는다' 같은 차갑고 고독한 현실 독백을 4~5분짜리 깊은 다큐멘터리 에세이로 쓰는 대한민국 1티어 작가야.
    오늘의 주제: "{topic}"

    [말투 & 4~5분 몰입 규칙 — 매우 중요!]
    - 뻔한 자기계발 강사 훈계("오늘부터 실천하세요", "성공 습관을 만드세요") 절대 금지!
    - 새벽 빗소리 속에 홀로 읊조리는 영화 독백처럼, 차갑지만 심장을 파고드는 묵직한 현실 통찰로 써줘.
    - 같은 말을 반복해서 분량만 늘리지 말고, [1부: 우리가 타인에게 기대다 무너지는 착각 → 2부: 세상의 냉혹한 무관심 → 3부: 고독을 받아들이는 침묵의 전환점 → 4부: 오직 나 자신만으로 일어서기] 로 깊이를 쌓아가며 전개해줘.
    - 총 분량은 공백 포함 약 1,450~1,700자 (약 4분 20초~5분 분량) 가 되어야 해.

    [필수 구조: 정확히 12개 segment]
    - segment 0 (오프닝 독백): 공백 포함 80~110자 (서늘하게 시선을 잡는 도입)
    - segment 1 ~ 10 (본문 전개 10개): 각 segment마다 공백 포함 120~150자 (차분하고 묵직한 2~3문장)
    - segment 11 (엔딩 여운): 공백 포함 90~120자 (끝나고도 오랫동안 머리에 남는 묵직한 마무리)

    [화면 매칭 규칙]
    - 아래 보유 가로 영상 목록 중 내용에 어울리는 게 있으면 clip_file에 적고, 없으면 빈 문자열("")로 둬. 단, 같은 clip_file은 절대 중복 사용하지 마!
    보유 가로 파일 목록:
    {clip_guide}
    - 모든 segment에는 내용과 딱 맞는 어두운 영화 스틸컷 느낌의 영어 image_prompt를 반드시 적어줘 (검정 바탕에 물건 1개만 두지 말고 비 내리는 골목, 안개 낀 밤바다, 고독한 뒷모습 등 꽉 찬 배경 묘사).

    [추가 필드]
    - intro_title: 영상 시작 3.5초 동안 화면 중앙에 뜰 묵직한 제목 (공백 포함 10~22자).
    - highlight_word: 각 segment의 narration 안에 실제로 똑같이 들어있는 핵심 단어 1개 (2~6자).
    - title: 유튜브 제목 (45자 이내, #Shorts 절대 넣지 말 것).
    - description: 묵직한 영상 소개 + 챕터 느낌 요약 + 해시태그 (#다크동기부여 #고독 #인생독백 #멘탈 #자기성찰).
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
            print(f"제미나이 롱폼 대본 생성 시도: {model_name} ({api_mode})")
            if api_mode == "interactions":
                res = client.interactions.create(
                    model=model_name,
                    input=prompt,
                    response_format={
                        "type": "text",
                        "mime_type": "application/json",
                        "schema": LongformPlan.model_json_schema(),
                    },
                )
                return json.loads(res.output_text)
            else:
                res = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config={
                        "response_mime_type": "application/json",
                        "response_schema": LongformPlan.model_json_schema(),
                    },
                )
                return json.loads(res.text.strip())
        except Exception as e:
            last_err = e
            print(f"{model_name} 일시 혼잡/오류 -> {wait_sec}초 후 재시도: {e}")
            time.sleep(wait_sec)
    raise last_err


def generate_dark_ai_image(prompt_en, idx):
    acc_id = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if not acc_id or not token:
        return None

    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    full_prompt = (
        f"{prompt_en[:280]}, wide horizontal cinema shot 16:9, atmospheric full frame dark movie scene, "
        "rich detailed environment, dramatic moody volumetric lighting, deep shadows, photorealistic film still, no text"
    )
    for model in ["@cf/black-forest-labs/flux-1-schnell", "@cf/bytedance/stable-diffusion-xl-lightning"]:
        url = f"https://api.cloudflare.com/client/v4/accounts/{acc_id}/ai/run/{model}"
        try:
            r = requests.post(url, headers=headers, json={"prompt": full_prompt}, timeout=50)
            if not r.ok:
                print(f"Cloudflare({model}) 응답({r.status_code})")
                continue
            ctype = r.headers.get("Content-Type", "")
            out_img = f"long_ai_{idx}.png"
            if "application/json" in ctype:
                b64 = r.json().get("result", {}).get("image")
                if not b64:
                    continue
                with open(out_img, "wb") as f:
                    f.write(base64.b64decode(b64))
            else:
                with open(out_img, "wb") as f:
                    f.write(r.content)
            print(f"장면 {idx+1} 다크 AI 아트 완료 ({model})")
            return out_img
        except Exception as e:
            print(f"AI 이미지 예외({e})")
    return None


def resolve_long_visuals(segments, local_clips):
    valid_map = {c: c for c in local_clips}
    base_map = {os.path.basename(c): c for c in local_clips}
    used = set()
    visuals = []

    for idx, seg in enumerate(segments):
        cand = (seg.get("clip_file") or "").strip().replace("\\", "/")
        picked = valid_map.get(cand) or base_map.get(os.path.basename(cand))
        if picked and picked not in used:
            used.add(picked)
            vtype = "image" if picked.lower().endswith((".png", ".jpg", ".jpeg")) else "video"
            visuals.append((vtype, picked))
            print(f"장면 {idx+1} 보유 가로 소스 사용: {picked}")
            continue

        # 미사용 보유 클립이 남았으면 우선 사용, 다 썼으면 AI 그림 생성
        unused_local = [c for c in local_clips if c not in used]
        if unused_local and (idx % 2 == 0 or not os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()):
            picked = unused_local[0]
            used.add(picked)
            vtype = "image" if picked.lower().endswith((".png", ".jpg", ".jpeg")) else "video"
            visuals.append((vtype, picked))
            print(f"장면 {idx+1} 보유 가로 소스 사용: {picked}")
            continue

        ai_img = generate_dark_ai_image(seg["image_prompt"], idx)
        if ai_img:
            visuals.append(("image", ai_img))
        elif local_clips:
            picked = local_clips[idx % len(local_clips)]
            vtype = "image" if picked.lower().endswith((".png", ".jpg", ".jpeg")) else "video"
            visuals.append((vtype, picked))
        else:
            raise RuntimeError("long_clips 폴더에 영상을 넣거나 Cloudflare 키를 설정해 주세요.")
    return visuals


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


def create_cinematic_sfx():
    sr = 44100
    boom_dur = 1.6
    boom_samples = []
    phase = 0.0
    for i in range(int(sr * boom_dur)):
        t = i / sr
        freq = 34.0 + 50.0 * math.exp(-t * 5.8)
        phase += 2.0 * math.pi * freq / sr
        w = 0.72 * math.sin(phase) + 0.24 * math.sin(2.0 * phase) + 0.10 * math.sin(3.0 * phase)
        env = min(1.0, t / 0.02) * math.exp(-t * 2.3)
        boom_samples.append(int(max(-32767, min(32767, w * env * 28000))))
    with wave.open("sfx_boom_raw.wav", "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr)
        wf.writeframes(struct.pack(f"<{len(boom_samples)}h", *boom_samples))
    subprocess.run(["ffmpeg", "-y", "-i", "sfx_boom_raw.wav", "-af", "lowpass=f=230", "-ar", "44100", "-ac", "1", "sfx_boom.wav"], check=True)

    whoosh_dur = 1.0
    n_w = int(sr * whoosh_dur)
    state = 0.0
    raw_noise = []
    for _ in range(n_w):
        state = state * 0.965 + random.uniform(-1.0, 1.0) * 0.14
        raw_noise.append(state)
    peak = max(1e-6, max(abs(x) for x in raw_noise))
    whoosh_samples = [
        int(max(-32767, min(32767, (x / peak) * (math.sin(math.pi * (i / n_w)) ** 2.4) * 24000)))
        for i, x in enumerate(raw_noise)
    ]
    with wave.open("sfx_whoosh_raw.wav", "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr)
        wf.writeframes(struct.pack(f"<{len(whoosh_samples)}h", *whoosh_samples))
    subprocess.run(["ffmpeg", "-y", "-i", "sfx_whoosh_raw.wav", "-af", "highpass=f=55,lowpass=f=450,volume=1.5", "-ar", "44100", "-ac", "1", "sfx_whoosh.wav"], check=True)
    return "sfx_boom.wav", "sfx_whoosh.wav"


def build_sfx_track(durations, boom_wav, whoosh_wav, out_wav="sfx_track.wav"):
    sr = 44100
    total_dur = round(sum(durations), 1)
    total_samples = int(round(total_dur * sr))
    buf = [0.0] * total_samples

    def load_mono(path):
        with wave.open(path, "rb") as wf:
            frames = wf.readframes(wf.getnframes())
            return list(struct.unpack(f"<{len(frames)//2}h", frames))

    def place(samples, start_sec, gain):
        start_idx = max(0, int(round(start_sec * sr)))
        for i, s in enumerate(samples):
            pos = start_idx + i
            if pos >= total_samples:
                break
            buf[pos] += s * gain

    boom_pcm = load_mono(boom_wav)
    whoosh_pcm = load_mono(whoosh_wav)

    place(boom_pcm, 0.0, 0.72)
    if len(durations) >= 7:
        place(boom_pcm, sum(durations[:6]), 0.58)
    if len(durations) >= 10:
        place(boom_pcm, sum(durations[:9]), 0.58)

    cum = 0.0
    for i in range(1, len(durations)):
        cum = round(cum + durations[i - 1], 1)
        place(whoosh_pcm, max(0.0, cum - 0.5), 0.45)

    pcm_out = [int(max(-32767, min(32767, x))) for x in buf]
    with wave.open(out_wav, "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr)
        wf.writeframes(struct.pack(f"<{len(pcm_out)}h", *pcm_out))
    return out_wav


def get_duration(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", path],
        text=True,
    ).strip()
    return float(out)


async def generate_free_voice(narration, idx, is_last=False):
    raw_mp3 = f"l_voice_raw_{idx}.mp3"
    clean_wav = f"l_voice_{idx}.wav"
    speech = narration.replace("*", "").strip()

    try:
        await edge_tts.Communicate(speech, voice=FREE_LONG_VOICE, rate="+2%").save(raw_mp3)
    except Exception:
        await edge_tts.Communicate(speech, voice=FREE_LONG_BACKUP, rate="+2%").save(raw_mp3)

    trimmed_wav = f"l_voice_trim_{idx}.wav"
    subprocess.run([
        "ffmpeg", "-y", "-i", raw_mp3,
        "-af", "silenceremove=start_periods=1:start_silence=0.03:start_threshold=-46dB,areverse,silenceremove=start_periods=1:start_silence=0.08:start_threshold=-46dB,areverse,aresample=44100",
        "-ac", "2", trimmed_wav
    ], check=True)

    raw_dur = get_duration(trimmed_wav)
    pause = 2.4 if is_last else 1.1
    snapped_dur = round(math.ceil((raw_dur + pause) * 10) / 10.0, 1)

    subprocess.run([
        "ffmpeg", "-y", "-i", trimmed_wav,
        "-af", f"apad,atrim=0:{snapped_dur:.1f}",
        "-ar", "44100", "-ac", "2", clean_wav
    ], check=True)
    print(f"음성 {idx+1} 완료 ({snapped_dur}초)")
    return clean_wav, snapped_dur


def render_long_clip(vtype, path, dur, idx):
    out_mp4 = f"l_scene_{idx}.mp4"
    fade_d = 0.35
    fade_out_st = max(0.2, round(dur - fade_d, 2))

    if vtype == "image":
        frames = int(round(dur * 24))
        if idx % 2 == 0:
            zp = f"zoompan=z='min(zoom+0.0004,1.15)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1920x1080:fps=24"
        else:
            zp = f"zoompan=z='if(lte(on,1),1.15,max(1.00,zoom-0.0004))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1920x1080:fps=24"
        vf = (
            "scale=1024:576:force_original_aspect_ratio=increase,crop=1024:576,"
            f"{zp},eq=contrast=1.08:saturation=0.90:brightness=-0.04,vignette=PI/6,"
            f"fade=t=in:st=0:d={fade_d},fade=t=out:st={fade_out_st:.2f}:d={fade_d},"
            "format=yuv420p,setsar=1"
        )
        subprocess.run([
            "ffmpeg", "-y", "-i", path, "-t", f"{dur:.1f}", "-vf", vf, "-an",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", out_mp4
        ], check=True)
        return out_mp4

    src_dur = get_duration(path)
    vf = (
        "scale=1920:1080:force_original_aspect_ratio=increase:flags=lanczos,"
        "crop=1920:1080,setsar=1,fps=24,"
        "eq=contrast=1.08:saturation=0.90:brightness=-0.04,vignette=PI/6,"
        f"fade=t=in:st=0:d={fade_d},fade=t=out:st={fade_out_st:.2f}:d={fade_d},"
        "format=yuv420p"
    )
    if src_dur > dur + 1.0:
        ss = round(random.uniform(0.0, max(0.1, src_dur - dur - 0.3)), 2)
        cmd = [
            "ffmpeg", "-y", "-ss", f"{ss:.2f}", "-i", path, "-t", f"{dur:.1f}", "-vf", vf, "-an",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", out_mp4
        ]
    else:
        cmd = [
            "ffmpeg", "-y", "-stream_loop", "-1", "-i", path, "-t", f"{dur:.1f}", "-vf", vf, "-an",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", out_mp4
        ]
    subprocess.run(cmd, check=True)
    return out_mp4


def prepare_ambient_bgm():
    audio_exts = (".mp3", ".wav", ".m4a", ".aac", ".ogg")
    ignore = {"bgm_raw.mp3", "bgm_pad.wav", "bgm_final.wav", "l_voice_full.wav", "sfx_boom.wav", "sfx_whoosh.wav", "sfx_track.wav"}
    user_bgms = []

    for p in sorted(glob.glob("bgm*")):
        if os.path.isdir(p):
            for root, _, files in os.walk(p):
                for name in sorted(files):
                    if name.lower().endswith(audio_exts) and name not in ignore:
                        full = os.path.join(root, name)
                        if full not in user_bgms:
                            user_bgms.append(full)
        elif os.path.isfile(p) and p.lower().endswith(audio_exts) and os.path.basename(p) not in ignore:
            if p not in user_bgms:
                user_bgms.append(p)

    if user_bgms:
        chosen = random.choice(user_bgms)
        print(f"무료 BGM 적용: {chosen}")
        subprocess.run(["ffmpeg", "-y", "-i", chosen, "-ar", "44100", "-ac", "2", "bgm_final.wav"], check=True)
        return "bgm_final.wav"

    print("⚠️ BGM 파일이 없어 기본 저음 패드를 생성합니다.")
    sr = 44100
    chords = [
        [220.0, 261.63, 329.63, 392.0],
        [174.61, 220.0, 261.63, 329.63],
        [130.81, 196.0, 246.94, 329.63],
        [196.0, 246.94, 293.66, 329.63],
    ]
    samples = []
    chord_sec = 4.0
    total_s = len(chords) * chord_sec
    for i in range(int(sr * total_s)):
        t = i / sr
        c_idx = int(t // chord_sec) % len(chords)
        ct = t % chord_sec
        env = math.sin(min(1.0, ct / 0.8) * math.pi / 2) * math.sin(min(1.0, (chord_sec - ct) / 0.8) * math.pi / 2)
        val = sum(math.sin(2 * math.pi * f * t) for f in chords[c_idx]) / 4.0
        samples.append(val * 0.45 * env)

    with wave.open("bgm_pad.wav", "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr)
        wf.writeframes(b"".join(struct.pack("<h", max(-32767, min(32767, int(s * 32767)))) for s in samples))
    subprocess.run(["ffmpeg", "-y", "-i", "bgm_pad.wav", "-af", "lowpass=f=550", "-ar", "44100", "-ac", "2", "bgm_final.wav"], check=True)
    return "bgm_final.wav"


def cs_to_ass(cs):
    return f"{cs // 360000}:{(cs % 360000) // 6000:02d}:{(cs % 6000) // 100:02d}.{cs % 100:02d}"


def split_clean_phrases(text, max_chars=24):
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
        if merged and len(ch.replace(",", "").replace(".", "")) <= 3:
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


def create_longform_ass(intro_title, seg_data, font_name, ass_path="long_subs.ass"):
    it = intro_title.replace("{", "").replace("}", "").strip()
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: IntroTitle,{font_name},68,&H00FFFFFF,&H000000FF,&H00000000,&H90000000,-1,0,0,0,100,100,2,0,1,4,2,5,120,120,40,1
Style: CleanSub,{font_name},54,&H00FFFFFF,&H000000FF,&H00000000,&H90000000,-1,0,0,0,100,100,1,0,1,3,2,2,140,140,75,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [
        header,
        f"Dialogue: 1,0:00:00.20,0:00:03.70,IntroTitle,,0,0,0,,{{\\fad(500,600)\\c&HFFFFFF&}}{it}\n",
    ]

    cur_sec = 0.0
    prev_end_cs = 0
    for idx, (text, hw, dur) in enumerate(seg_data):
        pause = 2.4 if idx == len(seg_data) - 1 else 1.1
        speak_dur = max(1.0, dur - pause)
        chunks = split_clean_phrases(text, max_chars=24)
        weights = [max(1, len(c.replace(" ", ""))) for c in chunks]
        total_w = sum(weights)

        seg_start_cs = int(round(cur_sec * 100))
        seg_end_cs = int(round((cur_sec + speak_dur) * 100))
        t_ptr = cur_sec

        for ic, (c, w) in enumerate(zip(chunks, weights)):
            cd = speak_dur * (w / total_w)
            s_cs = max(prev_end_cs + 3, int(round(t_ptr * 100)) if ic > 0 else seg_start_cs)
            e_cs = min(seg_end_cs - 2, max(s_cs + 20, int(round((t_ptr + cd) * 100)) - 3))
            if s_cs >= e_cs:
                e_cs = s_cs + 20
            styled = highlight_rich_gold(c, hw)
            lines.append(f"Dialogue: 0,{cs_to_ass(s_cs)},{cs_to_ass(e_cs)},CleanSub,,0,0,0,,{{\\fad(100,80)}}{styled}\n")
            prev_end_cs = e_cs
            t_ptr += cd
        cur_sec += dur

    with open(ass_path, "w", encoding="utf-8") as f:
        f.writelines(lines)


def build_final_longform(scene_videos, durations, voice_files, bgm_path, sfx_track_path, ass_path="long_subs.ass", out="final_longform.mp4"):
    total_dur = round(sum(durations), 1)
    with open("concat_list.txt", "w", encoding="utf-8") as f:
        for sv in scene_videos:
            f.write(f"file '{os.path.abspath(sv)}'\n")

    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "concat_list.txt", "-c", "copy", "l_video_merged.mp4"], check=True)

    a_inputs = [x for vf in voice_files for x in ("-i", vf)]
    n = len(voice_files)
    subprocess.run([
        "ffmpeg", "-y", *a_inputs,
        "-filter_complex", "".join(f"[{i}:a]" for i in range(n)) + f"concat=n={n}:v=0:a=1[aout]",
        "-map", "[aout]", "-ar", "44100", "-ac", "2", "l_voice_full.wav",
    ], check=True)

    fade_start = max(1.0, total_dur - 2.5)
    subprocess.run([
        "ffmpeg", "-y",
        "-i", "l_video_merged.mp4",
        "-i", "l_voice_full.wav",
        "-stream_loop", "-1", "-i", bgm_path,
        "-i", sfx_track_path,
        "-filter_complex",
        f"[0:v]subtitles=filename={ass_path}:fontsdir=.[vout];"
        "[1:a]aresample=44100,aformat=channel_layouts=stereo,volume=1.40[voice];"
        "[2:a]aresample=44100,aformat=channel_layouts=stereo,volume=0.22[bgm];"
        "[3:a]aresample=44100,aformat=channel_layouts=stereo,volume=1.05[sfx];"
        f"[voice][bgm][sfx]amix=inputs=3:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.95,afade=t=out:st={fade_start:.2f}:d=2.5[aout]",
        "-map", "[vout]", "-map", "[aout]",
        "-t", f"{total_dur:.1f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
        "-c:a", "aac", "-b:a", "192k", "-pix_fmt", "yuv420p",
        out,
    ], check=True)


def upload_yt(video_path, title, description):
    rt = os.environ.get("YOUTUBE_REFRESH_TOKEN", "").strip()
    cid = os.environ.get("YOUTUBE_CLIENT_ID", "").strip()
    cs = os.environ.get("YOUTUBE_CLIENT_SECRET", "").strip()
    if not rt or not cid or not cs:
        print("유튜브 키가 비어 있어 final_longform.mp4 저장만 완료합니다.")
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
                "tags": ["다크동기부여", "인생독백", "멘탈관리", "고독", "심야라디오", "자기성찰"],
                "categoryId": "22",
            },
            "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False},
        },
        media_body=MediaFileUpload(video_path, chunksize=-1, resumable=True),
    )
    print("롱폼 유튜브 비공개 업로드 완료! Video ID:", req.execute()["id"])


if __name__ == "__main__":
    load_keys_file("keys.txt")
    print("0. 폰트, BGM & 시네마틱 효과음 준비 중...")
    font_name = load_clean_font()
    bgm_path = prepare_ambient_bgm()
    boom_wav, whoosh_wav = create_cinematic_sfx()

    topic = pick_next_topic()
    print(f"1. 이번 롱폼 주제: {topic}")
    local_clips = find_long_clips()
    print(f"보유 가로 영상/이미지: {len(local_clips)}개")

    plan = generate_long_script(topic, local_clips)
    print("제목:", plan["title"])

    visuals = resolve_long_visuals(plan["segments"], local_clips)

    scene_videos, durations, voice_files, seg_data = [], [], [], []
    total_segs = len(plan["segments"])
    for idx, seg in enumerate(plan["segments"]):
        is_last = (idx == total_segs - 1)
        vp, dur = asyncio.run(generate_free_voice(seg["narration"], idx, is_last=is_last))
        vtype, vpath = visuals[idx]
        sv = render_long_clip(vtype, vpath, dur, idx)
        scene_videos.append(sv)
        durations.append(dur)
        voice_files.append(vp)
        seg_data.append((seg["narration"], seg["highlight_word"], dur))

    sfx_track_path = build_sfx_track(durations, boom_wav, whoosh_wav)
    total_dur = round(sum(durations), 1)
    print(f"2. 16:9 롱폼 자막 생성 중 (총 길이 {int(total_dur//60)}분 {int(total_dur%60)}초)...")
    create_longform_ass(plan["intro_title"], seg_data, font_name)

    print("3. 롱폼 최종 렌더링 중...")
    build_final_longform(scene_videos, durations, voice_files, bgm_path, sfx_track_path)

    print("4. 유튜브 업로드 확인 중...")
    try:
        upload_yt("final_longform.mp4", plan["title"], plan["description"])
    except Exception as e:
        print("업로드 건너뜀 (final_longform.mp4 파일은 폴더에 정상 저장됨):", e)
