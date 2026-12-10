import asyncio, glob, json, math, os, random, shutil, struct, subprocess, sys, time, wave, zlib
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
    clip_file: str


class MinimalArchivePlan(BaseModel):
    title: str
    description: str
    top_title_1: str
    top_title_2: str
    segments: list[Segment]


ARCHIVE_TOPICS = [
    # 1. 인간의 의식과 존재
    "우리는 정말 자유의지를 가지고 있을까?",
    "내가 나라는 사실은 어떻게 증명할까?",
    "의식은 뇌가 만들어낸 환상일까?",
    "죽음 이후에도 의식은 존재할까?",
    "아무 생각도 하지 않는 상태는 가능할까?",
    "내가 보는 세상은 실제 세상과 같을까?",
    # 2. 우주와 현실
    "우주 밖에는 무엇이 존재할까?",
    "우주에는 끝이 있을까?",
    "우주는 왜 무(無)가 아니라 존재할까?",
    "시간은 실제로 존재하는 것일까?",
    "우리가 사는 세계가 시뮬레이션이라면?",
    "우주에서 인간은 얼마나 작은 존재일까?",
    "평행우주에는 또 다른 내가 있을까?",
    "우주의 시작 이전에는 무엇이 있었을까?",
    "외계 생명체는 이미 우리를 관찰하고 있을까?",
    "우주는 언젠가 완전히 사라질까?",
    # 3. 인간의 심리와 본질
    "인간은 왜 혼자 있는 것을 두려워할까?",
    "사람은 왜 타인의 시선을 의식할까?",
]

FIXED_EL_VOICE_NAME = "Brian"
FIXED_EL_VOICE_ID = "nPczCjzI2devNBz1zQrb"
FIXED_BACKUP_VOICE = "ko-KR-HyunsuMultilingualNeural"


