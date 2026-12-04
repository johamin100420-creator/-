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
from google import genai
from pydantic import BaseModel
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload


class Scene(BaseModel):
    narration: str
    highlight_word: str
    image_prompt: str


class ShortsPlanV6(BaseModel):
    title: str
    description: str
    hook_line_1: str
    hook_line_2: str
    mood: str
    visual_style: str
    scenes: list[Scene]


GENRE_POOL = [
    (
        "cat_comedy",
        "fun",
        "주인을 당황하게 만든 고양이(또는 동물)의 기상천외하고 배꼽 빠지는 반전 에피소드 또는 황당한 헛짓거리 실화/창작 단편",
    ),
    (
        "mind_blowing_science",
        "epic",
        "뇌 정지 오는 우주·심해·인체·자연의 미친 과학 팩트 (처음 들으면 믿기 힘들 만큼 스케일이 크고 기발한 사실)",
    ),
    (
        "crazy_history",
        "fun",
        "소설보다 더 어이없고 황당해서 웃기거나 통쾌한 실제 역사 사건 또는 전설의 사이다 실화",
    ),
    (
        "juicy_psychology",
        "epic",
        "연애·인간관계에서 상대 속마음을 단번에 간파하거나 유리하게 만드는 소름 돋는 심리 기술 (진부한 팁 금지)",
    ),
    (
        "mystery_thriller",
        "dark",
        "실제로 기록된 소름 돋고 기이한 미스터리 사건 또는 반전 생존 실화",
    ),
    (
        "life_shock",
        "fun",
        "평범한 일상·음식·돈·SNS에 숨겨진 아무도 몰랐던 충격적인 반전 진실",
    ),
]


