# drover

[English](README.md) | [简体中文](README.zh-CN.md) | **日本語** | [한국어](README.ko.md)

> drover とは、家畜の群れを長い道のりで追っていく人のこと。drover はあなたのコーディングエージェントを、ひとつの変更の終わりまで導きます。

コーディングエージェントが何でも自分でやるのをやめます。まずタスクの難しさを判断し、**別のエージェントに
専用の git worktree で変更を作らせ**、結果を自分で確認し、**別のモデルファミリーの新しいエージェントに
レビューさせます**。変更が大きいほどレビュアーは増え、それぞれがひとつの観点だけを担当します。指摘は作り手に
戻され、すべてのチェックとレビューが通るまで繰り返されます。通ったときにはじめて変更がブランチにコミットされ、
マージはあなたが行います。

drover は [herdr-core](https://herdr.dev)（`hc`）の上で動くので、すべてのエージェントは生きたターミナルです。
Herdr アプリでは調整役のエージェントの下に表示され、どれでも眺めたり、方向を指示したり、引き継いだりできます。

## なぜ

多くの開発者は、エージェントのチームを勘で動かしています。drover は *5 agent orchestration patterns backed
by research*（YK Sugi、Google Cloud）にまとめられた研究に沿っています。

- **作り手と検証役を分ける。** モデルは自分の仕事の評価が苦手で、自分の出力をひいきするため、別ファミリーの
  新しいエージェントがレビューします。
- **きれいに分けられるときだけレーンに分ける。** 重なるコードを複数のエージェントが編集すると、1 体より成績が落ちます。
- **自動チェックで勝者を選べるなら Best of N。**
- **自動チェックのない開かれた問いには、モデルの評議会（council）。**
- **大きな変更にはレビュアーのチーム**。それぞれが別の役割を持ちます。

drover はタスクごとにパターンを選び、モデルの言葉に頼るべきでない部分を強制します。

## 仕組み

```
あなた ── /drover <目標> ──▶ 調整役（Claude Code、Herdr のペイン内）
                            │ 1. 振り分け：simple · medium · lanes · best of N · council
                            ▼
                 作り手のエージェント（それぞれ専用の git worktree）   （pi、Codex、Claude…）
                            │ 2. drover check：範囲、受け入れコマンド、スコア、変更量
                            ▼
                 別ファミリーの新しいレビュアー                        （1 体、大きければ 4 つの役割）
                            │ 3. drover guard + verdict：読み取り専用か？ すべての指摘に証拠は？
                            ├── 指摘 ──▶ その部分の作り手へ戻し、次のラウンドへ
                            ▼
                 4. ブランチ drover/<id> にコミット  ─▶  あなたがマージ
```

| 経路 | 使う場面 | 実行されること |
|---|---|---|
| simple | 小さく明白、テストですぐ確認できる | 作り手 1 体（または調整役自身）、チェック、コミット |
| medium | 通常の変更 | 作り手 1 体、チェック、レビュー、すべて通るまで修正 |
| lanes | ファイルを共有しない部分に分けられる | レーンごとに作り手 1 体、それぞれ専用 worktree。結合後は medium と同じ |
| best of N | 難しいが自動スコアがある | 2〜5 回の試行（モデルファミリーを混ぜる）。合格したうち最高スコアを残し、以後 medium と同じ |
| council | 難しく、正解がない | 各ファミリーが提案し、他の提案を匿名で採点。統合した計画をあなたが承認し、medium で実装 |

## 必要なもの

- PATH 上の [herdr-core](https://herdr.dev)（`hc`）。調整役のエージェントは hc ターミナル（たとえば Herdr のペイン）内で動かします。
- Python 3.9 以上と git。ほかの依存はありません。
- コーディングエージェントを 2 つ以上、できればベンダーの異なるもの。drover は Claude Code、Codex、pi、omp、
  Gemini CLI、opencode、Letta Code を知っていて、ほかも追加できます（[エージェント](#エージェント)を参照）。

## インストール

```sh
git clone https://github.com/wangsoft/drover && cd drover && ./install.sh
```

`drover` コマンドを `~/.local/bin` に、`/drover` スキルを `~/.agents/skills`（Codex、pi、Cursor、
Gemini CLI などが読みます）と `~/.claude/skills`（Claude Code）にリンクします。フォルダを移動したら再実行してください。更新は `git pull`、特定のリリースに固定するならそのタグをチェックアウトします
（`git checkout v0.1.0`、[Releases](https://github.com/wangsoft/drover/releases) を参照）。`drover --version` で今のバージョンがわかります。

ほかのスキルフォルダを使うエージェントには、[`npx skills`](https://github.com/vercel-labs/skills) でスキルを追加できます：
`npx skills add wangsoft/drover`。その場合も `./install.sh` で入れる `drover` コマンドが必要です。調整役は `hc` を
実行できなければなりません：Claude Code と pi はできますが、Codex は `workspace-write` サンドボックス内からはできません。

## Herdr でのインストール

drover は [Herdr](https://herdr.dev) のために作られています。drover が起動した作り手とレビュアーは、
起動したエージェントの下にターミナルとして表示されます。

1. [herdr.dev](https://herdr.dev) から Herdr アプリをインストールします。Herdr のターミナルで
   `hc --version` がバージョンを表示することを確認してください。
2. Herdr のターミナルで上のインストールコマンドを実行します。エージェントに任せることもできます。ペインで
   Claude Code を開き、*「https://github.com/wangsoft/drover から drover をインストールして。clone して
   ./install.sh を実行」* と頼んでください。
3. ペインで新しい Claude Code セッションを始め、`/drover` スキルを読み込ませます。
4. drover の実行中、作り手とレビュアーはサイドバーの Agents でそのセッションの下に並びます。クリックすると
   のぞけます（Keep で専用のタブになります）。中に入力して方向を指示することもできます。`drover wait` が
   `needs_look` と報告したら、そのエージェントはプロンプト（信頼の確認など）で待っています。開いて答えてください。

## クイックスタート

クリーンにコミットされた git リポジトリで、Herdr のペインに Claude Code を開いて入力します。

```
/drover add export_csv(rows, path) to src/report.py, with tests
```

調整役は、どの経路をなぜ選んだかを伝え、作り手とレビュアーを起動します。それらは調整役の下にターミナルとして
見えます。最後に、ブランチ、コミット、各ラウンドのチェックと判定、どのエージェントが作りレビューしたかを報告します。

## 設定

drover はこのマシンにインストールされたコーディングエージェントを使います。`drover setup`（`install.sh` が実行）で、
どれが参加するか、既定の作り手とレビュアーを選びます。さらに設定するには `config.example.json` を
`~/.config/drover/config.json`（個人）または `<repo>/.drover.json`（プロジェクト。こちらが優先）にコピーします。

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

| 項目 | 意味 |
|---|---|
| `agents` | `名前 → {argv, vendor}`。`argv` はエージェントを対話的に起動し、タスクは最後の引数として渡されます。`vendor` はモデルの開発元。 |
| `builder` | 変更を書くエージェント。モデルと思考の強さも指定できます（後述） |
| `reviewers` | レビューするエージェント。役割ごとに順番に割り当てます。作り手と同じベンダーのものは除外。 |
| `roles` | 大きな変更でのレビューの役割（`prompts/roles/<role>.md`）。既定はセキュリティ、エッジケース、シンプルさ、UX |
| `large_lines` | 役割ごとに 1 体ずつレビュアーを付ける変更行数（既定 300） |
| `max_rounds` | ユーザーに尋ねるまでの作成／修正ラウンド数（既定 3） |
| `prepare` | 新しい worktree ごとに一度実行するコマンド（`uv sync`、`npm ci`）。worktree にはコミット済みのファイルしかなく、依存関係は入っていません。失敗するか、git に見えるファイルを残すと、`start` はエラーになり worktree を削除します。council では実行しません。 |
| `verify`、`allowed` | プロジェクトの受け入れコマンドと、変更してよいパス（glob） |
| `agents.<名前>.only` | glob：そのエージェントで選べるモデル（pi は数十個並ぶことがあります） |
| `agents.<名前>.models` | モデルごとの `use`、`tier`、`cost`、`vendor`。CLI の一覧や調査結果より優先 |

エージェントは許可を求めて止まってはいけません。各エージェントに、自分の worktree で作業できるフラグを付けてください。
モデルと思考の強さの選び方は[モデルと思考の強さ](#モデルと思考の強さ)を参照してください。

## エージェント

drover はどのエージェントにも縛られません。次のものを知っていて、インストールされているものを使います：

| エージェント | 起動 | タスクの渡し方 | モデル | 強さ | hc への状態報告 |
|---|---|---|---|---|---|
| Codex | `codex`（workspace-write サンドボックス） | 最後の引数 | `-m` | `-c model_reasoning_effort=` | あり |
| Claude Code | `claude --permission-mode auto` | 最後の引数 | `--model` | `--effort` | あり |
| pi | `pi` | 最後の引数 | `--model` | `--thinking` | あり |
| omp | `omp` | 最後の引数 | `--model` | `--thinking` | あり |
| Gemini CLI | `gemini --yolo` | 最後の引数 | `-m` | — | なし |
| opencode | `opencode --auto` | `--prompt` | `-m` | — | なし |
| Letta Code | `letta --new` | 準備ができてから入力 | `-m` | letta 内で設定 | なし |

`drover setup` はバージョン付きで一覧を出し、どれを参加させるかたずねます。`--probe` は各エージェントをタスクなし
（モデル呼び出しなし）で一度起動し、先にログインが必要かを確かめます。

エージェントのターンは、hc にそう報告したときに終わります。状態を報告しないエージェントは、結果ファイルを書いて
3 秒間触らなくなったときに終わりとみなします。状態を報告しないエージェントが止まっていることは、画面の
ダイアログ（信頼、ログイン）か、結果ファイルがないまま 3 分間変わらない画面（API キーがないなど、報告できない
エラー）でわかります。Gemini CLI、opencode、Letta Code は `--help` と照らし合わせて確認しています
（バージョンは `drover/agents.json`）。

ほかのコーディング CLI も参加できます。許可を求めずに対話的に起動するコマンドを書きます。タスクが最後の引数なら
`task` は省略、入力が必要なら `"send"` です：

```json
"agents": { "mycli": { "argv": ["mycli", "--yes"], "vendor": "acme",
                       "task": ["--prompt"], "model": ["--model", "{model}"] } }
```

## モデルと思考の強さ

drover がエージェントを受け取るところ（`--agents`、`--agent`、`builder`、`reviewers`）ではどこでも
`agent[:モデル][@強さ]` と書けます。`agent` だけなら、その CLI の既定のモデルと強さを使います。

```sh
drover build <id> --agents pi:openrouter/moonshotai/kimi-k3@high
drover review <id> --agent claude:opus@xhigh
```

drover はこれを Claude Code（`--model`、`--effort`）、Codex（`-m`、`-c model_reasoning_effort=`）、
pi（`--model`、`--thinking`）に渡します。ほかの CLI には、そのエージェントにテンプレートを書きます：
`"model": ["--フラグ", "{model}"]`、`"effort": ["--フラグ", "{effort}"]`。

調整役はタスクごとにメニューからモデルと強さを選びます。簡単な作業には速く安いもの、難しい作業や
セキュリティレビューには強いモデルを高い強さで使います。

```sh
drover models --refresh    # 各 CLI に動かせるモデルをたずねる
drover models --research   # 各モデルの用途を Web で調べる
drover models [agent...]   # メニュー：開発元、強さ、tier、価格、用途
```

- `--refresh` は各 CLI に直接たずねます：`claude --help`、`codex debug models`、`pi --list-models`。
  Codex は各モデルの用途も返しますが、ほかは名前だけです。`install.sh` が実行します。
- `--research` は Web 検索できるエージェント（既定は Claude Code、`--agent` で変更可）に各モデルを調べさせ
  ます。どの回答にも出典リンクが必要で、ないものは捨てられます。検索するのはモデル自身の名前だけで、
  provider のパスは検索しません（社内サーバーの名前が入っていることがあるため）。結果は 90 日保持され、
  結果のないモデルは次の実行で調べます。
- 結果は `~/.config/drover/models.json` に入ります。エージェントの `models` にあなたが書いた内容が優先です。
- 存在しないモデルや強さは、どのエージェントも起動する前に拒否されます。レビューの規則はモデル名から
  判断した開発元で適用されます：pi が Claude のモデルを動かすなら、Claude はそれをレビューできません。

## 自動モード

`/drover --auto <目標>`：調整役は最初に一度だけたずね、あとはコミットするか、止まる理由が出るまで進めます。

1. 計画を一つのメッセージで示します：経路、作り手、作り手が終えられないときに引き継ぐもの（まず強いモデル
   や強さ、次に別のベンダー）、受け入れコマンド、変更してよいパス、予算。評議会なら投票のあとどうするかも
   たずねます：1 位の提案を作る、良いアイデアをまとめた計画を作る、または順位を出して止まる。あなたが確認
   または変更します。
2. そのあとは `drover run` がモデルを介さずにループを回します：作成、チェック、レビュー、修正、また次へ。
   新しい worktree でエージェントが出す信頼の確認には自動で答えます。作り手がラウンドを使い切る、CANNOT と
   報告する、止まってしまうときは、`--escalate` の次の作り手がそれまでの編集と未解決の問題を引き継ぎます。
3. 結果は `drover/<id>` へのコミットか、予算（既定 6 ラウンド、12 エージェント、90 分）やエスカレーション
   の一覧を使い切ったときの停止（終了コード 4）です。どちらでも報告があり、マージや push は行いません。

```sh
drover start <id> --goal "..." --verify "pytest -q" --auto \
  --builders pi:openrouter/moonshotai/kimi-k3@medium --escalate codex@high claude:opus@xhigh \
  [--budget rounds=6 agents=12 minutes=90] [--council-plan top|merge|stop]
drover run <id>      # --timeout（480 秒）以内に戻る。running ならもう一度実行
```

受け入れコマンドがなければ、drover は自動モードを拒否します：確かめるものがなければ「完了」に意味がない
からです。`--auto` なしでも `drover run` は同じループを回し、判断が必要なところで戻って調整役があなたに
たずねます。

## コマンド

スキルがこれらを動かしますが、自分で実行することもできます。どのコマンドも JSON を出力します。終了コードは
0 成功、1 チェックまたは判定が不合格、2 使い方の誤り、3 ラウンドを使い切った（ユーザーに確認）、4 自動モードの停止です。

```sh
drover start <id> --goal "..." [--verify "pytest -q"] [--allow "src/*" "tests/*"]
drover build <id> [--agents pi codex]   # 作り手を、それぞれの hc ターミナルで
drover wait <id>                        # このステップの全エージェントがターンを終えるまで
drover check <id>                       # 範囲、受け入れ、スコア、部分の結合、レビュー規模
drover review <id>                      # 別ファミリーの新しいレビュアー。大きければ役割ごとに 1 体
drover guard <id> [--restore]           # チェック後に worktree を誰かが変えたか？
drover verdict <id>                     # 全レビュアーが証拠付きで合格したか？
drover fix <id>                         # 失敗と指摘を、担当の作り手へそのまま渡す
drover commit <id> -m "..."             # チェックとレビューを経た内容だけをコミット
drover close <id>                       # エージェントを終了。worktree とブランチは残る
drover gc [--all] [--yes]               # マージ済みタスクの削除対象を表示
drover setup [--probe] [--agents a b] [--builder a] [--reviewers b]   # 参加するエージェントを選ぶ
drover models [--refresh | --research] [agent...]   # 「モデルと思考の強さ」を参照
drover run <id> [--timeout 480]                     # ループを自動で回す。完了か判断が必要になるまで

drover start <id> --goal "..." --lane web "web/*" --lane api "api/*"    # レーン
drover start <id> --goal "..." --tries 3 --score "python3 bench.py"    # best of N
drover start <id> --goal "<問い>" --council                             # 評議会：
drover propose <id>; drover judge <id>; drover tally <id>              #   提案、匿名採点、順位
```

`drover gc` は、旧レイアウトの worktree も含め、現在のリポジトリのタスクを一覧表示します。`--all` を付けると、
設定された worktree のルート配下にある全リポジトリも検索します。タスクと各パートのブランチがメインのチェックアウトの
`HEAD` にマージ済みか削除済みで、すべての worktree に未コミットの変更がなく、記録された端末がすべて終了済みか削除済みと確認できたタスクが
削除対象です。`--yes` を付けると、対象の worktree と残っているブランチを削除します。

## drover が強制すること

決めるのは調整役、確かめるのは `drover` です。以下はどれもモデルの言葉に頼りません。

- **隔離。** 作り手は `<root>/<repo-name>-<hash6>/<id>` でブランチ `drover/<id>` を使って作業します。
  `<root>` は設定キー `worktrees`（既定値は `~/.drover/worktrees`）で指定し、`<hash6>` はメインのチェックアウト先の解決済み絶対パスを SHA-1 でハッシュ化した値の先頭 6 桁（16 進数）です。
  あなたのチェックアウトには一切触れず、push やマージも行いません。
- **範囲。** `allowed` の外のファイルがあるとチェックは不合格です。移動は削除＋追加として扱うので、範囲外への移動も見逃しません。
- **受け入れ。** 受け入れコマンドは drover 自身が実行します。それが作ったファイルはコミットに入りません。
  追跡中のファイルを書き換えた場合（フォーマッタ、スナップショット更新）は、その編集が誰にも確認されないため不合格になります。
- **別ファミリーがレビュー。** 採用された作り手と同じベンダーのレビュアーは拒否されます。
- **レビュアーは読み取り専用。** `guard` が worktree をチェック時の内容と比較します。編集があればそのレビューは無効で、`--restore` で元に戻せます。
- **証拠。** `repro`（再現手順）も `cite`（引用）もない指摘を含むレビューは無効です。レビューはやり直され、その指摘は作り手に渡されません。
- **レビューはひとつの内容に対するもの。** チェックのたびに、それ以前の内容へのレビューは無効になります。コミットには、チェックした内容そのものへの合格レビューが必要です。
- **レーン**は自分の glob の中に留まります。他のレーンのファイルに触れると不合格で、修正は問題のある部分を担当するレーンだけに送られます。
- **Best of N。** drover がすべての試行を自分で検証し採点します。合格した中で最高スコアが勝ち、他の作り手は終了され、勝者はその後も変わりません。
- **評議会。** 提案は採点の前に A、B、C… と付け直され、どの審査役も自分のファミリーの提案は見ません。
- **コミット**には、チェックとレビューを経た内容だけが入り、作り手、レビュアー、ラウンド数、受け入れコマンドを記した 1 行が付きます。

エージェントは `<worktree>/.drover/` のファイルで報告します。このフォルダは git で自分自身を無視するので変更には
現れず、`hc` に届かないサンドボックス（Codex など）の中でも使えます。

## 制限

- リポジトリで初めて使うとき、Claude Code はそのリポジトリを信頼するか尋ねます。`drover wait` はそのエージェントを
  `needs_look` と報告します。一度答えれば（`hc read <t>` のあと `hc keys <t> ...`）、以後は覚えています。
  Codex は尋ねません。drover が Codex を起動するフォルダを、そのセッションに限って信頼します。その場合 Codex は
  リポジトリ内の `.codex` 設定を読み込むので、信頼できないコードをレビューするときは注意してください。
- `start` は `prepare` を、`check` は受け入れコマンドをフォアグラウンドで実行します。遅い場合は `hc run -- drover check <id>`（`start` も同様）で実行し、調整役が応答できる状態を保ってください。
- pi にはサンドボックスがありません。レビュー時の読み取り専用は、書けないことではなく `guard` で保証されます。
- レーンと試行はそれぞれ専用の worktree（`<root>/<repo-name>-<hash6>/<id>--<part>`）とブランチを持ち、`close` が一覧を出します。
  未追跡の残りもの（`__pycache__`）がある worktree は、ブランチをマージしたあと `git worktree remove --force` が必要です。
- 評議会では、提案に作者名が書かれていないかを確かめる仕組みはありません（プロンプトで禁止しているだけです）。
- pi の一覧はモデルの用途を示さず、長くなりがちです。`only` を設定してから
  `drover models pi --research` を実行してください。`codex debug models` はデバッグ用のコマンドで、変わることがあります。
- Best of N はスコアだけで選びます。スコアが本当に欲しいものを測っていなければ、間違った試行を選びます。実際の実行では、
  最も短い試行が公開パラメータ名を変えており、レビューで差し戻されました。

## 開発

```sh
python3 -m unittest discover tests   # 一時リポジトリと偽の hc を使用。実エージェントは不要
```

プロンプトは `prompts/` にある普通の Markdown、レビューの役割は `prompts/roles/` にあります。役割を増やすには、そこにファイルを追加し `roles` に書きます。

## ライセンス

[MIT](LICENSE)
