# Stream-Translator

VTuber 直播实时翻译字幕：抓取电脑正在播放的声音 → 识别日语 → 翻译成中文 → 显示在桌面置顶的悬浮字幕窗里。

- 不挑直播平台：YouTube、Twitch、B 站，或者本地视频都行，只要电脑在放出声音
- 语音识别默认在云端完成，**几乎不占显卡和 CPU**，轻薄本也能跑
- 翻译用大模型，口语、吐槽、语气比传统机翻自然
- 默认配置**完全免费**（Groq 免费额度），只需要申请一个 API Key

> 目前只支持 **Windows**（录制电脑声音用的是 Windows 的 WASAPI 回环）。

---

## 一、准备工作

### 1. 安装 Python
到 <https://www.python.org/downloads/> 下载 Python 3.10 或更新的版本。
安装时**一定要勾选** `Add python.exe to PATH`。

### 2. 申请 Groq API Key（免费，不用绑卡）
1. 打开 <https://console.groq.com>，用 Google 账号或邮箱注册登录
2. 左侧点 **API Keys** → **Create API Key**，名字随便填
3. 复制生成的密钥（`gsk_` 开头）。**这个密钥只显示一次**，先存到记事本里

## 二、安装

1. 双击 `install.bat`，等它装完
2. 用记事本打开文件夹里的 `.env`，把密钥填到 `GROQ_API_KEY=` 后面，保存：
   ```
   GROQ_API_KEY=gsk_xxxxxxxxxxxxxxxx
   ```
3. （可选）测试一下密钥能不能用：在文件夹地址栏输入 `cmd` 回车，然后运行
   ```
   start.bat --test
   ```
   看到两个 ✔ 就说明一切正常

## 三、使用

1. 打开你要看的直播
2. 双击启动，屏幕下方会出现字幕（默认没有背景框，只有带黑色描边的文字）：
   - `start_no_console.bat`：**平时用这个**，只有字幕条，没有黑色窗口
   - `start.bat`：带黑色窗口，能看到运行信息，出问题时用它排查（**关掉黑色窗口字幕也会一起关**）
3. 主播说话停顿后，字幕就会出来（延迟大约 4～8 秒）
4. 要关闭时，在字幕条上**右键 → 退出**

无窗口模式下的运行记录会写在 `stream_translator.log` 里，出错时也会弹窗提示。

字幕操作（鼠标要放**在文字上**，文字之外的地方点击会直接穿透到下面的窗口）：

| 操作 | 作用 |
|---|---|
| 左键拖动 | 移动字幕 |
| 鼠标滚轮 | 放大/缩小字号 |
| 右键 | 菜单：显示/隐藏日文原文、显示/隐藏背景框、调透明度、清空、退出 |

**录不到声音？** 程序录的是「默认播放设备」。如果你用耳机或者有多个声卡，先运行
`start.bat --list-devices` 看设备编号，再用 `start.bat --device 编号` 启动。

## 四、免费额度大概够用多久

Groq 免费版的主要限制（以 [官方页面](https://console.groq.com/docs/rate-limits) 为准）：

| 用途 | 模型 | 每分钟 | 每天 |
|---|---|---|---|
| 语音识别 | whisper-large-v3-turbo | 20 次 | 2000 次 / 8 小时音频 |
| 翻译 | qwen3.8-27b、gpt-oss-120b、gpt-oss-20b | 各 30 次 | 各 1000 次 / 20 万 token |

程序为了完全免费看满一场长直播，做了这些处理：
- 识别请求最少间隔 6 秒，期间的零碎短句**合并成一次请求**：3 小时约 1800 次，在每天 2000 次以内
- 每次翻译只带很短的提示词和 2 句前文，省 token
- 三个翻译模型轮流顶上；**全部用完后自动改用免费的谷歌翻译**，字幕不会断（质量会差一些）
- 如果装了本地识别（见下一节），Groq 识别次数用完后也会**自动切到本地**

额度用完、切到保底方式时，字幕条上方会有橙色提示。额度每天会恢复。

想让字幕出得更快，可以把 `.env` 里的 `MIN_REQUEST_INTERVAL` 改小（比如 4），代价是每天能免费看的时间变短。

## 五、本地识别（可选）

不想依赖网络识别，可以在自己电脑上跑 Whisper：

```
.venv\Scripts\python -m pip install -r requirements-local.txt
```

然后在 `.env` 里改：
```
ASR_BACKEND=local
LOCAL_MODEL=small
LOCAL_DEVICE=cpu
```

- 第一次启动会自动下载模型（small 约 500MB）
- `small` 在 CPU 上就能跑，延迟比云端多几秒，准确度也低一些
- 显卡是 GTX 1650 4G 这一级的话，可以试 `LOCAL_DEVICE=cuda` + `LOCAL_MODEL=medium`，
  但需要额外放 CUDA 12 的 cuBLAS / cuDNN 9 库，参考 [faster-whisper 的说明](https://github.com/SYSTRAN/faster-whisper#gpu)。
  缺库时程序会自动退回 CPU，不会崩溃
- 翻译仍然走 API

## 六、全部设置

都在 `.env` 里，每一项都有中文注释。常用的：

| 设置 | 作用 | 默认 |
|---|---|---|
| `SOURCE_LANG` | 主播说的语言（ja 日语 / en 英语 / ko 韩语） | ja |
| `TARGET_LANG` | 翻译成什么语言 | 简体中文 |
| `SILENCE_MS` | 停顿多久算一句结束；字幕出得慢就调小 | 600 |
| `MAX_SEGMENT_S` | 一句最长几秒；背景音乐大时靠它强制断句 | 8 |
| `BACKGROUND` | `none` 无框只有文字 / `box` 黑色背景框 | none |
| `FONT_SIZE` / `WINDOW_ALPHA` / `WINDOW_WIDTH` | 字号 / 透明度 / 宽度 | 22 / 0.85 / 900 |
| `SHOW_ORIGINAL` | 是否显示日文原文 | true |

## 七、常见问题

- **字幕出现「（翻译失败）」**：多半是翻译额度用完了，几分钟后会自动恢复；字幕条上方会显示具体原因
- **识别出奇怪的句子，比如「ご視聴ありがとうございました」**：这是 Whisper 在没人说话时的常见幻觉，程序已经过滤了常见的几句
- **背景音乐很大时识别乱掉**：调大 `MIN_SEGMENT_S`，或者调小直播音乐音量
- **API Key 不对（401）**：检查 `.env` 里有没有多复制空格或引号

## 项目结构

```
main.py                         启动入口
start.bat / start_no_console.bat  启动（带 / 不带控制台窗口）
install.bat                     一键安装
stream_translator/
  config.py                     读取 .env
  audio_capture.py              录制电脑声音
  segmenter.py                  按停顿断句
  asr.py                        语音识别（Groq / 本地）
  translator.py                 大模型翻译（多模型自动切换）
  pipeline.py                   串起识别和翻译，控制请求频率
  overlay.py                    悬浮字幕（无框描边文字）
```
