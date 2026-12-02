"""语音识别：云端 Groq Whisper，或本地 faster-whisper。"""
import io
import os
import re
import sys
import wave
from pathlib import Path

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


MODELS_DIR = Path(__file__).resolve().parent.parent / "models"


def add_cuda_dll_paths():
    """Windows 上让 faster-whisper 找到 pip 安装的 NVIDIA 运行库（cuBLAS / cuDNN）。

    pip 装的 nvidia-cublas-cu12、nvidia-cudnn-cu12 会把 DLL 放在
    site-packages/nvidia/<库>/bin 里，但系统默认不会去那里找，必须手动加进搜索路径。
    """
    if os.name != "nt":
        return []
    added = []
    for base in sys.path:
        nvidia = Path(base) / "nvidia"
        if not nvidia.is_dir():
            continue
        for bin_dir in nvidia.glob("*/bin"):
            path = str(bin_dir)
            try:
                os.add_dll_directory(path)
            except (OSError, AttributeError):
                pass
            os.environ["PATH"] = path + os.pathsep + os.environ.get("PATH", "")
            added.append(path)
    return added


class LocalASR:
    """本地识别（faster-whisper）。显卡用不了会自动退回 CPU。"""

    def __init__(self, model_size: str, device: str, language: str):
        add_cuda_dll_paths()
        from faster_whisper import WhisperModel

        self._WhisperModel = WhisperModel
        self.model_size = model_size
        self.language = language
        self.model = None
        self.device = ""
        self.errors = []
        tries = []
        if device in ("auto", "cuda"):
            tries.append("cuda")
        if device in ("auto", "cpu", "cuda"):
            tries.append("cpu")  # 显卡失败时的退路
        for dev in tries:
            try:
                self._load(dev)
                # 先空跑一次：既能预热（第一句字幕不会特别慢），
                # 也能提前发现"能加载但一识别就缺库"的问题
                self._run(np.zeros(RATE, dtype=np.float32), "")
                break
            except Exception as e:  # 缺 CUDA 库、显存不足等
                self.errors.append(f"{dev}: {e}")
                self.model = None
        if self.model is None:
            raise RuntimeError("本地模型加载失败：" + " | ".join(self.errors))

    def _load(self, dev):
        self.model = self._WhisperModel(
            self.model_size,
            device=dev,
            compute_type="int8",
            download_root=str(MODELS_DIR),  # 模型放在项目文件夹里，不占 C 盘
        )
        self.device = dev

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
        except Exception as e:
            if self.device != "cuda":
                raise
            # 显卡中途出问题（比如显存被游戏占满）：换成 CPU 继续
            self.errors.append(f"cuda: {e}")
            self._load("cpu")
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
