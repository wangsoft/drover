# drover

[English](README.md) | **简体中文** | [日本語](README.ja.md) | [한국어](README.ko.md)

> drover 是赶着畜群走远路的人。drover 赶着你的编码 agent 走完一次改动。

你的编码 agent 不再事事亲力亲为。它先判断任务有多难，然后让**另一个 agent 在独立的 git worktree
里完成改动**，自己亲自检查结果，再找**来自另一家模型的全新 agent 来评审**。改动越大，评审的人越多，
每人只负责一个方面。发现的问题交回给开发者修改，直到所有检查和评审都通过，才把改动提交到一个分支上，
由你来合并。

drover 运行在 [herdr-core](https://herdr.dev)（`hc`）之上，每个 agent 都是一个活的终端。在 Herdr
应用里，它们显示在负责调度的 agent 下面：你可以随时查看、引导，或者直接接手。

## 为什么

很多开发者凭感觉组织 agent 团队。drover 依据的是《5 agent orchestration patterns backed by
research》（YK Sugi，Google Cloud）总结的研究结论：

- **开发和验证分开。**模型不擅长评判自己的工作，还偏爱自己的输出，所以由另一家模型的新 agent 来评审。
- **只有能干净拆开时才分车道并行。**多个 agent 改同一处代码，效果不如一个 agent。
- **有自动检查能选出赢家时，用 Best of N。**
- **没有自动检查的开放问题，用模型委员会（council）。**
- **大改动用评审团队**，每位评审只负责一件事。

drover 按任务选择模式，并强制执行那些不应该依赖模型一面之词的环节。

## 工作方式

```
你 ── /drover <目标> ──▶ 调度者（Claude Code，在 Herdr 窗格里）
                            │ 1. 分级：simple · medium · lanes · best of N · council
                            ▼
                 开发 agent，各自在独立的 git worktree 里       （pi、Codex、Claude……）
                            │ 2. drover check：范围、验收命令、分数、改动大小
                            ▼
                 另一家模型的全新评审者                         （1 位；大改动按 4 个角色）
                            │ 3. drover guard + verdict：是否只读？每条问题都有证据吗？
                            ├── 问题 ──▶ 交回负责那部分的开发者，进入下一轮
                            ▼
                 4. 提交到分支 drover/<id>  ─▶  由你合并
```

| 路径 | 适用场景 | 实际运行 |
|---|---|---|
| simple | 小而明确，测试能直接反馈 | 一个开发者（或调度者自己），检查，提交 |
| medium | 普通改动 | 一个开发者，检查，评审，修复直到全部通过 |
| lanes | 工作能拆成互不共享文件的几部分 | 每条车道一个开发者，各用独立 worktree；合并后按 medium 继续 |
| best of N | 难，但有自动打分 | 2–5 份尝试（可混用不同模型）；保留通过且得分最高的那份，再按 medium 继续 |
| council | 难且没有标准答案 | 每家模型提出方案，匿名互评；你批准合并后的方案，再按 medium 实现 |

## 环境要求

- PATH 里有 [herdr-core](https://herdr.dev)（`hc`）。调度 agent 运行在 hc 终端里，比如 Herdr 的窗格。
- Python 3.9+ 和 git，没有其他依赖。
- 至少两个编码 agent，最好来自不同厂商。drover 认识 Claude Code、Codex、pi、omp、Gemini CLI、opencode
  和 Letta Code，其他的也能加进来（见 [Agent](#agent)）。

## 安装

```sh
git clone https://github.com/wangsoft/drover && cd drover && ./install.sh
```

它把 `drover` 命令链接到 `~/.local/bin`，把 `/drover` 技能链接到 `~/.agents/skills`（Codex、pi、Cursor、
Gemini CLI 等都读这里）和 `~/.claude/skills`（Claude Code）。挪动目录后重新运行一次即可。用 `git pull` 更新；想固定在某个版本，就检出它的标签（`git checkout v0.1.0`，
见 [Releases](https://github.com/wangsoft/drover/releases)）。`drover --version` 显示当前版本。

其他技能目录的 agent，可以用 [`npx skills`](https://github.com/vercel-labs/skills) 添加技能：
`npx skills add wangsoft/drover`。它仍然需要 `./install.sh` 安装的 `drover` 命令。调度者必须能运行 `hc`：
Claude Code 和 pi 可以；Codex 在 `workspace-write` 沙箱里不行。

## 在 Herdr 中安装

drover 是为 [Herdr](https://herdr.dev) 设计的：它启动的每个开发者和评审者，都会作为终端显示在启动它的 agent 下面。

1. 从 [herdr.dev](https://herdr.dev) 安装 Herdr 应用。在 Herdr 的终端里确认 `hc --version` 能输出版本号。
2. 在 Herdr 的终端里运行上面的安装命令。也可以交给 agent：在窗格中打开 Claude Code，对它说
   *“从 https://github.com/wangsoft/drover 安装 drover：克隆下来并运行 ./install.sh”*。
3. 在窗格里开一个新的 Claude Code 会话，让它加载 `/drover` 技能。
4. drover 运行时，开发者和评审者会列在侧栏 Agents 中这个会话的下面。点一个即可查看（Keep 会把它放进独立的标签页），
   也可以直接在里面输入来引导它。如果 `drover wait` 报告某个 agent 为 `needs_look`，说明它停在提示上
   （比如信任对话框）：打开它回答即可。

## 快速开始

在一个已经提交干净的 git 仓库里，在 Herdr 窗格中打开 Claude Code，输入：

```
/drover add export_csv(rows, path) to src/report.py, with tests
```

调度者会说明它选了哪条路径以及原因，然后启动开发者和评审者。它们作为终端显示在调度者下面，你都能看到。
结束时它会汇报：分支、提交、每一轮的检查和评审结论，以及哪些 agent 负责开发和评审。

## 配置

drover 使用本机已安装的编码 agent；`drover setup`（`install.sh` 会运行它）让你选择哪些参与，以及默认的开发者和
评审者。要更多设置，把 `config.example.json` 复制到
`~/.config/drover/config.json`（个人）或 `<repo>/.drover.json`（项目，优先级更高）：

```json
{
  "agents": {
    "pi":     { "argv": ["pi"], "vendor": "moonshot" },
    "claude": { "argv": ["claude", "--permission-mode", "auto"], "vendor": "anthropic" },
    "codex":  { "argv": ["codex", "--no-daemon", "--sandbox", "workspace-write", "--ask-for-approval", "never"], "vendor": "openai" }
  },
  "builder": "pi",
  "reviewers": ["codex", "claude"],
  "verify": "pytest -q"
}
```

| 字段 | 含义 |
|---|---|
| `agents` | `名字 → {argv, vendor}`。`argv` 以交互方式启动 agent，任务作为最后一个参数传入；`vendor` 是模型的厂商。 |
| `builder` | 负责写改动的 agent；可以带上模型和思考强度（见下文） |
| `reviewers` | 负责评审的 agent，在各角色间轮换。与任一开发者同厂商的会被跳过。 |
| `roles` | 大改动时的评审角色（`prompts/roles/<role>.md`）；默认是安全、边界情况、简洁、用户体验 |
| `large_lines` | 改动行数达到多少时改为按角色各派一位评审（默认 300） |
| `max_rounds` | 开发/修复最多几轮，之后询问用户（默认 3） |
| `prepare` | 在每个新 worktree 里运行一次（`uv sync`、`npm ci`）：worktree 只有已提交的文件，没有装好的依赖。命令失败，或留下 git 能看到的文件时，`start` 报错并删除这些 worktree。council 不运行它。 |
| `verify`、`allowed` | 项目的验收命令，以及改动允许触及的路径（glob） |
| `agents.<名字>.only` | glob：这个 agent 可选的模型（pi 能列出几十个） |
| `agents.<名字>.models` | 按模型写 `use`、`tier`、`cost`、`vendor`；优先于 CLI 列表和研究结果 |

agent 不能停下来等待授权：给每个 agent 配上能在自己 worktree 里放手工作的参数。选择模型和思考强度见
[模型与思考强度](#模型与思考强度)。

## Agent

drover 不绑定任何一个 agent。它认识下面这些，并使用本机已安装的：

| Agent | 启动方式 | 任务怎么给 | 模型 | 强度 | 向 hc 汇报状态 |
|---|---|---|---|---|---|
| Codex | `codex`（workspace-write 沙箱） | 最后一个参数 | `-m` | `-c model_reasoning_effort=` | 是 |
| Claude Code | `claude --permission-mode auto` | 最后一个参数 | `--model` | `--effort` | 是 |
| pi | `pi` | 最后一个参数 | `--model` | `--thinking` | 是 |
| omp | `omp` | 最后一个参数 | `--model` | `--thinking` | 是 |
| Gemini CLI | `gemini --yolo` | 最后一个参数 | `-m` | — | 否 |
| opencode | `opencode --auto` | `--prompt` | `-m` | — | 否 |
| Letta Code | `letta --new` | 就绪后输入 | `-m` | 在 letta 里设置 | 否 |

`drover setup` 列出它们和版本，问你哪些参与；`--probe` 会不带任务把每个启动一次（不调用模型），看是否需要先登录。

agent 向 hc 报告回合结束，就算做完；不汇报状态的 agent，写出结果文件并且 3 秒内不再改动，就算做完。不汇报状态
的 agent 卡住时，靠屏幕上的对话框（信任、登录）来发现，或者屏幕 3 分钟没有变化又没有结果文件（它报告不了的错误，
比如缺少 API key）。Gemini CLI、opencode 和 Letta Code 是对照它们的
`--help` 核实的（版本记在 `drover/agents.json`）。

其他编码 CLI 也能参与。写上以交互方式启动、且不会停下来要授权的命令；任务放在最后一个参数时省略 `task`，需要输入
时写 `"send"`：

```json
"agents": { "mycli": { "argv": ["mycli", "--yes"], "vendor": "acme",
                       "task": ["--prompt"], "model": ["--model", "{model}"] } }
```

## 模型与思考强度

凡是 drover 接受 agent 的地方（`--agents`、`--agent`、`builder`、`reviewers`），都可以写
`agent[:模型][@强度]`。只写 `agent` 时，用它的 CLI 自己的默认模型和强度。

```sh
drover build <id> --agents pi:openrouter/moonshotai/kimi-k3@high
drover review <id> --agent claude:opus@xhigh
```

drover 会把它们传给 Claude Code（`--model`、`--effort`）、Codex（`-m`、`-c model_reasoning_effort=`）
和 pi（`--model`、`--thinking`）。其他 CLI 需要给它的 agent 配模板：
`"model": ["--参数", "{model}"]`、`"effort": ["--参数", "{effort}"]`。

调度者按任务从菜单里挑模型和强度：简单的活用快而便宜的，难题和安全评审用强模型、高强度。

```sh
drover models --refresh    # 问每个 CLI 能跑哪些模型
drover models --research   # 上网查每个模型适合做什么
drover models [agent...]   # 菜单：厂商、强度、档位、价格、用途
```

- `--refresh` 直接问各个 CLI：`claude --help`、`codex debug models`、`pi --list-models`。Codex 会说明
  每个模型的用途，其他只给名字。`install.sh` 会运行它。
- `--research` 让一个能联网搜索的 agent（默认 Claude Code，`--agent` 可换）逐个查模型。每条结果都要附来源
  链接，否则丢弃。它只搜模型自己的名字，不会搜 provider 路径，因为那里可能是内部服务器的地址。结果保留 90
  天；没有结果的模型下次运行时再查。
- 结果写在 `~/.config/drover/models.json`。你在 agent 的 `models` 里写的内容优先。
- 不存在的模型或强度会被拒绝，一个 agent 都不会启动。评审规则按模型名判断的厂商来执行：pi 跑 Claude
  模型时，Claude 不能评审它。

## 自动模式

`/drover --auto <目标>`：调度者只在开始时问你一次，之后一直做到提交，或者遇到必须停下的原因。

1. 它在一条消息里列出计划：路径、开发者、开发者做不完时谁接手（先换更强的模型或强度，再换一家厂商）、
   验收命令、允许改动的路径和预算。如果是委员会，还会问投票之后怎么办：实现第一名方案、由它整合各方案
   的好想法再实现，还是带着排名直接停下。你确认或修改。
2. 然后 `drover run` 驱动循环，循环里没有模型参与：开发、检查、评审、修复，再来一轮。agent 第一次打开
   新 worktree 时弹出的信任对话框，它会自动回答。开发者用完轮数、回报 CANNOT 或卡住时，由 `--escalate`
   里的下一个接手，并带上已有的修改和仍未解决的问题。
3. 结果是 `drover/<id>` 上的一个提交；或者预算（默认 6 轮、12 个 agent、90 分钟）或升级列表用完时停止
   （退出码 4）。两种情况都会给你报告，不会合并或推送任何东西。

```sh
drover start <id> --goal "..." --verify "pytest -q" --auto \
  --builders pi:openrouter/moonshotai/kimi-k3@medium --escalate codex@high claude:opus@xhigh \
  [--budget rounds=6 agents=12 minutes=90] [--council-plan top|merge|stop]
drover run <id>      # 最多等 --timeout（480 秒）就返回；显示 running 时再运行一次
```

没有验收命令时，drover 不允许自动模式：没有可检查的东西，“完成”就没有意义。不加 `--auto` 时，
`drover run` 驱动同样的循环，每遇到需要决定的地方就返回，由调度者来问你。

## 命令

这些命令由技能驱动，你也可以自己运行。每个命令都输出 JSON；退出码：0 成功，1 检查或评审未通过，
2 用法错误，3 轮数用完（需要询问用户），4 自动模式停止。

```sh
drover start <id> --goal "..." [--verify "pytest -q"] [--allow "src/*" "tests/*"]
drover build <id> [--agents pi codex]   # 开发者，各在自己的 hc 终端里
drover wait <id>                        # 等这一步的每个 agent 都完成自己的回合
drover check <id>                       # 范围、验收、打分、合并各部分、决定评审规模
drover review <id>                      # 另一家模型的全新评审者；大改动按角色各一位
drover guard <id> [--restore]           # 检查之后有没有人改过 worktree？
drover verdict <id>                     # 每位评审都通过了吗？证据齐全吗？
drover fix <id>                         # 把失败和问题原样交给负责的开发者
drover commit <id> -m "..."             # 只提交检查并评审过的那份内容
drover close <id>                       # 结束这些 agent；worktree 和分支保留
drover gc [--all] [--yes]               # 预览已合并任务的清理结果
drover setup [--probe] [--agents a b] [--builder a] [--reviewers b]   # 选择参与的 agent
drover models [--refresh | --research] [agent...]   # 见“模型与思考强度”
drover run <id> [--timeout 480]                     # 自动推进循环，直到完成或需要决定

drover start <id> --goal "..." --lane web "web/*" --lane api "api/*"    # 车道
drover start <id> --goal "..." --tries 3 --score "python3 bench.py"    # best of N
drover start <id> --goal "<问题>" --council                             # 委员会：
drover propose <id>; drover judge <id>; drover tally <id>              #   提方案、匿名评分、排名
```

`drover gc` 列出当前仓库的任务，包括旧目录布局中的 worktree。`--all` 还会扫描配置的 worktree 根目录下的所有仓库。
只有任务和各分项的分支均已合并到主工作区的 `HEAD` 或已删除、所有 worktree 均无未提交改动，且记录的终端均确认已结束或移除，
任务才可清理。加上 `--yes` 会删除可清理的 worktree 和仍存在的任务分支。

## drover 强制保证的事

调度者做决定，`drover` 做检查。以下各项都不依赖模型的一面之词：

- **隔离。**开发者在 `<root>/<repo-name>-<hash6>/<id>` 中使用分支 `drover/<id>`。
  配置项 `worktrees` 指定 `<root>`（默认为 `~/.drover/worktrees`），`<hash6>` 是主检出目录解析后的绝对路径的 SHA-1 哈希值的前六位十六进制字符。
  你自己的检出永远不会被改动，也不会推送或合并任何东西。
- **范围。**超出 `allowed` 的文件会让检查失败。移动文件算作“删除 + 新增”，所以把文件移出范围也会被发现。
- **验收。**验收命令由 drover 亲自运行。它生成的文件不会进入提交；如果它改动了已跟踪的文件（格式化工具、
  快照更新），检查失败，因为这些改动没有人检查过。
- **换一家模型评审。**与任一被采用的开发者同厂商的评审者会被拒绝。
- **评审者只读。**`guard` 把 worktree 和检查时的内容做比对。评审者一旦改动，这次评审作废，可用
  `--restore` 撤销。
- **证据。**没有 `repro`（复现）或 `cite`（引用）的问题会让这次评审无效：它会重新评审，问题也不会转给开发者。
- **评审只对应一份内容。**每次检查都会让之前那份内容的评审作废。提交需要对“检查过的那份内容”的通过评审。
- **车道**只能改自己的路径。改了别的车道的文件会失败，修复只交给负责出问题部分的车道。
- **Best of N。**每份尝试都由 drover 亲自验收和打分。通过且分最高者胜出，其余开发者被结束，胜者从此不变。
- **委员会。**评审前方案被重新标为 A、B、C……，任何评委都看不到自家模型的方案。
- **提交**只包含检查并评审过的内容，并附一行说明：开发者、评审者、轮数和验收命令。

agent 通过 `<worktree>/.drover/` 里的文件汇报。这个目录在 git 里忽略它自己，所以永远不会出现在改动里；
在连不上 `hc` 的沙箱里（比如 Codex 的）也能用。

## 局限

- 第一次在某个仓库里使用时，Claude Code 会问是否信任它。`drover wait` 会把这个 agent 报告为
  `needs_look`；回答一次（`hc read <t>`，然后 `hc keys <t> ...`），之后它会记住。
  Codex 不会问：drover 信任启动 Codex 的那个文件夹，只在该次会话有效。Codex 随后会加载仓库自带的 `.codex` 设置，
  审查你不信任的代码时请留意。
- `start` 在前台运行 `prepare`，`check` 在前台运行验收命令。很慢时，用 `hc run -- drover check <id>`（`start` 同理），让调度者保持可联系。
- pi 没有沙箱：它做评审时靠 `guard` 保证只读，而不是它写不了。
- 车道和尝试各有自己的 worktree（`<root>/<repo-name>-<hash6>/<id>--<part>`）和分支，`close` 会列出它们。带有未跟踪残留
  （`__pycache__`）的 worktree，在你合并分支后需要 `git worktree remove --force`。
- 委员会里，没有机制检查方案是否写了作者名字（只有提示词禁止）。
- pi 的列表不说明模型用途，而且可能很长：先设 `only`，再运行 `drover models pi --research`。
  `codex debug models` 是调试命令，可能随版本变化。
- Best of N 只按分数挑选。分数若不能衡量你真正想要的，就会挑错。一次真实运行里，最短的那份改了一个公开参数名，
  被评审打了回去。

## 开发

```sh
python3 -m unittest discover tests   # 用临时仓库和假的 hc，不需要真 agent
```

提示词是 `prompts/` 里的普通 Markdown；评审角色在 `prompts/roles/`。要加一个角色，在那里加个文件，并写进 `roles`。

## 许可证

[MIT](LICENSE)
