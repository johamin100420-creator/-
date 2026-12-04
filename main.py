import asyncio
import json
import math
import os
import random
import re
import struct
import subprocess
import wave
import requests
import edge_tts
from google import genai
from pydantic import BaseModel
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload


class Scene(BaseModel):
    narration: str
    keyword: str


class ShortsPlanV3(BaseModel):
    title: str
    description: str
    hook_line_1: str
    hook_line_2: str
    scenes: list[Scene]


def generate_script():
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"].strip())
    themes = [
        "소름 돋는 인간 심리학 법칙 (연애·인간관계·심리 트릭)",
        "고양이나 강아지가 주인에게만 보이는 진짜 비밀 행동",
        "실제로 일어났지만 믿기 힘든 충격적인 미스터리 실화",
        "뇌과학자가 절대 하지 말라고 경고하는 뜻밖의 습관",
        "우리가 평생 잘못 알고 있었던 일상 속 소름 돋는 진실",
        "상위 1% 사람들이 사람을 단번에 간파하는 심리 기술",
    ]
    chosen_theme = random.choice(themes)

    prompt = f"""
    너는 조회수 300만 회를 터뜨리는 한국 유튜브 쇼츠 전문 PD야.
    오늘의 주제 분야: "{chosen_theme}"

    반드시 아래 규칙을 지켜서 대본을 짜줘:
    1. hook_line_1, hook_line_2: 화면 맨 위에 계속 고정될 2줄 제목. 각각 공백 포함 6~11자 이내로, 안 누르면 못 배길 정도로 자극적이고 궁금하게 써줘.
       (예: hook_line_1="고양이가 갑자기", hook_line_2="허공을 쳐다보는 이유")
    2. scenes: 총 7~8개의 짧은 장면으로 구성해줘.
       - 1번 scene의 narration은 1.5초 안에 시선을 강탈하는 충격 질문/반전 팩트로 시작해. (예: "지금 당장 *이 행동* 멈추세요.")
       - 각 narration은 말했을 때 2.5~3.8초 길이(한국어 공백 포함 16~28자)의 찰진 구어체 존댓말(~해요/~거든요/~입니다) 1문장으로 써줘.
       - 각 narration 안에서 가장 핵심이 되는 단어 딱 1개만 *별표*로 감싸줘. (예: "뇌는 사실 *가짜 기억*을 만들어냅니다.")
       - 별표(*) 외에 괄호 지문([효과음] 등)이나 이모지는 절대 넣지 마.
       - 각 keyword는 narration 내용과 직관적으로 어울리는 구체적 영어 사물/상황 2단어(예: "black cat", "dark street", "human brain", "clock night")로 써줘.
    3. title: 유튜브 업로드용 호기심 폭발 제목 (#Shorts 포함 45자 이내).
    4. description: 짧은 설명과 해시태그 (#쇼츠 #심리학 #미스터리 #정보 #Shorts).
    """

    res = client.interactions.create(
        model="gemini-3.8-flash",
        input=prompt,
        response_format={
            "type": "text",
            "mime_type": "application/json",
            "schema": ShortsPlanV3.model_json_schema(),
        },
    )
    return json.loads(res.output_text)


def download_file(url, filename, headers):
    with requests.get(url, headers=headers, stream=True, timeout=60) as r:
        r.raise_for_status()
        with open(filename, "wb") as f:
            for chunk in r.iter_content(chunk_size=8192):
                f.write(chunk)


