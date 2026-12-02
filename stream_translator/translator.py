"""用大模型把识别出的原文翻成目标语言。兼容任何 OpenAI 格式的 API。"""
import re
import time
from collections import deque

# 提示词尽量短：免费额度按 token 计算，每句都会带上它
SYSTEM_PROMPT = """把{src}直播语音识别文本译成口语化的{tgt}。只输出译文；保留语气；识别错字按上下文猜；专有名词用常见译名，不确定就保留原文。"""

LANG_NAMES = {"ja": "日语", "en": "英语", "zh": "中文", "ko": "韩语"}


def google_code(target_lang: str) -> str:
    if "繁" in target_lang:
        return "zh-TW"
    if "中" in target_lang:
        return "zh-CN"
    return {"英语": "en", "日语": "ja", "韩语": "ko"}.get(target_lang, target_lang)


def _retry_after(e) -> float:
    try:
        return min(float(e.response.headers.get("retry-after")), 3600.0)
    except Exception:
        return 0.0


def strip_reasoning(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    return text.strip().strip('"“”「」')


class Translator:
    def __init__(self, base_url, api_key, models, source_lang, target_lang, context_lines=2):
        from openai import OpenAI

        self.client = OpenAI(api_key=api_key, base_url=base_url, max_retries=0, timeout=20)
        self.models = list(models)
        self.cooldown = {}  # 模型 -> 可以再次使用的时间戳
        self.source_lang = source_lang
        self.google_target = google_code(target_lang)
        self.system = SYSTEM_PROMPT.format(
            src=LANG_NAMES.get(source_lang, source_lang), tgt=target_lang
        )
        self.context = deque(maxlen=context_lines)
        self.last_model = ""
        self.no_reasoning_param = set()  # 不支持推理参数的模型

    def _messages(self, text):
        msgs = [{"role": "system", "content": self.system}]
        if self.context:
            ctx = " / ".join(s for s, _ in self.context)
            msgs.append({"role": "system", "content": f"前文（不用翻译）：{ctx}"})
        msgs.append({"role": "user", "content": text})
        return msgs

    def _call(self, model, text):
        kwargs = dict(model=model, messages=self._messages(text), temperature=0.3, max_tokens=200)
        if model in self.no_reasoning_param:
            pass
        elif "gpt-oss" in model:
            kwargs["reasoning_effort"] = "low"
        elif "qwen" in model:
            kwargs["extra_body"] = {"reasoning_effort": "none"}
        try:
            resp = self.client.chat.completions.create(**kwargs)
        except Exception as e:
            # 有的模型不认识推理参数：去掉再试一次
            if getattr(e, "status_code", None) == 400 and (
                "reasoning_effort" in kwargs or "extra_body" in kwargs
            ):
                kwargs.pop("reasoning_effort", None)
                kwargs.pop("extra_body", None)
                self.no_reasoning_param.add(model)
                resp = self.client.chat.completions.create(**kwargs)
            else:
                raise
        return strip_reasoning(resp.choices[0].message.content)

    def translate(self, text: str) -> str:
        errors = []
        now = time.time()
        for model in self.models:
            if self.cooldown.get(model, 0) > now:
                continue
            try:
                out = self._call(model, text)
                if out:
                    self.context.append((text, out))
                    self.last_model = model
                    return out
            except Exception as e:
                status = getattr(e, "status_code", None)
                # 429 = 额度/频率用完：按服务器给的等待时间冷却，没给就等 60 秒
                self.cooldown[model] = now + (_retry_after(e) or 60 if status == 429 else 30)
                errors.append(f"{model}: {status or type(e).__name__}")
        # 保底：所有大模型额度都用完时，用免费的谷歌翻译（质量一般，但不限次数）
        try:
            out = self._google(text)
            if out:
                self.last_model = "google"
                return out
        except Exception as e:
            errors.append(f"google: {type(e).__name__}")
        raise RuntimeError("所有翻译方式都失败了 → " + "; ".join(errors))

    def _google(self, text: str) -> str:
        from deep_translator import GoogleTranslator

        return GoogleTranslator(source=self.source_lang, target=self.google_target).translate(text)