def generate_script():
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"].strip())
    genre_id, default_mood, genre_desc = random.choice(GENRE_POOL)

    prompt = f"""
    너는 올리는 쇼츠마다 300만 뷰를 찍는 대한민국 1티어 쇼츠 크리에이터 겸 PD야.
    오늘의 장르: [{genre_id}] - {genre_desc}

    [절대 금지]
    - '부탁을 해봐라', '왼쪽 눈을 봐라', '잘 때 떨어지는 느낌' 같은 인터넷에 100번 도배된 낡은 글 절대 금지!
    - 중2병스러운 과장('괴물이 울부짖었다' 등) 금지!
    - AI 이미지 검열 걸리는 잔인한 단어(blood, corpse, gore, dead body, naked, weapon) 절대 금지!

    [필수 규칙]
    1. 총 7~8개 장면(전체 약 28~34초)으로 기승전결이 완벽한 이야기를 짜줘.
       - 1~2번 scene(훅): 첫 1.5초 안에 무조건 멈춰서 보게 만드는 구체적 상황·질문·충격 팩트.
       - 3~5번 scene(전개): 디테일하고 생생하게 몰아쳐. (고양이 얘기면 진짜 고양이 표정·행동이 눈앞에 그려지게!)
       - 6~8번 scene(반전/결말): 예상 밖의 웃긴 반전 또는 소름 돋는 진짜 이유로 깔끔하게 마무리!
    2. mood: 반드시 "{default_mood}" 로 넣어줘.
    3. hook_line_1, hook_line_2: 화면 맨 위에 계속 떠 있을 2줄 제목. 각각 공백 포함 6~10자 이내. (클릭 안 하면 못 배길 만큼 찰지게!)
    4. visual_style: 7~8개 모든 장면에 똑같이 적용할 영어 화풍 + 핵심 주인공 외모 묘사 1문장.
       - 고양이/동물 장르라면 주인공 외모까지 고정해! (예: "hyper-realistic cinematic photography, bright natural home lighting, cute chubby orange tabby cat wearing tiny red collar, 35mm lens, vivid colors")
       - 우주/과학이라면: "epic cinematic sci-fi photography, dramatic glowing cosmic lighting, ultra detailed, 8k, realistic"
       - 미스터리라면: "cinematic moody documentary still, dramatic shadows, 35mm film photography, realistic"
    5. 각 scene 작성:
       - narration: 성우가 읽었을 때 2.5~3.5초 길이(한국어 공백 포함 15~24자)의 살아있는 구어체 1문장. (이모지, 괄호, 별표 금지)
       - highlight_word: narration 안에 실제로 똑같이 들어있는 가장 임팩트 있는 단어 1개.
       - image_prompt: 영어 15~25단어로 그 장면의 동작·표정·배경·카메라 구도를 생생하게 묘사해. (글자/워터마크 금지)
    6. title: 클릭 부르는 한국어 쇼츠 제목 (#Shorts 포함 45자 이내).
    7. description: 짧은 요약 + 해시태그 (#쇼츠 #추천 #유머 #지식 #Shorts).
    """

    res = client.interactions.create(
        model="gemini-3.8-flash",
        input=prompt,
        response_format={
            "type": "text",
            "mime_type": "application/json",
            "schema": ShortsPlanV6.model_json_schema(),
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
            print(f"폰트 장착 완료: {fname} -> {fam}")
    return loaded_names


def generate_cloudflare_image(prompt, idx):
    acc_id = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if not acc_id or not token:
        raise RuntimeError(
            "❌ CLOUDFLARE_ACCOUNT_ID 또는 CLOUDFLARE_API_TOKEN이 비어 있습니다! "
            "GitHub Secrets 및 daily_shorts.yml을 확인하세요."
        )

    headers = {"Authorization": f"Bearer {token}"}
    out_path = f"media_{idx}.png"
    errors = []

    # 1순위: FLUX.2 Klein 4B (고정 4스텝, 세로 9:16 네이티브 생성)
    try:
        url1 = f"https://api.cloudflare.com/client/v4/accounts/{acc_id}/ai/run/@cf/black-forest-labs/flux-2-klein-4b"
        files = {
            "prompt": (None, prompt),
            "width": (None, "576"),
            "height": (None, "1024"),
        }
        r = requests.post(url1, headers=headers, files=files, timeout=90)
        if r.ok:
            if "image/" in r.headers.get("content-type", ""):
                with open(out_path, "wb") as f:
                    f.write(r.content)
                return out_path
            b64 = r.json().get("result", {}).get("image")
            if b64:
                with open(out_path, "wb") as f:
                    f.write(base64.b64decode(b64))
                return out_path
        errors.append(f"FLUX.2({r.status_code}): {r.text[:180]}")
    except Exception as e:
        errors.append(f"FLUX.2 예외: {e}")

    # 2순위: FLUX.1 Schnell
    try:
        url2 = f"https://api.cloudflare.com/client/v4/accounts/{acc_id}/ai/run/@cf/black-forest-labs/flux-1-schnell"
        r2 = requests.post(url2, headers=headers, json={"prompt": prompt, "steps": 6}, timeout=90)
        if r2.ok:
            if "image/" in r2.headers.get("content-type", ""):
                with open(out_path, "wb") as f:
                    f.write(r2.content)
                return out_path
            b64 = r2.json().get("result", {}).get("image")
            if b64:
                with open(out_path, "wb") as f:
                    f.write(base64.b64decode(b64))
                return out_path
        errors.append(f"FLUX.1({r2.status_code}): {r2.text[:180]}")
    except Exception as e:
        errors.append(f"FLUX.1 예외: {e}")

    raise RuntimeError(
        "❌ Cloudflare AI 이미지 생성 실패! (Workers AI 'Edit' 권한을 확인하세요)\n" + "\n".join(errors)
    )


def get_duration(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", path],
        text=True,
    ).strip()
    return float(out)


async def generate_snappy_audio(narration, mood, idx):
    raw_mp3 = f"audio_{idx}_raw.mp3"
    clean_wav = f"audio_{idx}.wav"
    speech = narration.replace("*", "").strip()

    rate = "+20%" if mood == "fun" else "+17%"
    pitch = "+7Hz" if mood == "fun" else "+4Hz"

    try:
        comm = edge_tts.Communicate(speech, voice="ko-KR-HyunsuMultilingualNeural", rate=rate, pitch=pitch)
        await comm.save(raw_mp3)
    except Exception:
        comm = edge_tts.Communicate(speech, voice="ko-KR-InJoonNeural", rate=rate, pitch=pitch)
        await comm.save(raw_mp3)

    subprocess.run([
        "ffmpeg", "-y", "-i", raw_mp3,
        "-af", "silenceremove=start_periods=1:start_silence=0.01:start_threshold=-42dB,areverse,silenceremove=start_periods=1:start_silence=0.05:start_threshold=-42dB,areverse,aresample=44100",
        "-ac", "2", clean_wav
    ], check=True)
    return clean_wav, get_duration(clean_wav)


def render_scene_video(media_path, dur, idx, mood, is_climax=False):
    out_path = f"scene_{idx}.mp4"
    frames = max(24, int(round(dur * 30)))

    motion_type = idx % 4
    if motion_type == 0:
        zp = f"zoompan=z='1+0.22*(on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30"
    elif motion_type == 1:
        zp = f"zoompan=z='1.22-0.22*(on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30"
    elif motion_type == 2:
        zp = f"zoompan=z='1.20':x='(iw-iw/zoom)*min(1,on/{frames})':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30"
    else:
        zp = f"zoompan=z='1.20':x='(iw-iw/zoom)*(1-min(1,on/{frames}))':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30"

    if mood == "fun":
        grade = "eq=contrast=1.08:saturation=1.22:brightness=0.02"
    elif mood == "epic":
        grade = "eq=contrast=1.12:saturation=1.16:brightness=-0.01,vignette=PI/8"
    else:
        grade = "eq=contrast=1.12:saturation=1.08:brightness=-0.04,vignette=PI/6"

    flash = ",fade=t=in:st=0:d=0.06:color=white" if is_climax else ""
    vf = (
        "scale=2160:3840:force_original_aspect_ratio=increase:flags=lanczos,"
        "crop=2160:3840,"
        f"{zp},setsar=1,{grade}{flash}"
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
        raise RuntimeError("빈 오디오 파일")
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


def prepare_studio_audio(mood):
    sfx_sources = {
        "sfx_boom.wav": ("https://assets.mixkit.co/active_storage/sfx/2908/2908-preview.mp3", 2.0, True),
        "sfx_pop.wav": ("https://assets.mixkit.co/active_storage/sfx/2356/2356-preview.mp3", 0.5, True),
        "sfx_whoosh.wav": ("https://assets.mixkit.co/active_storage/sfx/1490/1490-preview.mp3", 0.7, True),
        "sfx_ding.wav": ("https://assets.mixkit.co/active_storage/sfx/586/586-preview.mp3", 1.1, True),
    }
    for fname, (url, max_s, trim_s) in sfx_sources.items():
        try:
            download_audio_to_wav(url, fname, max_sec=max_s, trim_silence=trim_s)
        except Exception:
            sr = 44100
            arr = [math.sin(2 * math.pi * 880 * (i / sr)) * math.exp(-(i / sr) * 8) * 0.7 for i in range(int(sr * 0.35))]
            write_wav(fname, arr, sr)

    if os.path.exists("bgm.mp3"):
        subprocess.run(["ffmpeg", "-y", "-i", "bgm.mp3", "-ar", "44100", "-ac", "2", "bgm_ready.wav"], check=True)
        return "bgm_ready.wav"

    if mood == "fun":
        bgm_urls = [
            "https://assets.mixkit.co/music/130/130.mp3",
            "https://assets.mixkit.co/music/32/32.mp3",
            "https://assets.mixkit.co/music/10/10.mp3",
        ]
    else:
        bgm_urls = [
            "https://assets.mixkit.co/music/132/132.mp3",
            "https://assets.mixkit.co/music/239/239.mp3",
            "https://assets.mixkit.co/music/736/736.mp3",
        ]
    bgm_urls.append("https://files.freemusicarchive.org/storage-freemusicarchive-org/tracks/0BJeQ5LxFZFAwUdexbeR3sVentOpAZSevoDgzTPc.mp3")

    for b_url in bgm_urls:
        try:
            download_audio_to_wav(b_url, "bgm_ready.wav", trim_silence=False)
            print(f"장르 맞춤 BGM 적용 완료 ({mood}): {b_url}")
            return "bgm_ready.wav"
        except Exception:
            pass

    sr = 44100
    arr = [
        math.sin(2 * math.pi * 1200 * (i / sr % 0.5)) * math.exp(-(i / sr % 0.5) * 45) * 0.3
        + math.sin(2 * math.pi * 110 * (i / sr)) * math.exp(-(i / sr % 0.5) * 6) * 0.4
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


def split_caption_chunks(text, max_chars=8):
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
Style: TopTitle,{title_font},84,&H00FFFFFF,&H000000FF,&H00000000,&H90000000,0,0,0,0,100,100,0,0,1,7,3,8,50,50,86,1
Style: MainSub,{sub_font},88,&H00FFFFFF,&H000000FF,&H00000000,&H90000000,0,0,0,0,100,100,0,0,1,8,3,2,55,55,440,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    top_text = f"{{\\c&HFFFFFF&}}{clean1}\\N{{\\c&H00E6FF&}}{clean2}"
    lines.append(f"Dialogue: 1,0:00:00.00,{cs_to_ass(total_cs)},TopTitle,,0,0,0,,{top_text}\n")

    cur_sec = 0.0
    prev_end_cs = 0
    for text, hw, dur in scene_data:
        chunks = split_caption_chunks(text, max_chars=8)
        weights = [max(1, len(c.replace(" ", ""))) for c in chunks]
        total_w = sum(weights)

        scene_start_cs = int(round(cur_sec * 100))
        scene_end_cs = int(round((cur_sec + dur) * 100))
        t_ptr = cur_sec
        any_highlighted = False
        entries = []

        for idx_c, (c, w) in enumerate(zip(chunks, weights)):
            c_dur = dur * (w / total_w)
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


def build_final_video(scene_videos, audio_files, scene_starts, total_dur, mood, bgm_path, ass_path="subs.ass", output_path="final_shorts.mp4"):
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
    open_sfx = "sfx_pop.wav" if mood == "fun" else "sfx_boom.wav"

    cmd = [
        "ffmpeg", "-y",
        "-i", "video_merged.mp4",
        "-i", "voice_full.wav",
        "-stream_loop", "-1", "-i", bgm_path,
        "-i", open_sfx,
        "-f", "lavfi", "-t", f"{total_dur + 0.5:.3f}", "-i", "color=c=0xFFE600:s=1080x6:r=30",
    ]
    filter_parts = [
        "[0:v]drawbox=x=0:y=0:w=1080:h=314:color=black@0.72:t=fill,"
        "drawbox=x=0:y=314:w=1080:h=6:color=0x333333@0.85:t=fill[vbase]",
        f"[vbase][4:v]overlay=x='-1080+1080*(t/{total_dur:.3f})':y=314:shortest=1,subtitles=filename={ass_path}:fontsdir=.[vout]",
        "[1:a]aresample=44100,aformat=channel_layouts=stereo,volume=1.60[voice]",
        "[2:a]aresample=44100,aformat=channel_layouts=stereo,volume=0.19[bgm]",
        "[3:a]aresample=44100,aformat=channel_layouts=stereo,volume=0.82[open_sfx]",
    ]
    mix_labels = ["[voice]", "[bgm]", "[open_sfx]"]
    input_idx = 5

    for s_idx, start_sec in enumerate(scene_starts[1:], start=1):
        ms = int(round(start_sec * 1000))
        if s_idx == len(scene_starts) - 2 or s_idx == len(scene_starts) - 1:
            cmd.extend(["-i", "sfx_ding.wav"])
            filter_parts.append(
                f"[{input_idx}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={ms}|{ms},volume=0.62[sfx{s_idx}]"
            )
        else:
            cmd.extend(["-i", "sfx_whoosh.wav"])
            filter_parts.append(
                f"[{input_idx}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={ms}|{ms},volume=0.72[sfx{s_idx}]"
            )
        mix_labels.append(f"[sfx{s_idx}]")
        input_idx += 1

    filter_parts.append(
        "".join(mix_labels) + f"amix=inputs={len(mix_labels)}:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.95[aout]"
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
            "tags": ["Shorts", "쇼츠", "유머", "지식", "추천"],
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
    print("0. 폰트 장착 중...")
    font_map = download_fonts()

    print("1. 제미나이 v6 전 장르 랜덤 대본 생성 중...")
    plan = generate_script()
    print("제목:", plan["title"], f"(분위기: {plan['mood']})")
    print("화풍:", plan["visual_style"])

    bgm_path = prepare_studio_audio(plan["mood"])

    scene_videos = []
    audio_files = []
    scene_data = []
    scene_starts = []
    cur_sec = 0.0
    total_scenes = len(plan["scenes"])

    for idx, sc in enumerate(plan["scenes"]):
        print(f"2-{idx+1}. AI 이미지 생성: {sc['image_prompt']}")
        full_prompt = f"{plan['visual_style']}, {sc['image_prompt']}, vertical 9:16 portrait composition, no text, no words, no watermark"
        m_path = generate_cloudflare_image(full_prompt, idx)
        a_path, dur = asyncio.run(generate_snappy_audio(sc["narration"], plan["mood"], idx))
        v_path = render_scene_video(m_path, dur, idx, plan["mood"], is_climax=(idx == total_scenes - 2))

        scene_starts.append(cur_sec)
        cur_sec += dur
        scene_videos.append(v_path)
        audio_files.append(a_path)
        scene_data.append((sc["narration"], sc["highlight_word"], dur))

    print(f"3. 도현체+검은고딕 무겹침 자막 생성 중 (총 {cur_sec:.1f}초)...")
    create_ass_subtitles(plan["hook_line_1"], plan["hook_line_2"], scene_data, cur_sec, font_map)

    print("4. 진행바 + 효과음 + BGM 최종 v6 렌더링 중...")
    build_final_video(scene_videos, audio_files, scene_starts, cur_sec, plan["mood"], bgm_path)

    print("5. 유튜브 업로드 중...")
    upload_to_youtube("final_shorts.mp4", plan["title"], plan["description"])
