"""Speech-to-text adapter.

The default worker image ships without a model: transcript ingestion is the
hermetic path used by the demo, tests and CI. Install ``requirements-asr.txt``
and set ``ASR_BACKEND=whisper`` to transcribe uploaded audio with faster-whisper.
Whisper works on a mixed single channel here, so all segments come back as
``speaker=unknown`` until a diarisation step is added.
"""

from __future__ import annotations

from app.analysis.types import Turn
from app.config import settings


class AsrUnavailable(RuntimeError):
    pass


class WhisperTranscriber:
    def __init__(self, model_name: str = "tiny") -> None:
        self.model_name = model_name
        self._model = None

    def _load(self):
        if self._model is None:
            try:
                from faster_whisper import WhisperModel
            except ImportError as exc:  # pragma: no cover - depends on optional extra
                raise AsrUnavailable(
                    "faster-whisper is not installed (pip install -r requirements-asr.txt)"
                ) from exc
            self._model = WhisperModel(self.model_name, device="cpu", compute_type="int8")
        return self._model

    def transcribe(self, path: str) -> list[Turn]:
        model = self._load()
        raw_segments, _info = model.transcribe(path, beam_size=1, vad_filter=True)
        turns: list[Turn] = []
        for segment in raw_segments:
            text = (segment.text or "").strip()
            if not text:
                continue
            turns.append(
                Turn(
                    speaker="unknown",
                    text=text,
                    start_ms=int(segment.start * 1000),
                    end_ms=int(segment.end * 1000),
                )
            )
        return turns


def transcribe_audio(path: str) -> list[Turn]:
    backend = (settings.asr_backend or "none").lower()
    if backend == "whisper":
        return WhisperTranscriber(settings.whisper_model).transcribe(path)
    raise AsrUnavailable(
        f"ASR backend {settings.asr_backend!r} is not configured; set ASR_BACKEND=whisper"
    )
