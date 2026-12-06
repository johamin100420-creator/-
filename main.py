import asyncio
import base64
import json
import math
import os
import random
import struct
import subprocess
import time
import wave
import requests
import edge_tts
from google import genai
from pydantic import BaseModel
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload


class SceneV9(BaseModel):
    narration: str
    highlight_word: str


class ShortsPlanV9(BaseModel):
    title: str
    description: str
    hook_line_1: str
    hook_line_2: str
    video_keywords: list[str]
    scenes: list[SceneV9]


TOPICS = [
    "SNS에서 난리 난 '고양이가 주인을 진짜 사랑할 때만 하는 행동' 구별법",
    "뇌과학자들이 밝힌 '스마트폰을 많이 보는 사람 뇌에서 실제로 벌어지는 일'",
    "해외에서 충격적이라며 화제인 '우주 스케일로 본 인간의 소름 돋는 비밀'",
    "심리학자들이 말하는 '진짜 매력 있고 운 좋은 사람들의 공통된 습관' 특징",
    "사람들이 몰라서 손해 보는 '끌어당김의 법칙이 실제로 작동하는 뇌과학 원리'",
    "외국인들이 보고 경악했다는 '인간 뇌의 소름 돋는 착각과 무의식 행동' 특징",
]


def generate_script():
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"].strip())
    topic = random.choice(TOPICS)

    prompt = f"""
    너는 '외국인들에게 화제인 한국남자 구별법' 같은 템포 빠르고 중독성 강한 한국 유튜브 쇼츠 편집자 겸 작가야.
    오늘의 주제: "{topic}"

    [말투 & 템포 규칙 — 아주 중요!]
    - 영상처럼 "요즘 SNS에서 ~가 화제라는데...", "한 전문가가 밝힌 내용을 보면...", "이것까지 보이면 빼박 ~라고..." 같은 자연스럽고 빠른 커뮤니티/화제 썰 말투(~라는데, ~인데요, ~라고 하네요)로 써줘!
    - 너무 딱딱하거나 번역투 문장 절대 금지!

    [필수 구조]
    1. hook_line_1, hook_line_2: 위쪽 검정 배경에 들어갈 거대한 2줄 제목. 각각 공백 포함 6~11자 이내.
       (예: hook_line_1="외국인들이 놀란", hook_line_2="고양이 집사 구별법")
    2. video_keywords: Pixabay에서 실제 움직이는 동영상 클립을 검색할 영어 키워드 4개.
       (반드시 고화질 움직이는 영상이 많이 나올 법한 구체적 단어 1~2단어로: 예 ["funny cat", "cute kitten", "cat sleeping", "cat playing"] 또는 ["brain light", "person phone", "galaxy space", "city night"])
    3. scenes: 총 9~10개의 짧은 컷(전체 28~34초 분량).
       - 각 narration: 말했을 때 2.5~3.5초 분량(한국어 공백 포함 16~26자)의 찰진 구어체 1문장. (이모지/괄호/별표 금지)
       - 각 highlight_word: narration 안에 똑같이 포함된 핵심 단어 1개 (노란색으로 칠할 단어).
    4. title: 유튜브 제목 (#Shorts 포함 45자 이내).
    5. description: 짧은 설명과 해시태그 (#쇼츠 #화제 #꿀잼 #지식 #Shorts).
    """

    res = client.interactions.create(
        model="gemini-3.8-flash",
        input=prompt,
        response_format={
            "type": "text",
            "mime_type": "application/json",
            "schema": ShortsPlanV9.model_json_schema(),
        },
    )
    return json.loads(res.output_text)


def download_fonts():
    urls = {
        "BlackHanSans-Regular.ttf": "https://github.com/google/fonts/raw/main/ofl/blackhansans/BlackHanSans-Regular.ttf",
        "DoHyeon-Regular.ttf": "https://github.com/google/fonts/raw/main/ofl/dohyeon/DoHyeon-Regular.ttf",
    }
    loaded_names = {}
    for fname, url in urls.items():
        if not os.path.exists(fname):
            r = requests.get(url, timeout=25)
            r.raise_for_status()
            with open(fname, "wb") as f:
                f.write(r.content)
        fam = subprocess.check_output(
            ["fc-query", "--format=%{family[0]}", fname], text=True
        ).strip()
        if fam:
            loaded_names[fname] = fam
    return loaded_names