def fetch_media_for_scene(keyword, idx, used_urls):
    api_key = os.environ["PIXABAY_API_KEY"].strip()
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    search_terms = [keyword, keyword.split()[0] if " " in keyword else keyword, "dark mystery", "city night"]

    for q in search_terms:
        v_resp = requests.get(
            "https://pixabay.com/api/videos/",
            params={"key": api_key, "q": q, "per_page": 10, "safesearch": "true"},
            headers=headers,
            timeout=30,
        )
        other_hits = []
        if v_resp.ok:
            vertical_hits = []
            for h in v_resp.json().get("hits", []):
                v_info = h.get("videos", {}).get("medium") or h.get("videos", {}).get("large")
                if not v_info or not v_info.get("url") or v_info["url"] in used_urls:
                    continue
                if v_info.get("height", 0) >= v_info.get("width", 1):
                    vertical_hits.append(v_info["url"])
                else:
                    other_hits.append(v_info["url"])
            if vertical_hits:
                url = random.choice(vertical_hits)
                used_urls.add(url)
                fname = f"media_{idx}.mp4"
                download_file(url, fname, headers)
                return "video", fname

        i_resp = requests.get(
            "https://pixabay.com/api/",
            params={
                "key": api_key,
                "q": q,
                "image_type": "photo",
                "orientation": "vertical",
                "per_page": 10,
                "safesearch": "true",
            },
            headers=headers,
            timeout=30,
        )
        if i_resp.ok:
            ihits = [
                h["largeImageURL"]
                for h in i_resp.json().get("hits", [])
                if h.get("largeImageURL") and h["largeImageURL"] not in used_urls
            ]
            if ihits:
                url = random.choice(ihits)
                used_urls.add(url)
                fname = f"media_{idx}.jpg"
                download_file(url, fname, headers)
                return "image", fname

        if other_hits:
            url = random.choice(other_hits)
            used_urls.add(url)
            fname = f"media_{idx}.mp4"
            download_file(url, fname, headers)
            return "video", fname

    raise RuntimeError(f"장면 {idx}의 미디어 검색에 실패했습니다.")


def get_duration(path):
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", path,
        ],
        text=True,
    ).strip()
    return float(out)


async def generate_scene_audio(narration, idx):
    audio_path = f"audio_{idx}.mp3"
    clean_speech = narration.replace("*", "").strip()
    try:
        comm = edge_tts.Communicate(
            clean_speech,
            voice="ko-KR-HyunsuMultilingualNeural",
            rate="+20%",
            pitch="+8Hz",
        )
        await comm.save(audio_path)
    except Exception:
        comm = edge_tts.Communicate(
            clean_speech,
            voice="ko-KR-InJoonNeural",
            rate="+20%",
            pitch="+10Hz",
        )
        await comm.save(audio_path)
    return audio_path, get_duration(audio_path)


