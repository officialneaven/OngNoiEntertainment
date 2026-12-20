"""Dịch vụ giọng đọc VieNeu-TTS chạy tại máy, phục vụ app Góc của Ông.

Cài (một lần, Python 3.11, ở thư mục gốc repo):
    uv venv --python 3.11 .venv-tts
    uv pip install --python .venv-tts/Scripts/python.exe vieneu==3.8.8 "tokenizers<1"

Chạy (hoặc bấm webapp/run-tts.bat):
    .venv-tts\\Scripts\\python.exe -m uvicorn tts_service:app --host 127.0.0.1 --port 8013

App chính gọi dịch vụ này qua /api/tts/*. Dịch vụ tắt thì app dùng giọng trình duyệt.
"""
import os
from pathlib import Path
from threading import Lock

import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

SAMPLE_RATE = 48000
DEFAULT_VOICE = os.getenv("VIENEU_VOICE", "Thiện Minh")

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
_engine = None
_voice_names = None
_lock = Lock()


_HERE = Path(__file__).resolve().parent
_MODEL_DIR = _HERE / "models" / "vieneu"
_CODEC_DIR = _HERE / "models" / "codec"
_ONNX_DIR = _MODEL_DIR / "onnx_update"


def engine():
    global _engine
    if _engine is None:
        from vieneu import Vieneu
        kwargs = {"precision": os.getenv("VIENEU_PRECISION", "fp32")}
        if _MODEL_DIR.is_dir() and _ONNX_DIR.is_dir():
            kwargs["backbone_repo"] = str(_MODEL_DIR)
            kwargs["onnx_dir"] = str(_ONNX_DIR)
        if _CODEC_DIR.is_dir():
            kwargs["codec_dir"] = str(_CODEC_DIR)
        try:
            _engine = Vieneu(**kwargs)
        except Exception:
            _engine = Vieneu()
    return _engine


def voice_names():
    global _voice_names
    if _voice_names is None:
        rows = []
        for item in engine().list_preset_voices():
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                rows.append({"id": str(item[1]), "name": str(item[0])})
            else:
                rows.append({"id": str(item), "name": str(item)})
        _voice_names = rows
    return _voice_names


class Speak(BaseModel):
    text: str = Field(min_length=1, max_length=600)
    voice: str = Field(default="", max_length=80)


@app.get("/voices")
def voices():
    rows = voice_names()
    default = DEFAULT_VOICE if any(row["id"] == DEFAULT_VOICE for row in rows) else rows[0]["id"]
    return {"default": default, "sampleRate": SAMPLE_RATE, "voices": rows}


@app.post("/stream")
def stream(body: Speak):
    tts = engine()
    voice = body.voice.strip() or DEFAULT_VOICE
    if not any(row["id"] == voice for row in voice_names()):
        raise HTTPException(400, "Không có giọng đọc này.")
    text = " ".join(body.text.split())
    if not text:
        raise HTTPException(400, "Thiếu nội dung để đọc.")

    def chunks():
        # Một mô hình, một câu tại một thời điểm: giữ khóa suốt lúc tạo âm thanh.
        with _lock:
            for chunk in tts.infer_stream(text, voice=voice):
                samples = np.clip(np.asarray(chunk, dtype=np.float32), -1, 1)
                yield (samples * 32767).astype("<i2").tobytes()

    return StreamingResponse(
        chunks(),
        media_type="application/octet-stream",
        headers={"X-Sample-Rate": str(SAMPLE_RATE), "Cache-Control": "no-store"},
    )