def safe_get(url, params=None, headers=None, timeout=30, stream=False):
    for _ in range(2):
        r = requests.get(url, params=params, headers=headers, timeout=timeout, stream=stream)
        if r.status_code == 429:
            time.sleep(4)
            continue
        return r
    return r


def fetch_moving_clips(keywords, needed_count):
    api_key = os.environ.get("PIXABAY_API_KEY", "").strip()
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    candidate_urls = []
    seen = set()

    if api_key:
        for kw in keywords[:4] + ["abstract motion", "city night"]:
            if len(candidate_urls) >= needed_count + 6:
                break
            time.sleep(1.0)
            r = safe_get(
                "https://pixabay.com/api/videos/",
                params={"key": api_key, "q": kw, "per_page": 15, "safesearch": "true"},
                headers=headers,
            )
            if r.ok:
                hits = r.json().get("hits", [])
                random.shuffle(hits)
                for h in hits:
                    v = h.get("videos", {}).get("medium") or h.get("videos", {}).get("small")
                    if v and v.get("url") and v["url"] not in seen:
                        seen.add(v["url"])
                        candidate_urls.append(v["url"])

    clips = []
    for idx, url in enumerate(candidate_urls):
        if len(clips) >= needed_count:
            break
        try:
            time.sleep(0.8)
            fname = f"clip_{len(clips)}.mp4"
            with safe_get(url, headers=headers, timeout=60, stream=True) as vr:
                vr.raise_for_status()
                with open(fname, "wb") as f:
                    for chunk in vr.iter_content(8192):
                        f.write(chunk)
            clips.append(("video", fname))
            print(f"실사 동영상 확보 ({len(clips)}/{needed_count}): {fname}")
        except Exception as e:
            print(f"클립 다운로드 건너뜀: {e}")

    # 혹시 모자라면 Cloudflare AI 또는 기존 클립 재사용
    while len(clips) < needed_count:
        if clips:
            clips.append(clips[len(clips) % len(clips)])
        else:
            acc_id = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
            token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
            if not acc_id or not token:
                raise RuntimeError("영상 소스를 하나도 가져오지 못했습니다.")
            url2 = f"https://api.cloudflare.com/client/v4/accounts/{acc_id}/ai/run/@cf/black-forest-labs/flux-1-schnell"
            r2 = requests.post(url2, headers={"Authorization": f"Bearer {token}"}, json={"prompt": f"{keywords[0]}, realistic cinematic", "steps": 6}, timeout=60)
            r2.raise_for_status()
            fname = f"clip_{len(clips)}.png"
            with open(fname, "wb") as f:
                f.write(base64.b64decode(r2.json()["result"]["image"]))
            clips.append(("image", fname))

    return clips


def get_duration(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", path],
        text=True,
    ).strip()
    return float(out)


async def generate_fast_voice(narration, idx, is_last=False):
    raw_mp3 = f"audio_{idx}_raw.mp3"
    clean_wav = f"audio_{idx}.wav"
    speech = narration.replace("*", "").strip()

    try:
        comm = edge_tts.Communicate(speech, voice="ko-KR-HyunsuMultilingualNeural", rate="+21%", pitch="+3Hz")
        await comm.save(raw_mp3)
    except Exception:
        comm = edge_tts.Communicate(speech, voice="ko-KR-InJoonNeural", rate="+21%", pitch="+3Hz")
        await comm.save(raw_mp3)

    af = "silenceremove=start_periods=1:start_silence=0.01:start_threshold=-42dB,areverse,silenceremove=start_periods=1:start_silence=0.04:start_threshold=-42dB,areverse,aresample=44100"
    if is_last:
        af += ",apad=pad_dur=0.45"

    subprocess.run(["ffmpeg", "-y", "-i", raw_mp3, "-af", af, "-ac", "2", clean_wav], check=True)
    return clean_wav, get_duration(clean_wav)


