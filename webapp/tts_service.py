"""Dịch vụ giọng đọc VieNeu-TTS chạy tại máy, phục vụ app Góc của Ông.

Cài (một lần, Python 3.11, ở thư mục gốc repo):
    uv venv --python 3.11 .venv-tts
    uv pip install --python .venv-tts/Scripts/python.exe vieneu==3.8.8 "tokenizers<1"

Chạy (hoặc bấm webapp/run-tts.bat):
    .venv-tts\\Scripts\\python.exe -m uvicorn tts_service:app --host 127.0.0.1 --port 8013

App chính gọi dịch vụ này qua /api/tts/*. Dịch vụ tắt thì app dùng giọng trình duyệt.
"""
import asyncio
import os
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Lock, Thread

import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

# Khoảng nghỉ giữa các chunk (user yêu cầu: minor 0.75, sentence 1.0, para 2.0)
try:
    import vieneu_utils.core_utils as _cu
    _cu.V3_GAP_SILENCE = {"para": 2.0, "sentence": 1.0, "minor": 0.75}
except Exception:
    pass

SAMPLE_RATE = 48000
DEFAULT_VOICE = os.getenv("VIENEU_VOICE", "Đức Trí")

# Giọng trầm nam miền Bắc, phong cách kể chuyện/đọc truyện (ẩn giọng nữ, tin tức, miền Nam và miền Trung).
KEEP_VOICES = (
    "Đức Trí",
    "Thiện Minh",
    "Thiền Tâm Đức",
    "Thanh Bình",
    "Hải Đăng",
    "Phạm Tuyên",
    "Xuân Vĩnh",
    "Quốc Tuấn",
)

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
_engine = None
_voice_names = None
_engine_lock = Lock()
_voice_lock = Lock()
_inference_lock = Lock()

_jobs: Queue = Queue()
_worker_started = False
_worker_lock = Lock()


_HERE = Path(__file__).resolve().parent
_MODEL_DIR = _HERE / "models" / "vieneu"
_CODEC_DIR = _HERE / "models" / "codec"
_ONNX_DIR = _MODEL_DIR / "onnx_update"


def _threads():
    """Số luồng ONNX. Không đặt thì lấy theo hạn mức CPU của máy (cgroup).

    8 luồng trên máy chỉ được 1-2 nhân sẽ tranh nhau và chậm hơn hẳn.
    """
    value = os.getenv("VIENEU_THREADS", "").strip()
    if value.isdigit() and int(value) > 0:
        return int(value)
    try:
        quota, period = Path("/sys/fs/cgroup/cpu.max").read_text().split()
        if quota != "max":
            return max(1, min(8, round(int(quota) / int(period))))
    except Exception:
        pass
    return 0


def engine():
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                from vieneu import Vieneu
                precision = os.getenv("VIENEU_PRECISION", "fp32")
                kwargs = {"precision": precision}
                threads = _threads()
                if threads:
                    kwargs["threads"] = threads
                int8_dir = _MODEL_DIR / "onnx_int8"
                if precision == "int8" and (int8_dir / "vieneu_prefill.onnx").is_file():
                    onnx_dir = int8_dir
                else:
                    onnx_dir = _ONNX_DIR
                if _MODEL_DIR.is_dir() and onnx_dir.is_dir():
                    kwargs["backbone_repo"] = str(_MODEL_DIR)
                    kwargs["onnx_dir"] = str(onnx_dir)
                if _CODEC_DIR.is_dir():
                    kwargs["codec_dir"] = str(_CODEC_DIR)
                try:
                    loaded = Vieneu(**kwargs)
                except Exception:
                    loaded = Vieneu()
                _engine = loaded
    return _engine


def voice_names():
    global _voice_names
    if _voice_names is None:
        with _voice_lock:
            if _voice_names is None:
                rows = []
                for item in engine().list_preset_voices():
                    if isinstance(item, (list, tuple)) and len(item) >= 2:
                        rows.append({"id": str(item[1]), "name": str(item[0])})
                    else:
                        rows.append({"id": str(item), "name": str(item)})
                by_id = {row["id"]: row for row in rows}
                _voice_names = [by_id[name] for name in KEEP_VOICES if name in by_id]
    return _voice_names


def _default_voice(rows):
    return DEFAULT_VOICE if any(row["id"] == DEFAULT_VOICE for row in rows) else (rows[0]["id"] if rows else DEFAULT_VOICE)


class Speak(BaseModel):
    text: str = Field(min_length=1, max_length=600)
    voice: str = Field(default="", max_length=80)


class _Job:
    """One queued sentence. The worker owns the inference lock for the whole run."""

    __slots__ = ("text", "voice", "chunks", "cancelled")

    def __init__(self, text: str, voice: str):
        self.text = text
        self.voice = voice
        self.chunks: Queue = Queue()
        self.cancelled = Event()


def _run_job(job: _Job) -> None:
    try:
        if job.cancelled.is_set():
            return
        tts = engine()
        with _inference_lock:
            if job.cancelled.is_set():
                return
            stream = None
            try:
                stream = tts.infer_stream(job.text, voice=job.voice)
                for chunk in stream:
                    # Stop at the next yielded chunk if the browser moved on (voice change/stop).
                    if job.cancelled.is_set():
                        break
                    samples = np.clip(np.asarray(chunk, dtype=np.float32), -1, 1)
                    job.chunks.put((samples * 32767).astype("<i2").tobytes())
            finally:
                close = getattr(stream, "close", None)
                if close is not None:
                    try:
                        close()
                    except Exception:
                        pass
    except Exception as exc:
        job.chunks.put(exc)
    finally:
        job.chunks.put(None)


def _worker() -> None:
    while True:
        job = _jobs.get()
        try:
            _run_job(job)
        finally:
            _jobs.task_done()


def _enqueue(job: _Job) -> None:
    global _worker_started
    with _worker_lock:
        if not _worker_started:
            Thread(target=_worker, name="vieneu-tts", daemon=True).start()
            _worker_started = True
    _jobs.put(job)


@app.get("/voices")
def voices():
    rows = voice_names()
    return {"default": _default_voice(rows), "sampleRate": SAMPLE_RATE, "voices": rows}


@app.post("/stream")
async def stream(body: Speak):
    rows = await asyncio.to_thread(voice_names)
    voice = body.voice.strip() or _default_voice(rows)
    if not any(row["id"] == voice for row in rows):
        raise HTTPException(400, "Không có giọng đọc này.")
    text = " ".join(body.text.split())
    if not text:
        raise HTTPException(400, "Thiếu nội dung để đọc.")

    job = _Job(text, voice)
    _enqueue(job)

    async def chunks():
        try:
            while True:
                try:
                    item = job.chunks.get_nowait()
                except Empty:
                    await asyncio.sleep(0.02)
                    continue
                if item is None:
                    break
                if isinstance(item, Exception):
                    raise item
                yield item
        finally:
            # Browser disconnected or moved to another voice: let the worker drop this job.
            job.cancelled.set()
            while True:
                try:
                    job.chunks.get_nowait()
                except Empty:
                    break

    def cancel():
        job.cancelled.set()

    return StreamingResponse(
        chunks(),
        media_type="application/octet-stream",
        headers={"X-Sample-Rate": str(SAMPLE_RATE), "Cache-Control": "no-store"},
        background=BackgroundTask(cancel),
    )
