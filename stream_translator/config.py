"""从 .env 读取配置。所有设置都有默认值，只有 API Key 必须自己填。"""
import os
from dataclasses import dataclass, field
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except ImportError:  # 没装 python-dotenv 时直接读环境变量
    pass


def _get(name: str, default: str = "") -> str:
    value = os.getenv(name, "").strip()
    return value if value else default


def _bool(name: str, default: bool) -> bool:
    raw = _get(name, "true" if default else "false").lower()
    return raw in ("1", "true", "yes", "on")


GROQ_BASE_URL = "https://api.groq.com/openai/v1"


@dataclass
class Config:
    # ---- 语音识别 ----
    asr_backend: str = field(default_factory=lambda: _get("ASR_BACKEND", "groq"))  # groq / local
    groq_api_key: str = field(default_factory=lambda: _get("GROQ_API_KEY"))
    asr_model: str = field(default_factory=lambda: _get("ASR_MODEL", "whisper-large-v3-turbo"))
    source_lang: str = field(default_factory=lambda: _get("SOURCE_LANG", "ja"))
    # 两次云端识别请求之间至少隔几秒（免费额度每分钟 20 次）
    min_request_interval: float = field(
        default_factory=lambda: float(_get("MIN_REQUEST_INTERVAL", "6"))
    )

    # ---- 本地识别（ASR_BACKEND=local 时用）----
    local_model: str = field(default_factory=lambda: _get("LOCAL_MODEL", "small"))
    # 本地识别时两次识别+翻译之间最少间隔几秒（翻译免费额度每分钟 30 次）
    local_min_interval: float = field(
        default_factory=lambda: float(_get("LOCAL_MIN_INTERVAL", "2"))
    )
    local_device: str = field(default_factory=lambda: _get("LOCAL_DEVICE", "cpu"))  # cpu / cuda / auto

    # ---- 翻译 ----
    translate_base_url: str = field(
        default_factory=lambda: _get("TRANSLATE_BASE_URL", GROQ_BASE_URL)
    )
    translate_api_key: str = field(default_factory=lambda: _get("TRANSLATE_API_KEY"))
    # 逗号分隔，按顺序尝试；前一个额度用完或出错就换下一个
    translate_models: list = field(
        default_factory=lambda: [
            m.strip()
            for m in _get(
                "TRANSLATE_MODELS", "qwen/qwen3.8-27b,openai/gpt-oss-120b,openai/gpt-oss-20b"
            ).split(",")
            if m.strip()
        ]
    )
    target_lang: str = field(default_factory=lambda: _get("TARGET_LANG", "简体中文"))

    # ---- 断句 ----
    silence_ms: int = field(default_factory=lambda: int(_get("SILENCE_MS", "600")))
    max_segment_s: float = field(default_factory=lambda: float(_get("MAX_SEGMENT_S", "8")))
    min_segment_s: float = field(default_factory=lambda: float(_get("MIN_SEGMENT_S", "0.8")))

    # ---- 字幕窗 ----
    font_size: int = field(default_factory=lambda: int(_get("FONT_SIZE", "22")))
    window_alpha: float = field(default_factory=lambda: float(_get("WINDOW_ALPHA", "0.85")))
    window_width: int = field(default_factory=lambda: int(_get("WINDOW_WIDTH", "900")))
    # none = 无框，只有带描边的文字；box = 黑色半透明背景框
    background: str = field(default_factory=lambda: _get("BACKGROUND", "none").lower())
    show_original: bool = field(default_factory=lambda: _bool("SHOW_ORIGINAL", True))
    history_lines: int = field(default_factory=lambda: int(_get("HISTORY_LINES", "2")))

    def __post_init__(self):
        if not self.translate_api_key and self.translate_base_url.rstrip("/") == GROQ_BASE_URL:
            self.translate_api_key = self.groq_api_key

    def check(self) -> list:
        """返回配置问题列表（中文），空列表表示没问题。"""
        problems = []
        if self.asr_backend not in ("groq", "local"):
            problems.append(f"ASR_BACKEND 只能是 groq 或 local，现在是 {self.asr_backend!r}")
        if self.asr_backend == "groq" and not self.groq_api_key:
            problems.append("没有填写 GROQ_API_KEY（在 .env 文件里）")
        if not self.translate_api_key:
            problems.append("没有填写翻译用的 API Key（TRANSLATE_API_KEY 或 GROQ_API_KEY）")
        if not self.translate_models:
            problems.append("TRANSLATE_MODELS 为空")
        return problems
