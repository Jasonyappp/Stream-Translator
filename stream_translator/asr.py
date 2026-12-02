"""语音识别：云端 Groq Whisper，或本地 faster-whisper。"""
import io
import re
import wave

import numpy as np

RATE = 16000

# Whisper 在没人说话或只有音乐时常会"脑补"出这些句子，直接丢掉
HALLUCINATIONS = [
    "ご視聴ありがとうございました",
    "ご視聴ありがとうございます",
    "チャンネル登録",
    "最後までご視聴",
    "字幕作成",
    "Thank you for watching",
]


def clean_text(text: str) -> str:
    text = (text or "").strip()
    if not text:
        return ""
    if any(text == h or (len(text) <= len(h) + 4 and h in text) for h in HALLUCINATIONS):
        return ""
    # 同一个字或词无限重复（典型的幻觉）：缩成三次
    text = re.sub(r"(.{1,6}?)\1{4,}", r"\1\1\1", text)
    # 只剩标点、音符之类
    if not re.search(r"[\w぀-ヿ一-鿿]", text):
        return ""
    return text


def to_wav_bytes(audio: np.ndarray) -> bytes:
    pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


class GroqASR:
    """云端识别，几乎不吃电脑性能。"""

    def __init__(self, api_key: str, model: str, language: str):
        from openai import OpenAI

        self.client = OpenAI(api_key=api_key, base_url="https://api.groq.com/openai/v1")
        self.model = model
        self.language = language

    def transcribe(self, audio: np.ndarray, prompt: str = "") -> str:
        kwargs = dict(
            model=self.model,
            file=("audio.wav", to_wav_bytes(audio), "audio/wav"),
            language=self.language,
            response_format="json",
            temperature=0.0,
        )
        if prompt:
            kwargs["prompt"] = prompt[-150:]
        result = self.client.audio.transcriptions.create(**kwargs)
        return clean_text(getattr(result, "text", ""))


class LocalASR:
    """本地识别（faster-whisper）。显卡不够会自动退回 CPU。"""

    def __init__(self, model_size: str, device: str, language: str):
        from faster_whisper import WhisperModel

        self._WhisperModel = WhisperModel
        self.model_size = model_size
        self.language = language
        self.model = None
        tries = []
        if device in ("auto", "cuda"):
            tries.append(("cuda", "int8"))
        if device in ("auto", "cpu"):
            tries.append(("cpu", "int8"))
        last_error = None
        for dev, compute in tries:
            try:
                self.model = WhisperModel(model_size, device=dev, compute_type=compute)
                self.device = dev
                break
            except Exception as e:  # 缺 CUDA 库、显存不足等
                last_error = e
        if self.model is None:
            raise RuntimeError(f"本地模型加载失败：{last_error}")

    def _run(self, audio, prompt):
        segments, _ = self.model.transcribe(
            audio,
            language=self.language,
            beam_size=1,
            vad_filter=True,
            condition_on_previous_text=False,
            initial_prompt=prompt[-150:] or None,
        )
        return clean_text("".join(s.text for s in segments))

    def transcribe(self, audio: np.ndarray, prompt: str = "") -> str:
        try:
            return self._run(audio, prompt)
        except Exception:
            if self.device != "cuda":
                raise
            # 显卡模式在真正识别时才发现缺 cublas/cudnn 等库：换成 CPU 继续
            self.model = self._WhisperModel(self.model_size, device="cpu", compute_type="int8")
            self.device = "cpu"
            return self._run(audio, prompt)


class FallbackASR:
    """先用 Groq；免费次数用完（429）时，如果装了本地识别就自动切过去。"""

    def __init__(self, cfg):
        self.cfg = cfg
        self.cloud = GroqASR(cfg.groq_api_key, cfg.asr_model, cfg.source_lang)
        self.local = None
        self.using_local = False

    @staticmethod
    def local_available() -> bool:
        try:
            import faster_whisper  # noqa: F401

            return True
        except ImportError:
            return False

    def transcribe(self, audio: np.ndarray, prompt: str = "") -> str:
        if not self.using_local:
            try:
                return self.cloud.transcribe(audio, prompt)
            except Exception as e:
                if getattr(e, "status_code", None) != 429 or not self.local_available():
                    raise
                self.local = LocalASR(self.cfg.local_model, self.cfg.local_device,
                                      self.cfg.source_lang)
                self.using_local = True
        return self.local.transcribe(audio, prompt)


def build_asr(cfg):
    if cfg.asr_backend == "local":
        return LocalASR(cfg.local_model, cfg.local_device, cfg.source_lang)
    return FallbackASR(cfg)
