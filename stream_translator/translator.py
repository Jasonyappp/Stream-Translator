"""用大模型把识别出的原文翻成目标语言。兼容任何 OpenAI 格式的 API。"""
import re
import time
from collections import deque

SYSTEM_PROMPT = """你是 VTuber 直播的实时字幕翻译。把用户给出的{src}直播语音识别文本翻译成自然、口语化的{tgt}。
要求：
- 只输出译文本身，不要解释、不要加引号、不要输出原文。
- 保留主播的语气和情绪（撒娇、吐槽、惊叫等），语气词可以意译。
- 识别文本可能有错字或断句不完整，按上下文合理猜测，不要指出错误。
- 人名、游戏名等专有名词按圈内常用译名处理，不确定就保留原文。
- 如果内容只是无意义的声音（笑声、咳嗽等），输出"（笑）"之类的简短标注。"""

LANG_NAMES = {"ja": "日语", "en": "英语", "zh": "中文", "ko": "韩语"}


def strip_reasoning(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    return text.strip().strip('"“”「」')


class Translator:
    def __init__(self, base_url, api_key, models, source_lang, target_lang, context_lines=3):
        from openai import OpenAI

        self.client = OpenAI(api_key=api_key, base_url=base_url, max_retries=0, timeout=20)
        self.models = list(models)
        self.cooldown = {}  # 模型 -> 可以再次使用的时间戳
        self.system = SYSTEM_PROMPT.format(
            src=LANG_NAMES.get(source_lang, source_lang), tgt=target_lang
        )
        self.context = deque(maxlen=context_lines)
        self.last_model = ""
        self.no_reasoning_param = set()  # 不支持推理参数的模型

    def _messages(self, text):
        msgs = [{"role": "system", "content": self.system}]
        if self.context:
            ctx = "\n".join(f"{s} => {t}" for s, t in self.context)
            msgs.append({"role": "user", "content": f"（前文参考，不用翻译）\n{ctx}"})
            msgs.append({"role": "assistant", "content": "好的。"})
        msgs.append({"role": "user", "content": text})
        return msgs

    def _call(self, model, text):
        kwargs = dict(model=model, messages=self._messages(text), temperature=0.3, max_tokens=300)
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
                # 429 = 额度/频率用完；冷却一段时间后再试这个模型
                self.cooldown[model] = now + (300 if status == 429 else 30)
                errors.append(f"{model}: {status or type(e).__name__}")
        raise RuntimeError("所有翻译模型都失败了 → " + "; ".join(errors or ["全部在冷却中"]))
