# 八千代助手开发交接

本次交接以 `test/room-voice` 为准。GitHub 是主仓库，Gitee 同步源码。继续在这个测试分支开发，不需要另建版本分支。房主 P2P 推流留在原型分支。

## 在另一台 Windows 电脑开始

先安装 Git、Git LFS 和 64 位 Python。下面的命令使用 Python 3.13。在目标文件夹的上级目录打开 PowerShell。

~~~powershell
git lfs install
git clone --branch test/room-voice --single-branch https://github.com/hxxztch/WatchingTogether.git watching-together-test0.1.10
Set-Location -LiteralPath .\watching-together-test0.1.10
git lfs pull
git status --short --branch
git log -1 --oneline
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe client.py
~~~

已有工作副本请先检查 `git status --short --branch` 和 `git branch -vv`。本地分支名可能与远端不同。确认工作区干净、跟踪目标是对应的 `test/room-voice` 后运行 `git pull --ff-only`，然后执行 `git lfs pull`。若提示历史分叉，保留本地工作，先比较双方提交。

用本机配置页填写模型接口的 API Key。新电脑可以先不填密钥，运行下面的本地检查。播放器启动失败时先确认 `libmpv/libmpv-2.dll` 已经由 Git LFS 下载为实际的 DLL。仅开发八千代的纯逻辑时可先跑单元测试。

## 离线验证

在仓库根目录运行。这些测试用临时记录或模拟响应，无需调用付费模型。

~~~powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_ai_habit*.py"
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_ai*.py"
.\.venv\Scripts\python.exe tests\ai_assistant_smoke.py
.\.venv\Scripts\python.exe tests\ai_pet_smoke.py
~~~

## 接下来从哪里读代码

先看[提示词工程与长期开发计划](YACHIYO_PROMPT_WORKFLOW.md)和[接话实验记录](YACHIYO_PROMPT_TRIAL_002.md)。运行 `python -X utf8 tools/yachiyo_prompt_lab.py` 复核公开输入。L01、L09 已有模拟对照，等待作者试读。本机从 **成长记录 → 作者资料库 → 提示词试读** 进入，随后用 `--author` 查看本人留下的评价对应哪些题。其他电脑没有原作者库时可以重放公开题，无法看到私人试读。[听歌场景实验](YACHIYO_PROMPT_TRIAL_003.md)给出 L02、L08 的复测结果。作者库里可切换 P1-002C、P1-003、P1-003C、P2-004 和 P2-004B，优先复查 X29、X45、X47、X55。[新消息实验](YACHIYO_PROMPT_TRIAL_004.md)记录了 X72 在纠正一次误判后，另一条提示接手又答错的经过。离线重放和阅读已有回答都不需要密钥。

本机独立体验版见[每两小时的交付说明](YACHIYO_PROMPT_WORKFLOW.md#每两小时给作者一个固定体验版)。原分支留在本地。跨版本复查需登记的作者工作区。独立试聊不更新个人记忆或基础版，开发时将作者明确留下的偏离归为合成题后再改。

制作固定版时，工具优先沿用同级的 `watching-together\.venv`。如果本机的工作目录另有名字，也可把装好项目依赖的 Windows 虚拟环境放在 `..\八千代体验版\.venv`。试启动和两个入口都按同一顺序找解释器，多个时段可以共用这个环境。

| 工作内容 | 入口 | 预期行为 |
| --- | --- | --- |
| 角色知识和基础习惯 | `assets/ai/yachiyo_knowledge.json`、`assets/ai/yachiyo_baseline.json` | 角色经历决定她怎么看一件事。用户反馈不会直接写到公共基础版。 |
| 选取相关内容 | `app/ai_assistant.py`、`app/ai_persona.py`、`app/ai_perspective.py` | 只取当前话题相关的素材。聊《Remember》时分清彩叶和听众，现实署名等对方问起再说。 |
| 个人记忆和交流习惯 | `app/ai_growth.py`、`app/ai_learning.py`、`app/ai_voice.py` | 喜好和共同经历进个人记忆。语气、行为反馈单独记录。各模型接口共用当前用户的记录。 |
| 一次性要求和节奏 | `app/ai_turn.py`、`app/ai_reply.py`、`tests/test_ai_habit_timing.py` | 试说“平时一句一句说，这次详细讲讲”，接着问“后来呢”。后一句应保留话题并恢复平时节奏。 |
| 作者工作区 | `tools/yachiyo_studio.py`、`app/ui/ai_author.py`、`app/ai_edition.py` | 将人物理解、角色知识、交流习惯分别试用和审阅。只有明确采用的内容才进入基础版。 |
| 复现与复测 | `evaluations/yachiyo/`、`tools/yachiyo_prompt_lab.py`、`tools/yachiyo_prompt_scores.py` | 每条经验带复现题、变体、反例。按问题重放，验收时保留模型、参数与试读记录。 |

换机后优先回听几个真实对话场景，尤其是倾诉、被问起歌曲和被纠正称呼。离线检查能核实选材、提示和记录范围，最终语气仍需作者亲自判断。不要把模拟回复当成用户评价。

## 哪些内容需要单独处理

- 新电脑默认使用普通用户视图。需要作者视图时，在新的个人 Windows 账户环境执行 `python tools/yachiyo_studio.py init`，请用上面创建的虚拟环境解释器。这个操作登记当前源码目录，不会自动带回旧电脑的草稿。
- 原机资料在 `%LOCALAPPDATA%\WatchingTogether\ai`，包括作者库、个人记录和本机候选。它们受 Windows 账户保护。保留原机和原件，先在原机运行 `python tools/yachiyo_studio.py verify`。如需在新机参考原件，按[资料归档和还原说明](YACHIYO_MEMORY.md)另行取出并经受控途径传到新机，再导入。取出的原件是明文，不能恢复个人记录、笔记关系或试聊评价。
- 旧提交里存在早期研究文件。客户端的资源清单只选取两份公开 AI 数据。Git 历史和源代码树仍要单独审查。最初的原件、近期私有修订、实际用户聊天、密钥、`config.json` 和数据库都不要加入新提交。
- 交接只同步源码，版本号保持不变。不要把推送测试分支与发布安装包混在一起。
