# AKE AI Video · 视频片场

一套可以交给 AI Agent 使用的本地视频制作工具。你负责选题取舍、定稿和发布，Agent 可以协助找依据、写口播、编排镜头、试拍、混音和检查交付文件。所有镜头共用同一张镜表和一条时间线。

**下载后可以直接做无角色图解。** 想做自己的 IP 时，让 Agent 按 [AGENTS.md](AGENTS.md) 带你从零设计。仓库只含通用代码、技能和占位示例，不附带成片、原稿、角色模型、私人音色或历史选题。

## 用 Agent 开始

在 Codex 或支持项目指令的客户端里打开仓库根目录，可以直接发送这段话。

> 先读 AGENTS.md，离线检查环境。请用我的想法设计第一期，先给我看两种开场和按词分镜。需要 IP 时先帮我设计自己的角色，缺模型就用方块排位置。等我定稿后再做配音，不要发布。

[选题](skills/ake-topic/SKILL.md) · [编剧](skills/ake-writer/SKILL.md) · [导演](skills/ake-director/SKILL.md) · [Blender](skills/ake-blender/SKILL.md) · [制作与审片](skills/ake-production/SKILL.md)

技能正文在 `skills/`。`.agents/skills/` 使用相对符号链接。解压 ZIP 后若客户端没有识别技能，直接让它读取上面的文件即可。

## 第一次运行

以下命令从仓库根目录执行。使用 Python 3.10 或更新版本。只看分镜不需要配音账号、Blender 或浏览器自动化。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python 制作/检查环境.py
python 制作/入门.py
```

打开本机的 `作品/本地练习/分镜/分镜板.html`。点选动作，查看焦点、词点、节拍和工单。源文件在同目录上一级的 `画面.json`。练习不会覆盖已有目录，重复运行请加 `--name 新练习名`。

### 看一次真正的导出

目前字幕合成使用 **macOS、Swift 和中文系统字体**。带字幕预演及整片总装请用 macOS，并安装 Xcode Command Line Tools、Node.js 20+、带 libx264 的 FFmpeg 和 ffprobe。下列安装命令需联网，预演在本地运行。

```sh
npm ci --prefix 制作 --ignore-scripts
node 制作/node_modules/playwright-core/cli.js install chromium
python 制作/入门.py --preview --name 刻度练习
```

打开 `作品/刻度练习/试剪/`，可以看到一段 2 秒的白板无声预演，以及 1080×1440 和 1440×1080 两张占位封面。圆点移动由[白板页](制作/白板/刻度.html)按帧绘制。示例只演示制作流程。

### 按需启用

| 需要的能力 | 怎么准备 |
|---|---|
| 三维角色和动作 | 安装 Blender 并确保终端能运行 `blender`。用 `python 制作/入门.py --actor --preview --name 走位练习` 看方块试镜，按[角色说明](角色/README.md)接自己的模型 |
| 独立封面与品牌 | 按[封面说明](IP设计/README.md)准备两种比例的原创底图。占位模型和底图仅供试排 |
| 原理动画 | 执行 `npm ci --prefix 制作/原理动画 --ignore-scripts`，使用 [Motion Canvas 接口](skills/ake-production/references/原理动画.md) |
| 选题与参考片 | 从[本地选题库](制作/选题库/README.md)或[参考片库](制作/导演参考库/README.md)开始。只有显式采集才会联网 |
| 录音与时间戳 | [制作单字段](DESIGN.md)说明如何使用自己的录音。可选的[合成脚本](制作/频道配音.py)会把文本发给 ElevenLabs 并消耗额度。仅在作者授权后，在本机环境设置 `ELEVENLABS_API_KEY`、`ELEVENLABS_VOICE_ID`、`ELEVENLABS_MODEL_ID` |

## 制作自己的第一期

1. 先把原件、脚本与来源放进本地 `作品/编号-短名/`。按[作者交接](skills/ake-writer/references/送审与交接.md)确定采用稿。未定稿可以先做编剧预演。
2. 采用后用 `python 制作/片场.py 作品/编号-短名 init --script 原稿/采用稿.txt` 创建镜表，按[导演字段](skills/ake-director/references/镜表.md)填写，再用 `board` 预览。
3. 完成事实复核和[删减审稿](skills/ake-writer/references/内容删减审稿.md)，准备录音及制作单。按[片场命令](skills/ake-production/references/片场.md)依次定帧、混音、按需烘焙、预检、渲染和合成。
4. 先看带声粗剪，实际审看通过后再出精剪。正确填写[审看记录](skills/ake-production/references/剪辑与审看.md)。本机交付包括 1920×1080、30 fps 的有声 MP4、字幕、口播和两张封面。程序没有自动发布入口。

## 保留本地创作资料

`.gitignore` 默认排除作品、角色素材、频道配置、提案、采集记录、缓存和常见媒体。只运行自己信任的镜头脚本。提交改动前检查 `git diff --cached` 和实际文件清单，尤其留意曾经跟踪过的文件。不要提交密钥、个人信息、客户资料或没有再分发权限的内容。

离线回归可运行 `python 制作/测试/运行.py`。它使用临时数据，不调用配音服务。技术检查不能替代实际看画面和听声音。
