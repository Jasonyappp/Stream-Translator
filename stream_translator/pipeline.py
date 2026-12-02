"""把 断句 → 识别 → 翻译 串起来，在后台线程运行，结果通过回调交给字幕窗。"""
import queue
import threading
import time

import numpy as np

RATE = 16000
MAX_MERGED_S = 20  # 合并后单次请求最长秒数


class Pipeline:
    def __init__(self, cfg, asr, translator, on_result, on_status):
        self.cfg = cfg
        self.asr = asr
        self.translator = translator
        self.on_result = on_result  # (原文, 译文)
        self.on_status = on_status  # (提示文字)
        self.segments = queue.Queue()
        self._stop = threading.Event()
        self._last_request = 0.0
        self._prompt = ""
        # 本地识别没有次数限制，只需照顾翻译模型每分钟 30 次的上限（2 秒一次）
        self.min_interval = (
            cfg.min_request_interval if cfg.asr_backend == "groq" else cfg.local_min_interval
        )

    def add_segment(self, audio: np.ndarray):
        self.segments.put(audio)

    def _take_batch(self):
        """等到可以发请求时，把排队的所有句子拼成一段，减少请求次数。"""
        first = self.segments.get()
        if first is None:
            return None
        wait = self.min_interval - (time.time() - self._last_request)
        if wait > 0:
            self._stop.wait(wait)
        parts = [first]
        total = len(first)
        gap = np.zeros(int(RATE * 0.25), dtype=np.float32)
        while total < RATE * MAX_MERGED_S:
            try:
                nxt = self.segments.get_nowait()
            except queue.Empty:
                break
            if nxt is None:
                self._stop.set()
                break
            parts.extend([gap, nxt])
            total += len(gap) + len(nxt)
        return np.concatenate(parts)

    def _run(self):
        while not self._stop.is_set():
            audio = self._take_batch()
            if audio is None:
                break
            self._last_request = time.time()
            try:
                text = self.asr.transcribe(audio, prompt=self._prompt)
            except Exception as e:
                self.on_status(f"识别出错：{_short(e)}")
                continue
            if not text:
                continue
            self._prompt = (self._prompt + text)[-150:]
            try:
                translated = self.translator.translate(text)
                self.on_result(text, translated)
                notes = []
                if getattr(self.asr, "using_local", False):
                    notes.append("识别：Groq 次数已用完，正在用本地识别")
                if self.translator.last_model == "google":
                    notes.append("翻译：免费大模型额度已用完，正在用谷歌翻译保底")
                if notes:
                    self.on_status("；".join(notes))
            except Exception as e:
                self.on_result(text, "")
                self.on_status(f"翻译出错：{_short(e)}")

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self._stop.set()
        self.segments.put(None)


def _short(e: Exception) -> str:
    status = getattr(e, "status_code", None)
    if status == 401:
        return "API Key 不对（401）"
    if status == 429:
        return "额度或频率用完了（429），稍后会自动恢复"
    msg = str(e).replace("\n", " ")
    return (f"[{status}] " if status else "") + msg[:120]