def render_center_video(media_type, media_path, dur, idx):
    out_path = f"scene_{idx}.mp4"
    if media_type == "video":
        vf = (
            "scale=1080:960:force_original_aspect_ratio=increase,"
            "crop=1080:960,setsar=1,fps=30,"
            "eq=contrast=1.06:saturation=1.10,"
            "pad=1080:1920:0:420:black"
        )
        cmd = [
            "ffmpeg", "-y", "-stream_loop", "-1", "-i", media_path,
            "-t", f"{dur:.3f}",
            "-vf", vf,
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            out_path,
        ]
    else:
        frames = max(24, int(round(dur * 30)))
        vf = (
            "scale=2160:1920:force_original_aspect_ratio=increase,"
            "crop=2160:1920,"
            f"zoompan=z='1+0.16*(on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x960:fps=30,"
            "setsar=1,pad=1080:1920:0:420:black"
        )
        cmd = [
            "ffmpeg", "-y", "-i", media_path,
            "-vf", vf,
            "-t", f"{dur:.3f}",
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            out_path,
        ]
    subprocess.run(cmd, check=True)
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
        "sfx_pop.wav": ("https://assets.mixkit.co/active_storage/sfx/2356/2356-preview.mp3", 0.45, True),
        "sfx_whoosh.wav": ("https://assets.mixkit.co/active_storage/sfx/1490/1490-preview.mp3", 0.55, True),
    }
    for fname, (url, max_s, trim_s) in sfx_sources.items():
        try:
            download_audio_to_wav(url, fname, max_sec=max_s, trim_silence=trim_s)
        except Exception:
            arr = [math.sin(2 * math.pi * 880 * (i / sr)) * math.exp(-(i / sr) * 10) * 0.5 for i in range(int(sr * 0.2))]
            write_wav(fname, arr, sr)

    if os.path.exists("bgm.mp3"):
        subprocess.run(["ffmpeg", "-y", "-i", "bgm.mp3", "-ar", "44100", "-ac", "2", "bgm_ready.wav"], check=True)
        return "bgm_ready.wav"

    bgm_urls = [
        "https://assets.mixkit.co/music/130/130.mp3",
        "https://assets.mixkit.co/music/32/32.mp3",
        "https://assets.mixkit.co/music/10/10.mp3",
        "https://files.freemusicarchive.org/storage-freemusicarchive-org/tracks/0BJeQ5LxFZFAwUdexbeR3sVentOpAZSevoDgzTPc.mp3",
    ]
    random.shuffle(bgm_urls)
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


def split_caption_chunks(text, max_chars=9):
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


def apply_yellow_highlight(chunk_text, highlight_word):
    clean = chunk_text.replace("{", "").replace("}", "")
    hw = (highlight_word or "").replace("{", "").replace("}", "").strip()
    if not hw:
        return clean
    if hw in clean:
        return clean.replace(hw, f"{{\\c&H00E6FF&}}{hw}{{\\c&HFFFFFF&}}")
    for part in hw.split():
        if len(part) >= 2 and part in clean:
            return clean.replace(part, f"{{\\c&H00E6FF&}}{part}{{\\c&HFFFFFF&}}")
    return clean


def create_ass_subtitles(hook1, hook2, scene_data, total_dur, font_map, ass_path="subs.ass"):
    title_font = font_map.get("BlackHanSans-Regular.ttf", "Noto Sans CJK KR")
    sub_font = font_map.get("DoHyeon-Regular.ttf", "Noto Sans CJK KR")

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
Style: TopTitle,{title_font},102,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,8,40,40,145,1
Style: MainSub,{sub_font},82,&H00FFFFFF,&H000000FF,&H00000000,&H90000000,0,0,0,0,100,100,0,0,1,8,3,2,45,45,470,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    top_text = f"{{\\c&HFFFFFF&}}{clean1}\\N{{\\c&H00E6FF&}}{clean2}"
    lines.append(f"Dialogue: 1,0:00:00.00,{cs_to_ass(total_cs)},TopTitle,,0,0,0,,{top_text}\n")

    cur_sec = 0.0
    prev_end_cs = 0
    total_scenes = len(scene_data)

    for s_idx, (text, hw, dur) in enumerate(scene_data):
        speak_dur = max(0.5, dur - 0.45) if s_idx == total_scenes - 1 else dur
        chunks = split_caption_chunks(text, max_chars=9)
        weights = [max(1, len(c.replace(" ", ""))) for c in chunks]
        total_w = sum(weights)

        scene_start_cs = int(round(cur_sec * 100))
        scene_end_cs = int(round((cur_sec + speak_dur) * 100))
        t_ptr = cur_sec
        any_highlighted = False
        entries = []

        for idx_c, (c, w) in enumerate(zip(chunks, weights)):
            c_dur = speak_dur * (w / total_w)
            raw_start_cs = int(round(t_ptr * 100))
            raw_end_cs = int(round((t_ptr + c_dur) * 100))

            s_cs = max(prev_end_cs + 3, raw_start_cs if idx_c > 0 else scene_start_cs)
            e_cs = min(scene_end_cs - 2, max(s_cs + 12, raw_end_cs - 3))
            if s_cs >= e_cs:
                e_cs = s_cs + 12

            hl = apply_yellow_highlight(c, hw)
            if "&H00E6FF&" in hl:
                any_highlighted = True
            entries.append((s_cs, e_cs, hl, c))
            prev_end_cs = e_cs
            t_ptr += c_dur

        if not any_highlighted and entries:
            s_cs, e_cs, _, orig_c = entries[-1]
            entries[-1] = (s_cs, e_cs, f"{{\\c&H00E6FF&}}{orig_c}{{\\c&HFFFFFF&}}", orig_c)

        for s_cs, e_cs, styled_c, _ in entries:
            lines.append(
                f"Dialogue: 0,{cs_to_ass(s_cs)},{cs_to_ass(e_cs)},MainSub,,0,0,0,,{styled_c}\n"
            )
        cur_sec += dur

    with open(ass_path, "w", encoding="utf-8") as f:
        f.writelines(lines)