def pick_next_topic():
    run_num = os.environ.get("GITHUB_RUN_NUMBER", "").strip()
    n = len(ARCHIVE_TOPICS)
    if run_num.isdigit():
        idx_global = int(run_num)
        cycle = idx_global // n
        pos = idx_global % n
        order = list(range(n))
        random.Random(2026 + cycle).shuffle(order)
        return ARCHIVE_TOPICS[order[pos]]

    used = []
    if os.path.exists("used_topics.txt"):
        with open("used_topics.txt", "r", encoding="utf-8") as f:
            used = [x.strip() for x in f if x.strip()]
    avail = [t for t in ARCHIVE_TOPICS if t not in used]
    if not avail:
        used = []
        avail = list(ARCHIVE_TOPICS)
    chosen = random.choice(avail)
    used.append(chosen)
    with open("used_topics.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(used))
    return chosen


def find_local_clips():
    exts = (".mp4", ".mov", ".mkv", ".webm")
    ignore_files = {"video_merged.mp4", "final_shorts.mp4"}
    found = []
    for root, dirs, files in os.walk("."):
        dirs[:] = [d for d in sorted(dirs) if not d.startswith(".") and d != "__pycache__"]
        for name in sorted(files):
            if name.lower().endswith(exts) and name not in ignore_files and not name.startswith(("raw_clip_", "scene_")):
                found.append(os.path.join(root, name).replace("\\", "/"))
    return found


def get_clip_pools(local_clips, seg_count):
    n = len(local_clips)
    run_num = os.environ.get("GITHUB_RUN_NUMBER", "").strip()
    if run_num.isdigit() and n > seg_count:
        r = int(run_num)
        prev_start = ((r - 1) * seg_count) % n
        prev_set = {local_clips[(prev_start + i) % n] for i in range(seg_count)}
        fresh = [c for c in local_clips if c not in prev_set]
        rest = [c for c in local_clips if c in prev_set]
        random.shuffle(fresh)
        random.shuffle(rest)
        return fresh, rest

    used = []
    if os.path.exists("used_clips.txt"):
        with open("used_clips.txt", "r", encoding="utf-8") as f:
            used = [x.strip() for x in f if x.strip()]
    fresh = [c for c in local_clips if c not in used]
    if len(fresh) < seg_count:
        rest = [c for c in local_clips if c in used]
        random.shuffle(fresh)
        random.shuffle(rest)
        return fresh, rest
    random.shuffle(fresh)
    return fresh, [c for c in local_clips if c not in fresh]


def save_used_clips(selected):
    if os.environ.get("GITHUB_RUN_NUMBER", "").strip().isdigit():
        return
    used = []
    if os.path.exists("used_clips.txt"):
        with open("used_clips.txt", "r", encoding="utf-8") as f:
            used = [x.strip() for x in f if x.strip()]
    for s in selected:
        if s not in used:
            used.append(s)
    if len(used) >= len(find_local_clips()):
        used = list(selected)
    with open("used_clips.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(used))


def generate_script(topic, seg_count, candidate_clips):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("keys.txt 파일에 GEMINI_API_KEY를 넣어주세요.")
    client = genai.Client(api_key=api_key)
    clip_list_str = "\n".join(f"- {c}" for c in candidate_clips)

    prompt = f"""
    너는 '인간의 의식, 우주와 현실의 비밀, 철학적 미스터리'를 깊고 소름 돋는 다큐멘터리 스타일로 들려주는 대한민국 최고 퀄리티 쇼츠 내레이터야.
    오늘의 주제: "{topic}"

    [스토리텔링 & 황금 리듬 규칙 — 매우 중요!]
    - 억지로 "첫 번째, 두 번째, 세 번째..." 식으로 번호를 매기지 마! 한 편의 짧은 우주/철학 다큐멘터리처럼 자연스럽게 이야기가 이어져야 해.
    - 첫 2초(segment 0)에서 시청자의 상식을 흔드는 강렬한 질문이나 훅을 던져야 해.
    - 중간 segment들은 [우리가 당연하게 믿던 착각 → 과학/철학이 말하는 충격적 사실이나 가설 → 관점이 뒤집히는 소름 돋는 반전] 순서로 몰입감 있게 풀어줘.
    - AI 성우가 사람처럼 읽도록 매 문장 끝을 "~습니다"로 도배하지 말고 "~일까요.", "~거든요.", "~하죠.", "~일지도 모릅니다."를 자연스럽게 섞어줘.
    - 전체 영상 길이가 약 38~46초(절대 55초 초과 금지)가 되도록 리듬을 맞춰줘.

    [필수 구조: 정확히 {seg_count}개 segment]
    - segment 0 (초반 2.5초 훅): 공백 포함 15~24자 (호기심을 자극하는 짧은 한 문장)
    - 중간 segment들 (1번 ~ {max(1, seg_count - 2)}번): 각 공백 포함 40~56자 (2문장)
    - 마지막 segment (마무리 여운): 공백 포함 18~28자 한 줄 (영상이 끝나고도 곱씹게 되는 여운 있는 질문이나 문장)

    [자막 맞춤 영상 선택 규칙 — 반드시 지킬 것!]
    - 아래 목록 중에서 각 segment의 대사/분위기에 가장 잘 어울리는 영상 파일 경로를 clip_file에 정확히 하나씩 적어줘.
    - 단, 모든 segment의 clip_file은 **절대 중복되면 안 되고 전부 서로 달라야 해!**
    사용 가능한 영상 목록:
    {clip_list_str}

    [추가 필드]
    - top_title_1, top_title_2: 상단 2줄 제목. 각 공백 포함 6~10자 이내. (스크롤 멈출 만큼 궁금하게!)
    - highlight_word: 각 segment의 narration 안에 실제로 똑같이 들어있는 핵심 단어 1개 (2~6자).
    - title: 유튜브 제목 (#Shorts 포함 45자 이내).
    - description: 차분한 요약 + 해시태그 (#쇼츠 #우주 #철학 #의식 #뇌과학 #미스터리 #Shorts).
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


def assign_unique_clips(segments, preferred, rest):
    pool = preferred + rest
    valid_map = {c: c for c in pool}
    base_map = {os.path.basename(c): c for c in pool}
    used = set()
    chosen = []

    for seg in segments:
        cand = (seg.get("clip_file") or "").strip().replace("\\", "/")
        picked = valid_map.get(cand) or base_map.get(os.path.basename(cand))
        if picked and picked not in used:
            used.add(picked)
            chosen.append(picked)
        else:
            chosen.append(None)

    avail = [c for c in pool if c not in used]
    for i, item in enumerate(chosen):
        if item is None:
            if avail:
                p = avail.pop(0)
            else:
                p = pool[i % len(pool)]
            used.add(p)
            chosen[i] = p

    save_used_clips(chosen)
    return chosen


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


def create_top_gradient_png(path="top_grad.png", width=1080, height=560):
    def png_chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    rows = []
    solid_h = 220
    fade_h = height - solid_h
    for y in range(height):
        if y < solid_h:
            alpha = 165
        else:
            t = (y - solid_h) / fade_h
            alpha = int(round(165 * 0.5 * (1.0 + math.cos(math.pi * t))))
        rows.append(b"\x00" + (b"\x00\x00\x00" + bytes([alpha])) * width)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(png_chunk(b"IHDR", ihdr))
        f.write(png_chunk(b"IDAT", zlib.compress(b"".join(rows), level=6)))
        f.write(png_chunk(b"IEND", b""))
    return path


def create_cinematic_sfx():
    sr = 44100

    # 1. 묵직한 다큐 서브 베이스 임팩트 (Boom)
    boom_dur = 1.5
    boom_samples = []
    phase = 0.0
    for i in range(int(sr * boom_dur)):
        t = i / sr
        freq = 36.0 + 52.0 * math.exp(-t * 6.0)
        phase += 2.0 * math.pi * freq / sr
        w = 0.70 * math.sin(phase) + 0.25 * math.sin(2.0 * phase) + 0.12 * math.sin(3.0 * phase)
        env = min(1.0, t / 0.015) * math.exp(-t * 2.5)
        boom_samples.append(int(max(-32767, min(32767, w * env * 29000))))
    with wave.open("sfx_boom_raw.wav", "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr)
        wf.writeframes(struct.pack(f"<{len(boom_samples)}h", *boom_samples))
    subprocess.run(["ffmpeg", "-y", "-i", "sfx_boom_raw.wav", "-af", "lowpass=f=240", "-ar", "44100", "-ac", "1", "sfx_boom.wav"], check=True)

    # 2. 긴장감 올리는 저음 다큐 라이저 (Riser)
    riser_dur = 1.7
    n_r = int(sr * riser_dur)
    riser_samples = []
    state = 0.0
    r_phase = 0.0
    for i in range(n_r):
        t = i / sr
        prog = t / riser_dur
        r_freq = 48.0 + 72.0 * (prog ** 2)
        r_phase += 2.0 * math.pi * r_freq / sr
        state = state * 0.96 + random.uniform(-1.0, 1.0) * 0.15
        val = (0.55 * math.sin(r_phase) + 0.45 * state) * (prog ** 2.6)
        fade_end = 1.0 if prog < 0.94 else max(0.0, (1.0 - prog) / 0.06)
        riser_samples.append(int(max(-32767, min(32767, val * fade_end * 26000))))
    with wave.open("sfx_riser_raw.wav", "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr)
        wf.writeframes(struct.pack(f"<{len(riser_samples)}h", *riser_samples))
    subprocess.run(["ffmpeg", "-y", "-i", "sfx_riser_raw.wav", "-af", "lowpass=f=420,volume=1.3", "-ar", "44100", "-ac", "1", "sfx_riser.wav"], check=True)

    # 3. 부드러운 딥 우쉬 (장면 전환용)
    whoosh_dur = 0.9
    n_w = int(sr * whoosh_dur)
    state = 0.0
    raw_noise = []
    for _ in range(n_w):
        state = state * 0.96 + random.uniform(-1.0, 1.0) * 0.15
        raw_noise.append(state)
    peak = max(1e-6, max(abs(x) for x in raw_noise))
    whoosh_samples = [
        int(max(-32767, min(32767, (x / peak) * (math.sin(math.pi * (i / n_w)) ** 2.2) * 26000)))
        for i, x in enumerate(raw_noise)
    ]
    with wave.open("sfx_whoosh_raw.wav", "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr)
        wf.writeframes(struct.pack(f"<{len(whoosh_samples)}h", *whoosh_samples))
    subprocess.run(["ffmpeg", "-y", "-i", "sfx_whoosh_raw.wav", "-af", "highpass=f=60,lowpass=f=480,volume=1.7", "-ar", "44100", "-ac", "1", "sfx_whoosh.wav"], check=True)

    return "sfx_boom.wav", "sfx_riser.wav", "sfx_whoosh.wav"


def build_sfx_track(durations, fade_overlap, boom_wav, riser_wav, whoosh_wav, out_wav="sfx_track.wav"):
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
    riser_pcm = load_mono(riser_wav)
    whoosh_pcm = load_mono(whoosh_wav)

    # 오프닝(0초) 묵직한 임팩트 + 후반 반전 구간 라이저 후 임팩트 + 장면 전환마다 딥 우쉬
    place(boom_pcm, 0.0, 0.72)
    twist_idx = max(1, len(durations) - 3)
    if len(durations) >= 3:
        twist_t = sum(durations[:twist_idx])
        place(riser_pcm, max(0.0, twist_t - 1.6), 0.58)
        place(boom_pcm, twist_t, 0.62)

    cum = 0.0
    for i in range(1, len(durations)):
        cum = round(cum + durations[i - 1], 1)
        place(whoosh_pcm, max(0.0, cum + (fade_overlap / 2.0) - 0.45), 0.52)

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
            "stability": 0.48,
            "similarity_boost": 0.78,
            "style": 0.22,
            "use_speaker_boost": True,
        },
    }

    for vid in [voice_id, "pNInz6obpgDQGcFmaJgB"]:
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

    used_el = tts_elevenlabs(speech, raw_mp3, FIXED_EL_VOICE_ID)
    if used_el:
        print(f"음성 {idx+1}: ElevenLabs ({FIXED_EL_VOICE_NAME}) 고정 성우 적용")
    else:
        print(f"음성 {idx+1}: 백업 고정 성우 ({FIXED_BACKUP_VOICE}) 적용")
        try:
            await edge_tts.Communicate(speech, voice=FIXED_BACKUP_VOICE, rate="+8%").save(raw_mp3)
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


def render_visual_clip(raw_mp4, grad_png, dur, fade_overlap, idx, is_last=False):
    out_mp4 = f"scene_{idx}.mp4"
    render_len = dur if is_last else round(dur + fade_overlap, 1)
    src_dur = get_duration(raw_mp4)

    fc = (
        "[0:v]scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,"
        "crop=1080:1920,setsar=1,fps=30,"
        "eq=contrast=1.08:saturation=0.92:brightness=-0.03,"
        "vignette=PI/7[base];"
        "[base][1:v]overlay=0:0:eof_action=repeat,format=yuv420p,setsar=1,settb=1/30000[vout]"
    )

    if src_dur > render_len + 1.0:
        max_ss = max(0.1, src_dur - render_len - 0.3)
        ss = round(random.uniform(0.0, max_ss), 2)
        cmd = [
            "ffmpeg", "-y", "-ss", f"{ss:.2f}", "-i", raw_mp4, "-i", grad_png,
            "-t", f"{render_len:.1f}", "-filter_complex", fc, "-map", "[vout]", "-an",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-video_track_timescale", "30000",
            out_mp4,
        ]
    else:
        cmd = [
            "ffmpeg", "-y", "-stream_loop", "-1", "-i", raw_mp4, "-i", grad_png,
            "-t", f"{render_len:.1f}", "-filter_complex", fc, "-map", "[vout]", "-an",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-video_track_timescale", "30000",
            out_mp4,
        ]
    subprocess.run(cmd, check=True)
    return out_mp4


def prepare_ambient_bgm():
    audio_exts = (".mp3", ".wav", ".m4a", ".aac", ".ogg")
    ignore = {"bgm_raw.mp3", "bgm_pad.wav", "bgm_final.wav", "voice_full.wav", "sfx_boom.wav", "sfx_riser.wav", "sfx_whoosh.wav", "sfx_track.wav"}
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
        print(f"직접 올린 무료 BGM 적용: {chosen}")
        subprocess.run(["ffmpeg", "-y", "-i", chosen, "-ar", "44100", "-ac", "2", "bgm_final.wav"], check=True)
        return "bgm_final.wav"

    print("⚠️ BGM 파일이 없어 기본 잔잔한 패드 사운드를 사용합니다.")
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
    subprocess.run(["ffmpeg", "-y", "-i", "bgm_pad.wav", "-af", "lowpass=f=600", "-ar", "44100", "-ac", "2", "bgm_final.wav"], check=True)
    return "bgm_final.wav"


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


def build_final_minimal(scene_videos, durations, voice_files, bgm_path, sfx_track_path, fade_overlap, ass_path="subs.ass", out="final_shorts.mp4"):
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
        "-i", sfx_track_path,
        "-filter_complex",
        f"[0:v]subtitles=filename={ass_path}:fontsdir=.[vout];"
        "[1:a]aresample=44100,aformat=channel_layouts=stereo,volume=1.45[voice];"
        "[2:a]aresample=44100,aformat=channel_layouts=stereo,volume=0.22[bgm];"
        "[3:a]aresample=44100,aformat=channel_layouts=stereo,volume=1.10[sfx];"
        f"[voice][bgm][sfx]amix=inputs=3:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.95,afade=t=out:st={fade_start:.2f}:d=1.0[aout]",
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
                "tags": ["Shorts", "쇼츠", "우주", "철학", "의식", "미스터리", "뇌과학"],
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

    local_clips = find_local_clips()
    if not local_clips:
        raise RuntimeError("깃허브에 직접 올린 영상(.mp4 등)이 없습니다! clips 폴더에 영상을 올려주세요.")

    seg_count = max(1, min(6, len(local_clips)))
    preferred_clips, rest_clips = get_clip_pools(local_clips, seg_count)
    candidate_clips = preferred_clips if len(preferred_clips) >= seg_count else (preferred_clips + rest_clips)

    print(f"0. 폰트, 그라데이션, BGM & 효과음 준비 중... (보유 영상 {len(local_clips)}개)")
    font_name = load_clean_font()
    grad_png = create_top_gradient_png("top_grad.png")
    bgm_path = prepare_ambient_bgm()
    boom_wav, riser_wav, whoosh_wav = create_cinematic_sfx()
    print(f"고정 성우: {FIXED_EL_VOICE_NAME} (백업: {FIXED_BACKUP_VOICE})")

    topic = pick_next_topic()
    print(f"1. 이번 주제: {topic}")
    plan = generate_script(topic, seg_count, candidate_clips)
    print("제목:", plan["title"])

    raw_clips = assign_unique_clips(plan["segments"], preferred_clips, rest_clips)
    for i, c in enumerate(raw_clips):
        print(f"  장면 {i+1} 영상 매칭: {c}")

    scene_videos, durations, voice_files, seg_data = [], [], [], []
    total_segs = len(plan["segments"])
    for idx, seg in enumerate(plan["segments"]):
        is_last = (idx == total_segs - 1)
        vp, dur = asyncio.run(generate_human_voice(seg["narration"], idx, is_last=is_last))
        sv = render_visual_clip(raw_clips[idx], grad_png, dur, FADE_SEC, idx, is_last=is_last)
        scene_videos.append(sv)
        durations.append(dur)
        voice_files.append(vp)
        seg_data.append((seg["narration"], seg["highlight_word"], dur))

    sfx_track_path = build_sfx_track(durations, FADE_SEC, boom_wav, riser_wav, whoosh_wav)

    total_dur = round(sum(durations), 1)
    print(f"2. 자막 생성 중 (총 길이 {total_dur}초)...")
    create_minimal_ass(plan["top_title_1"], plan["top_title_2"], seg_data, total_dur, font_name)

    print("3. 디졸브 전환 & 최종 렌더링 중...")
    build_final_minimal(scene_videos, durations, voice_files, bgm_path, sfx_track_path, FADE_SEC)

    print("4. 유튜브 업로드 확인 중...")
    try:
        upload_yt("final_shorts.mp4", plan["title"], plan["description"])
    except Exception as e:
        print("업로드 건너뜀 (final_shorts.mp4 파일은 폴더에 정상 저장됨):", e)
