"""按说话停顿把连续音频切成一句一句。

用的是带自适应噪声底的能量检测：直播里常有背景音乐，固定阈值会一直判成"在说话"，
所以阈值跟着环境音量走；另外最长 MAX_SEGMENT_S 秒强制切一刀，保证字幕不会卡住。
"""
from collections import deque

import numpy as np

RATE = 16000


class Segmenter:
    def __init__(self, on_segment, silence_ms=600, max_segment_s=8.0, min_segment_s=0.8):
        self.on_segment = on_segment
        self.silence_samples = int(RATE * silence_ms / 1000)
        self.max_samples = int(RATE * max_segment_s)
        self.min_samples = int(RATE * min_segment_s)
        self.pre_roll = int(RATE * 0.3)  # 开口前多留 0.3 秒，避免吃掉第一个音

        self.noise_floor = 0.003
        self.recent_rms = deque(maxlen=500)  # 约 15 秒的音量记录（每块 ~30ms）
        self.buffer = []
        self.buffered = 0
        self.history = np.zeros(0, dtype=np.float32)
        self.speaking = False
        self.silent_run = 0
        self.voiced = 0

    def _is_voice(self, rms: float) -> bool:
        return rms > max(self.noise_floor * 3.0, 0.006)

    def feed(self, chunk: np.ndarray):
        if len(chunk) == 0:
            return
        rms = float(np.sqrt(np.mean(chunk * chunk)))
        self.recent_rms.append(rms)
        if len(self.recent_rms) >= 20:
            # 噪声底 = 最近 15 秒里最安静的那部分音量（背景音乐会被算进底噪）
            self.noise_floor = float(np.percentile(self.recent_rms, 10))
        voice = self._is_voice(rms)

        if not self.speaking:
            self.history = np.concatenate([self.history, chunk])[-self.pre_roll:]
            if voice:
                self.speaking = True
                self.buffer = [self.history.copy()]
                self.buffered = len(self.history)
                self.silent_run = 0
                self.voiced = len(chunk)
            return

        self.buffer.append(chunk)
        self.buffered += len(chunk)
        if voice:
            self.silent_run = 0
            self.voiced += len(chunk)
        else:
            self.silent_run += len(chunk)

        if self.silent_run >= self.silence_samples:
            self._flush(trim_silence=True)
        elif self.buffered >= self.max_samples:
            self._flush(trim_silence=False, keep_speaking=True)

    def _flush(self, trim_silence: bool, keep_speaking: bool = False):
        audio = np.concatenate(self.buffer) if self.buffer else np.zeros(0, np.float32)
        if trim_silence and self.silent_run > 0:
            keep_tail = int(RATE * 0.2)
            cut = max(0, self.silent_run - keep_tail)
            if cut:
                audio = audio[:-cut]
        if self.voiced >= self.min_samples:
            self.on_segment(audio)
        self.buffer = []
        self.buffered = 0
        self.silent_run = 0
        self.voiced = 0
        self.speaking = keep_speaking
        self.history = np.zeros(0, dtype=np.float32)

    def flush(self):
        if self.speaking:
            self._flush(trim_silence=True)