def build_final_video(scene_videos, audio_files, scene_starts, total_dur, bgm_path, ass_path="subs.ass", output_path="final_shorts.mp4"):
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
        "[2:a]aresample=44100,aformat=channel_layouts=stereo,highpass=f=45,volume=0.18[bgm]",
        "[3:a]aresample=44100,aformat=channel_layouts=stereo,volume=0.60[open_sfx]",
    ]
    mix_labels = ["[voice]", "[bgm]", "[open_sfx]"]
    input_idx = 4

    for s_idx, start_sec in enumerate(scene_starts[1:], start=1):
        ms = int(round(start_sec * 1000))
        if s_idx % 3 == 0:
            cmd.extend(["-i", "sfx_pop.wav"])
            filter_parts.append(
                f"[{input_idx}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={ms}|{ms},volume=0.45[sfx{s_idx}]"
            )
            mix_labels.append(f"[sfx{s_idx}]")
            input_idx += 1
        elif s_idx % 2 == 1:
            cmd.extend(["-i", "sfx_whoosh.wav"])
            filter_parts.append(
                f"[{input_idx}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={ms}|{ms},volume=0.45[sfx{s_idx}]"
            )
            mix_labels.append(f"[sfx{s_idx}]")
            input_idx += 1

    fade_start = max(0.5, total_dur - 0.45)
    filter_parts.append(
        "".join(mix_labels) + f"amix=inputs={len(mix_labels)}:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.95,afade=t=out:st={fade_start:.2f}:d=0.45[aout]"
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
            "tags": ["Shorts", "쇼츠", "화제", "꿀잼", "정보"],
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
    font_map = download_fonts()
    bgm_path = prepare_studio_audio()

    print("1. 제미나이 v9 (한국남자 구별법 스타일) 대본 생성 중...")
    plan = generate_script()
    print("제목:", plan["title"])
    print("검색 키워드:", plan["video_keywords"])

    clips = fetch_moving_clips(plan["video_keywords"], len(plan["scenes"]))

    scene_videos = []
    audio_files = []
    scene_data = []
    scene_starts = []
    cur_sec = 0.0
    total_scenes = len(plan["scenes"])

    for idx, sc in enumerate(plan["scenes"]):
        m_type, m_path = clips[idx]
        print(f"2-{idx+1}. 컷 제작 ({m_type}): {sc['narration']}")
        a_path, dur = asyncio.run(generate_fast_voice(sc["narration"], idx, is_last=(idx == total_scenes - 1)))
        v_path = render_center_video(m_type, m_path, dur, idx)

        scene_starts.append(cur_sec)
        cur_sec += dur
        scene_videos.append(v_path)
        audio_files.append(a_path)
        scene_data.append((sc["narration"], sc["highlight_word"], dur))

    print(f"3. 상단 거대 제목 + 노란 강조 자막 생성 중 (총 {cur_sec:.1f}초)...")
    create_ass_subtitles(plan["hook_line_1"], plan["hook_line_2"], scene_data, cur_sec, font_map)

    print("4. v9 최종 렌더링 중...")
    build_final_video(scene_videos, audio_files, scene_starts, cur_sec, bgm_path)

    print("5. 유튜브 업로드 중...")
    try:
        upload_to_youtube("final_shorts.mp4", plan["title"], plan["description"])
    except Exception as e:
        print(f"⚠️ 유튜브 오늘 업로드 한도 초과/오류 (그래도 영상은 Artifacts에 저장됩니다!): {e}")