def render_scene_video(media_type, media_path, dur, idx):
    out_path = f"scene_{idx}.mp4"
    color_grade = "eq=contrast=1.08:saturation=1.12:brightness=-0.03,fade=t=in:st=0:d=0.10"

    if media_type == "video":
        vf = f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30,{color_grade}"
        cmd = [
            "ffmpeg", "-y", "-stream_loop", "-1", "-i", media_path,
            "-t", f"{dur:.3f}",
            "-vf", vf,
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            out_path,
        ]
    else:
        frames = max(30, int(round(dur * 30)))
        motion_type = idx % 3
        if motion_type == 0:
            zp = f"zoompan=z='min(zoom+0.0014,1.15)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30"
        elif motion_type == 1:
            zp = f"zoompan=z='if(lte(on,1),1.15,max(1.0,zoom-0.0014))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30"
        else:
            zp = f"zoompan=z='1.12':x='(iw-iw/zoom)*min(1,on/{frames})':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30"

        vf = (
            "scale=1620:2880:force_original_aspect_ratio=increase,"
            "crop=1620:2880,"
            f"{zp},setsar=1,{color_grade}"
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


def build_studio_sfx():
    sr = 44100

    # 1. 오프닝 저음 임팩트 붐 (0.8초)
    boom_samples = []
    n_boom = int(sr * 0.8)
    phase = 0.0
    for i in range(n_boom):
        t = i / sr
        freq = 92.0 * math.exp(-t * 4.5) + 34.0
        phase += 2.0 * math.pi * freq / sr
        env = math.sin(min(1.0, t / 0.015) * math.pi / 2) * math.exp(-t * 4.2)
        punch = random.uniform(-1, 1) * math.exp(-t * 35.0) * 0.35
        boom_samples.append((math.sin(phase) * 0.85 + punch) * env)
    write_wav("sfx_boom.wav", boom_samples, sr)

    # 2. 장면 전환 우쉬 효과음 (0.30초)
    whoosh_raw = []
    n_w = int(sr * 0.30)
    for i in range(n_w):
        t = i / (n_w - 1)
        env = math.sin(math.pi * t) ** 1.6
        whoosh_raw.append(random.uniform(-1, 1) * env * 0.8)
    write_wav("sfx_whoosh_raw.wav", whoosh_raw, sr)
    subprocess.run([
        "ffmpeg", "-y", "-i", "sfx_whoosh_raw.wav",
        "-af", "highpass=f=280,lowpass=f=2200,acompressor=threshold=-12dB:ratio=3",
        "sfx_whoosh.wav"
    ], check=True)

    # 3. 반전/핵심 포인트 팝 효과음 (0.14초)
    pop_samples = []
    n_pop = int(sr * 0.14)
    p_phase = 0.0
    for i in range(n_pop):
        t = i / sr
        freq = 950.0 - 380.0 * (t / 0.14)
        p_phase += 2.0 * math.pi * freq / sr
        env = math.sin(min(1.0, t / 0.008) * math.pi / 2) * math.exp(-t * 22.0)
        pop_samples.append(math.sin(p_phase) * 0.65 * env)
    write_wav("sfx_pop.wav", pop_samples, sr)

    # 4. 미스터리/심리 쇼츠용 자동 BGM 루프 (8초, bgm.mp3 없을 때 자동 사용)
    bgm_raw = []
    dur_bgm = 8.0
    n_bgm = int(sr * dur_bgm)
    freqs = [110.0, 164.81, 220.0, 261.63]  # A minor atmospheric pad
    for i in range(n_bgm):
        t = i / sr
        swell = 0.65 + 0.35 * math.sin(2.0 * math.pi * (t / 4.0))
        pulse = 0.75 + 0.25 * math.sin(2.0 * math.pi * (t / 1.0))
        val = sum(math.sin(2.0 * math.pi * f * t) for f in freqs) / len(freqs)
        sub = math.sin(2.0 * math.pi * 55.0 * t) * 0.45 * pulse
        bgm_raw.append((val * 0.55 * swell + sub) * 0.55)
    write_wav("auto_bgm_raw.wav", bgm_raw, sr)
    subprocess.run([
        "ffmpeg", "-y", "-i", "auto_bgm_raw.wav",
        "-af", "lowpass=f=480",
        "auto_bgm.wav"
    ], check=True)


def format_ass_time(sec):
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def split_caption_chunks(text, max_chars=9):
    words = text.split()
    chunks, cur = [], ""
    for w in words:
        plain_cur = cur.replace("*", "")
        plain_w = w.replace("*", "")
        if cur and len(plain_cur) + 1 + len(plain_w) > max_chars:
            chunks.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        chunks.append(cur)
    return chunks


def format_highlight_ass(chunk_text):
    clean = chunk_text.replace("{", "").replace("}", "")
    highlighted = re.sub(r"\*([^*]+)\*", r"{\\c&H00E6FF&}\1{\\c&HFFFFFF&}", clean)
    return highlighted.replace("*", "")


def create_ass_subtitles(hook1, hook2, scene_timings, total_dur, ass_path="subs.ass"):
    clean1 = hook1.replace("{", "").replace("}", "").replace("*", "").strip()
    clean2 = hook2.replace("{", "").replace("}", "").replace("*", "").strip()

    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: TopTitle,Noto Sans CJK KR,76,&H00FFFFFF,&H000000FF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,8,3,8,60,60,92,1
Style: MainSub,Noto Sans CJK KR,82,&H00FFFFFF,&H000000FF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,8,3,2,70,70,430,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    top_text = f"{{\\c&HFFFFFF&}}{clean1}\\N{{\\c&H00E6FF&}}{clean2}"
    lines.append(f"Dialogue: 1,0:00:00.00,{format_ass_time(total_dur)},TopTitle,,0,0,0,,{top_text}\n")

    cur_t = 0.0
    for raw_text, dur in scene_timings:
        chunks = split_caption_chunks(raw_text, max_chars=9)
        speak_dur = max(0.3, dur - 0.08)
        weights = [max(1, len(c.replace("*", "").replace(" ", ""))) for c in chunks]
        total_w = sum(weights)

        t_ptr = cur_t
        for c, w in zip(chunks, weights):
            c_dur = speak_dur * (w / total_w)
            t_end = t_ptr + c_dur
            styled_c = format_highlight_ass(c)
            pop_anim = "{\\fscx114\\fscy114\\t(0,75,\\fscx100\\fscy100)}"
            lines.append(
                f"Dialogue: 0,{format_ass_time(t_ptr)},{format_ass_time(t_end)},MainSub,,0,0,0,,{pop_anim}{styled_c}\n"
            )
            t_ptr = t_end
        cur_t += dur

    with open(ass_path, "w", encoding="utf-8") as f:
        f.writelines(lines)


def build_final_video(scene_videos, audio_files, scene_starts, ass_path="subs.ass", output_path="final_shorts.mp4"):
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
        "-map", "[aout]", "-c:a", "libmp3lame", "-q:a", "2", "voice_full.mp3"
    ], check=True)

    bgm_file = "bgm.mp3" if os.path.exists("bgm.mp3") else "auto_bgm.wav"
    bgm_vol = "0.13" if bgm_file == "bgm.mp3" else "0.18"

    vf_final = (
        "drawbox=x=0:y=0:w=1080:h=324:color=black@0.62:t=fill,"
        "drawbox=x=140:y=324:w=800:h=5:color=0xFFE600@0.95:t=fill,"
        "drawbox=x=0:y=1330:w=1080:h=590:color=black@0.38:t=fill,"
        f"subtitles={ass_path}"
    )

    cmd = [
        "ffmpeg", "-y",
        "-i", "video_merged.mp4",
        "-i", "voice_full.mp3",
        "-stream_loop", "-1", "-i", bgm_file,
        "-i", "sfx_boom.wav",
    ]
    filter_parts = [
        f"[0:v]{vf_final}[vout]",
        "[1:a]volume=1.35[voice]",
        f"[2:a]volume={bgm_vol}[bgm]",
        "[3:a]volume=0.75[boom]",
    ]
    mix_labels = ["[voice]", "[bgm]", "[boom]"]
    input_idx = 4

    for s_idx, start_sec in enumerate(scene_starts[1:], start=1):
        ms = int(round(start_sec * 1000))
        if s_idx == len(scene_starts) - 1:
            cmd.extend(["-i", "sfx_pop.wav"])
            filter_parts.append(f"[{input_idx}:a]adelay={ms}|{ms},volume=0.65[sfx{s_idx}]")
        else:
            cmd.extend(["-i", "sfx_whoosh.wav"])
            filter_parts.append(f"[{input_idx}:a]adelay={ms}|{ms},volume=0.50[sfx{s_idx}]")
        mix_labels.append(f"[sfx{s_idx}]")
        input_idx += 1

    filter_parts.append(
        "".join(mix_labels) + f"amix=inputs={len(mix_labels)}:duration=first:dropout_transition=0:normalize=0[aout]"
    )

    cmd.extend([
        "-filter_complex", ";".join(filter_parts),
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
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
            "tags": ["Shorts", "쇼츠", "심리학", "미스터리", "지식"],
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
    print("0. 스튜디오 효과음 및 자동 BGM 생성 중...")
    build_studio_sfx()

    print("1. 제미나이 v3 대본 생성 중...")
    plan = generate_script()
    print("제목:", plan["title"])
    print("상단 배너:", plan["hook_line_1"], "/", plan["hook_line_2"])

    used_urls = set()
    scene_videos = []
    audio_files = []
    scene_timings = []
    scene_starts = []
    cur_sec = 0.0

    for idx, sc in enumerate(plan["scenes"]):
        print(f"2-{idx+1}. 장면 제작 중: [{sc['keyword']}] {sc['narration']}")
        m_type, m_path = fetch_media_for_scene(sc["keyword"], idx, used_urls)
        a_path, dur = asyncio.run(generate_scene_audio(sc["narration"], idx))
        v_path = render_scene_video(m_type, m_path, dur, idx)

        scene_starts.append(cur_sec)
        cur_sec += dur
        scene_videos.append(v_path)
        audio_files.append(a_path)
        scene_timings.append((sc["narration"], dur))

    print(f"3. 팝업 강조 자막 생성 중 (총 길이 {cur_sec:.1f}초)...")
    create_ass_subtitles(plan["hook_line_1"], plan["hook_line_2"], scene_timings, cur_sec)

    print("4. 효과음 + BGM + 색보정 최종 v3 렌더링 중...")
    build_final_video(scene_videos, audio_files, scene_starts)

    print("5. 유튜브 업로드 중...")
    upload_to_youtube("final_shorts.mp4", plan["title"], plan["description"])
