# drover

[English](README.md) | [简体中文](README.zh-CN.md) | [日本語](README.ja.md) | **한국어**

> drover는 가축 무리를 먼 길까지 몰고 가는 사람입니다. drover는 여러분의 코딩 에이전트를 하나의 변경이 끝날 때까지 이끕니다.

코딩 에이전트가 모든 일을 혼자 하지 않게 됩니다. 먼저 작업이 얼마나 어려운지 판단하고, **다른 에이전트가
전용 git worktree에서 변경을 만들게 한** 뒤, 결과를 직접 확인하고, **다른 모델 계열의 새 에이전트가
리뷰하게 합니다**. 변경이 클수록 리뷰어가 늘어나고, 각자 한 가지 관점만 맡습니다. 지적 사항은 작성자에게
돌아가며, 모든 검사와 리뷰를 통과할 때까지 반복됩니다. 그때서야 변경이 브랜치에 커밋되고, 병합은 여러분이 합니다.

drover는 [herdr-core](https://herdr.dev)(`hc`) 위에서 동작하므로 모든 에이전트가 살아 있는 터미널입니다.
Herdr 앱에서는 조율 에이전트 아래에 표시되어, 어느 것이든 지켜보고, 방향을 잡아 주고, 직접 넘겨받을 수 있습니다.

## 왜

많은 개발자가 에이전트 팀을 감으로 운영합니다. drover는 *5 agent orchestration patterns backed by
research*(YK Sugi, Google Cloud)에 정리된 연구를 따릅니다.

- **작성자와 검증자를 나눕니다.** 모델은 자기 작업을 잘 평가하지 못하고 자기 출력을 편애하므로, 다른 계열의 새 에이전트가 리뷰합니다.
- **깔끔하게 나뉠 때만 레인으로 나눕니다.** 겹치는 코드를 여러 에이전트가 고치면 에이전트 하나보다 결과가 나쁩니다.
- **자동 검사로 승자를 고를 수 있으면 Best of N.**
- **자동 검사가 없는 열린 질문에는 모델 위원회(council).**
- **큰 변경에는 리뷰어 팀.** 각자 다른 역할을 맡습니다.

drover는 작업마다 패턴을 고르고, 모델의 말에 기대면 안 되는 부분을 강제합니다.

## 동작 방식

```
여러분 ── /drover <목표> ──▶ 조율자 (Claude Code, Herdr 창 안)
                            │ 1. 분류: simple · medium · lanes · best of N · council
                            ▼
                 작성 에이전트, 각자 전용 git worktree에서        (pi, Codex, Claude …)
                            │ 2. drover check: 범위, 인수 명령, 점수, 변경 크기
                            ▼
                 다른 모델 계열의 새 리뷰어                       (1명, 크면 4가지 역할)
                            │ 3. drover guard + verdict: 읽기 전용이었나? 모든 지적에 근거가 있나?
                            ├── 지적 ──▶ 그 부분을 맡은 작성자에게, 다음 라운드
                            ▼
                 4. 브랜치 drover/<id>에 커밋  ─▶  여러분이 병합
```

| 경로 | 쓰는 경우 | 실행되는 것 |
|---|---|---|
| simple | 작고 명확하며 테스트로 바로 확인 가능 | 작성자 1명(또는 조율자 자신), 검사, 커밋 |
| medium | 일반적인 변경 | 작성자 1명, 검사, 리뷰, 모두 통과할 때까지 수정 |
| lanes | 파일을 공유하지 않는 부분들로 나눌 수 있음 | 레인마다 작성자 1명, 각자 전용 worktree. 합친 뒤 medium과 같음 |
| best of N | 어렵지만 자동 점수가 있음 | 2~5번의 시도(모델 계열을 섞어서). 통과한 것 중 최고 점수를 남기고 이후 medium과 같음 |
| council | 어렵고 정답이 없음 | 계열마다 제안하고 다른 제안을 익명으로 평가. 합친 계획을 여러분이 승인하면 medium으로 구현 |

## 필요한 것

- PATH에 [herdr-core](https://herdr.dev)(`hc`). 조율 에이전트는 hc 터미널(예: Herdr 창) 안에서 실행합니다.
- Python 3.9 이상과 git. 그 밖의 의존성은 없습니다.
- 코딩 에이전트 두 개 이상, 가능하면 서로 다른 회사의 것. drover는 Claude Code, Codex, pi, omp, Gemini CLI,
  opencode, Letta Code를 알고 있고, 다른 것도 추가할 수 있습니다([에이전트](#에이전트) 참고).

## 설치

```sh
git clone https://github.com/wangsoft/drover && cd drover && ./install.sh
```

`drover` 명령을 `~/.local/bin`에, `/drover` 스킬을 `~/.agents/skills`(Codex, pi, Cursor, Gemini CLI 등이
읽습니다)와 `~/.claude/skills`(Claude Code)에 링크합니다. 폴더를 옮긴 뒤에는 다시 실행하세요. 업데이트는 `git pull`로, 특정 릴리스에 고정하려면 그 태그를 체크아웃합니다
(`git checkout v0.1.0`, [Releases](https://github.com/wangsoft/drover/releases) 참고). `drover --version`이 지금 버전을 알려 줍니다.

다른 스킬 폴더를 쓰는 에이전트라면 [`npx skills`](https://github.com/vercel-labs/skills)로 스킬을 추가할 수 있습니다:
`npx skills add wangsoft/drover`. 이때도 `./install.sh`로 설치하는 `drover` 명령이 필요합니다. 조율자는 `hc`를
실행할 수 있어야 합니다: Claude Code와 pi는 되지만, Codex는 `workspace-write` 샌드박스 안에서는 안 됩니다.

## Herdr에서 설치

drover는 [Herdr](https://herdr.dev)를 위해 만들어졌습니다. drover가 시작한 작성자와 리뷰어는 모두
시작한 에이전트 아래에 터미널로 표시됩니다.

1. [herdr.dev](https://herdr.dev)에서 Herdr 앱을 설치합니다. Herdr 터미널에서 `hc --version`이
   버전을 출력하는지 확인하세요.
2. Herdr 터미널에서 위의 설치 명령을 실행합니다. 에이전트에게 맡길 수도 있습니다. 창에서 Claude Code를 열고
   *"https://github.com/wangsoft/drover 에서 drover를 설치해 줘. clone 하고 ./install.sh 를 실행"* 이라고 요청하세요.
3. 창에서 새 Claude Code 세션을 시작해 `/drover` 스킬을 불러오게 합니다.
4. drover가 실행되는 동안 작성자와 리뷰어는 사이드바 Agents에서 그 세션 아래에 나열됩니다. 하나를 클릭하면
   들여다볼 수 있고(Keep을 누르면 전용 탭이 생깁니다), 안에 입력해 방향을 잡아 줄 수도 있습니다. `drover wait`가
   `needs_look`이라고 보고하면 그 에이전트는 프롬프트(신뢰 확인 등)에서 기다리는 중입니다. 열어서 답해 주세요.

## 빠른 시작

깨끗하게 커밋된 git 저장소에서, Herdr 창에 Claude Code를 열고 입력합니다.

```
/drover add export_csv(rows, path) to src/report.py, with tests
```

조율자는 어떤 경로를 왜 골랐는지 말한 뒤 작성자와 리뷰어를 시작합니다. 이들은 조율자 아래에 터미널로 보입니다.
마지막으로 브랜치, 커밋, 라운드마다의 검사와 판정, 어떤 에이전트가 작성하고 리뷰했는지를 보고합니다.

## 설정

drover는 이 컴퓨터에 설치된 코딩 에이전트를 씁니다. `drover setup`(`install.sh`가 실행)에서 어떤 에이전트가
참여할지, 기본 작성자와 리뷰어를 고릅니다. 더 설정하려면 `config.example.json`을
`~/.config/drover/config.json`(개인) 또는 `<repo>/.drover.json`(프로젝트, 이쪽이 우선)으로 복사합니다.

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

| 항목 | 의미 |
|---|---|
| `agents` | `이름 → {argv, vendor}`. `argv`는 에이전트를 대화형으로 시작하며, 작업은 마지막 인자로 붙습니다. `vendor`는 모델을 만든 회사입니다. |
| `builder` | 변경을 작성하는 에이전트. 모델과 사고 강도도 지정할 수 있습니다(아래 참고) |
| `reviewers` | 리뷰하는 에이전트. 역할마다 돌아가며 맡습니다. 작성자와 같은 회사의 에이전트는 건너뜁니다. |
| `roles` | 큰 변경의 리뷰 역할(`prompts/roles/<role>.md`). 기본은 보안, 경계 상황, 단순성, UX |
| `large_lines` | 역할마다 리뷰어를 한 명씩 붙이기 시작하는 변경 줄 수(기본 300) |
| `max_rounds` | 사용자에게 묻기 전까지의 작성/수정 라운드 수(기본 3) |
| `prepare` | 새 worktree마다 한 번 실행하는 명령(`uv sync`, `npm ci`). worktree에는 커밋된 파일만 있고 설치된 의존성은 없습니다. 실패하거나 git에 보이는 파일을 남기면 `start`가 오류를 내고 worktree를 삭제합니다. council에서는 실행하지 않습니다. |
| `verify`, `allowed` | 프로젝트의 인수 명령과, 변경이 건드려도 되는 경로(glob) |
| `agents.<이름>.only` | glob: 그 에이전트에서 고를 수 있는 모델(pi는 수십 개를 보여 줄 수 있습니다) |
| `agents.<이름>.models` | 모델별 `use`, `tier`, `cost`, `vendor`. CLI 목록과 조사 결과보다 우선 |

에이전트가 권한을 묻느라 멈추면 안 됩니다. 각 에이전트에 자기 worktree에서 일할 수 있는 플래그를 주세요.
모델과 사고 강도를 고르는 방법은 [모델과 사고 강도](#모델과-사고-강도)를 보세요.

## 에이전트

drover는 어떤 에이전트에도 묶여 있지 않습니다. 아래 에이전트를 알고 있고, 설치된 것을 씁니다:

| 에이전트 | 시작 방법 | 작업 전달 | 모델 | 강도 | hc에 상태 보고 |
|---|---|---|---|---|---|
| Codex | `codex`(workspace-write 샌드박스) | 마지막 인자 | `-m` | `-c model_reasoning_effort=` | 예 |
| Claude Code | `claude --permission-mode auto` | 마지막 인자 | `--model` | `--effort` | 예 |
| pi | `pi` | 마지막 인자 | `--model` | `--thinking` | 예 |
| omp | `omp` | 마지막 인자 | `--model` | `--thinking` | 예 |
| Gemini CLI | `gemini --yolo` | 마지막 인자 | `-m` | — | 아니요 |
| opencode | `opencode --auto` | `--prompt` | `-m` | — | 아니요 |
| Letta Code | `letta --new` | 준비되면 입력 | `-m` | letta 안에서 설정 | 아니요 |

`drover setup`은 버전과 함께 목록을 보여 주고 어떤 것을 참여시킬지 묻습니다. `--probe`는 각 에이전트를 작업 없이
(모델 호출 없이) 한 번 시작해 먼저 로그인이 필요한지 확인합니다.

에이전트의 차례는 hc에 그렇게 보고할 때 끝납니다. 상태를 보고하지 않는 에이전트는 결과 파일을 쓰고 3초 동안
건드리지 않으면 끝난 것으로 봅니다. 상태를 보고하지 않는 에이전트가 멈춘 것은 화면의 대화 상자(신뢰, 로그인)로,
또는 결과 파일 없이 3분 동안 변하지 않는 화면(API 키가 없는 등 보고하지 못하는 오류)으로 알아챕니다. Gemini CLI, opencode, Letta Code는 `--help`와 대조해 확인했습니다(버전은 `drover/agents.json`).

다른 코딩 CLI도 참여할 수 있습니다. 권한을 묻지 않고 대화형으로 시작하는 명령을 적으세요. 작업이 마지막 인자면
`task`는 생략하고, 입력해야 하면 `"send"`로 적습니다:

```json
"agents": { "mycli": { "argv": ["mycli", "--yes"], "vendor": "acme",
                       "task": ["--prompt"], "model": ["--model", "{model}"] } }
```

## 모델과 사고 강도

drover가 에이전트를 받는 곳(`--agents`, `--agent`, `builder`, `reviewers`)이면 어디서나
`agent[:모델][@강도]`로 쓸 수 있습니다. `agent`만 쓰면 그 CLI의 기본 모델과 강도를 씁니다.

```sh
drover build <id> --agents pi:openrouter/moonshotai/kimi-k3@high
drover review <id> --agent claude:opus@xhigh
```

drover는 이를 Claude Code(`--model`, `--effort`), Codex(`-m`, `-c model_reasoning_effort=`),
pi(`--model`, `--thinking`)에 넘깁니다. 다른 CLI라면 그 에이전트에 템플릿을 적으세요:
`"model": ["--플래그", "{model}"]`, `"effort": ["--플래그", "{effort}"]`.

조율자는 작업마다 메뉴에서 모델과 강도를 고릅니다. 간단한 일에는 빠르고 싼 모델을, 어려운 일과 보안
리뷰에는 강한 모델을 높은 강도로 씁니다.

```sh
drover models --refresh    # 각 CLI에 돌릴 수 있는 모델을 묻기
drover models --research   # 각 모델의 용도를 웹에서 찾기
drover models [agent...]   # 메뉴: 제조사, 강도, tier, 가격, 용도
```

- `--refresh`는 각 CLI에 직접 묻습니다: `claude --help`, `codex debug models`, `pi --list-models`.
  Codex는 모델마다 용도도 알려 주지만 나머지는 이름만 줍니다. `install.sh`가 실행합니다.
- `--research`는 웹 검색이 되는 에이전트(기본은 Claude Code, `--agent`로 변경)가 모델을 하나씩 찾아보게
  합니다. 모든 답에는 출처 링크가 있어야 하며, 없으면 버립니다. 모델 자체의 이름만 검색하고 provider
  경로는 검색하지 않습니다(사내 서버 이름이 들어 있을 수 있기 때문입니다). 결과는 90일 동안 보관되고,
  결과가 없는 모델은 다음 실행 때 조사합니다.
- 결과는 `~/.config/drover/models.json`에 들어갑니다. 에이전트의 `models`에 직접 적은 내용이 우선합니다.
- 없는 모델이나 강도는 어떤 에이전트도 시작하기 전에 거부됩니다. 리뷰 규칙은 모델 이름으로 판단한
  제조사로 적용됩니다: pi가 Claude 모델을 돌리면 Claude는 그것을 리뷰할 수 없습니다.

## 자동 모드

`/drover --auto <목표>`: 조율자는 처음에 한 번만 묻고, 그 뒤로는 커밋하거나 멈출 이유가 생길 때까지 진행합니다.

1. 계획을 메시지 하나로 보여 줍니다: 경로, 작성자, 작성자가 끝내지 못할 때 이어받을 에이전트(먼저 더 강한
   모델이나 강도, 다음은 다른 회사), 인수 명령, 변경해도 되는 경로, 예산. 위원회라면 투표 뒤에 무엇을 할지도
   묻습니다: 1위 제안을 만들기, 좋은 아이디어를 합친 계획을 만들기, 또는 순위만 내고 멈추기. 여러분이 확인하거나
   바꿉니다.
2. 그다음 `drover run`이 모델 없이 루프를 돌립니다: 작성, 검사, 리뷰, 수정, 다시 반복. 새 worktree에서 에이전트가
   띄우는 신뢰 확인에는 자동으로 답합니다. 작성자가 라운드를 다 쓰거나, CANNOT을 보고하거나, 멈추면
   `--escalate`의 다음 작성자가 지금까지의 수정과 남은 문제를 이어받습니다.
3. 결과는 `drover/<id>`에 대한 커밋이거나, 예산(기본 6라운드, 에이전트 12개, 90분) 또는 에스컬레이션 목록을 다 쓴
   경우의 중단(종료 코드 4)입니다. 어느 쪽이든 보고가 있으며, 병합이나 push는 하지 않습니다.

```sh
drover start <id> --goal "..." --verify "pytest -q" --auto \
  --builders pi:openrouter/moonshotai/kimi-k3@medium --escalate codex@high claude:opus@xhigh \
  [--budget rounds=6 agents=12 minutes=90] [--council-plan top|merge|stop]
drover run <id>      # --timeout(480초) 안에 돌아옴. running이면 다시 실행
```

인수 명령이 없으면 drover는 자동 모드를 거부합니다: 확인할 것이 없으면 "완료"는 의미가 없기 때문입니다.
`--auto` 없이도 `drover run`은 같은 루프를 돌리고, 결정이 필요한 곳에서 돌아와 조율자가 여러분에게 묻습니다.

## 명령

스킬이 이 명령들을 실행하지만, 직접 실행할 수도 있습니다. 모든 명령은 JSON을 출력합니다. 종료 코드는
0 성공, 1 검사나 판정 불통과, 2 사용법 오류, 3 라운드 소진(사용자에게 확인), 4 자동 모드 중단입니다.

```sh
drover start <id> --goal "..." [--verify "pytest -q"] [--allow "src/*" "tests/*"]
drover build <id> [--agents pi codex]   # 작성자들, 각자 hc 터미널에서
drover wait <id>                        # 이 단계의 모든 에이전트가 자기 차례를 마칠 때까지
drover check <id>                       # 범위, 인수, 점수, 부분 합치기, 리뷰 규모
drover review <id>                      # 다른 계열의 새 리뷰어. 크면 역할마다 한 명
drover guard <id> [--restore]           # 검사 뒤에 누가 worktree를 바꿨나?
drover verdict <id>                     # 모든 리뷰어가 근거와 함께 통과시켰나?
drover fix <id>                         # 실패와 지적을 맡은 작성자에게 그대로 전달
drover commit <id> -m "..."             # 검사와 리뷰를 거친 내용만 커밋
drover close <id>                       # 에이전트 종료. worktree와 브랜치는 남음
drover gc [--all] [--yes]               # 병합된 작업의 정리 대상 미리 보기
drover setup [--probe] [--agents a b] [--builder a] [--reviewers b]   # 참여할 에이전트 고르기
drover models [--refresh | --research] [agent...]   # "모델과 사고 강도" 참고
drover run <id> [--timeout 480]                     # 루프를 스스로 돌림. 완료나 결정이 필요할 때까지

drover start <id> --goal "..." --lane web "web/*" --lane api "api/*"    # 레인
drover start <id> --goal "..." --tries 3 --score "python3 bench.py"    # best of N
drover start <id> --goal "<질문>" --council                             # 위원회:
drover propose <id>; drover judge <id>; drover tally <id>              #   제안, 익명 평가, 순위
```

`drover gc`는 이전 디렉터리 구조의 worktree를 포함해 현재 저장소의 작업을 보여 줍니다. `--all`을 붙이면 설정한
worktree 루트 아래의 모든 저장소도 확인합니다. 작업과 각 파트의 브랜치가 기본 작업 디렉터리의 `HEAD`에 병합됐거나
이미 삭제됐고, 모든 worktree에 커밋하지 않은 변경 사항이 없으며, 기록된 터미널이 모두 종료됐거나 제거된 것으로 확인되면 정리 대상이
됩니다. `--yes`를 붙이면 정리 대상 worktree와 남은 브랜치를 삭제합니다.

## drover가 강제하는 것

결정은 조율자가, 확인은 `drover`가 합니다. 아래 어느 것도 모델의 말에 기대지 않습니다.

- **격리.** 작성자는 `<root>/<repo-name>-<hash6>/<id>`에서 브랜치 `drover/<id>`로 일합니다.
  `worktrees` 설정 키로 `<root>`를 지정하며(기본값은 `~/.drover/worktrees`), `<hash6>`는 메인 체크아웃의 해석된 절대 경로를 SHA-1으로 해시한 값의 처음 여섯 자리 16진수입니다.
  여러분의 체크아웃은 건드리지 않으며, push나 병합도 하지 않습니다.
- **범위.** `allowed` 밖의 파일이 있으면 검사가 실패합니다. 이동은 삭제와 추가로 셈하므로, 범위 밖으로 옮기는 것도 잡아냅니다.
- **인수 검사.** 인수 명령은 drover가 직접 실행합니다. 그 명령이 만든 파일은 커밋에 들어가지 않습니다.
  추적 중인 파일을 고치면(포매터, 스냅숏 갱신) 그 수정을 아무도 확인하지 않은 셈이므로 검사가 실패합니다.
- **다른 계열이 리뷰.** 채택된 작성자와 같은 회사의 리뷰어는 거부됩니다.
- **리뷰어는 읽기 전용.** `guard`가 worktree를 검사 시점의 내용과 비교합니다. 수정이 있으면 그 리뷰는 무효이며 `--restore`로 되돌릴 수 있습니다.
- **근거.** `repro`(재현 방법)도 `cite`(인용)도 없는 지적이 있으면 그 리뷰는 무효입니다. 리뷰를 다시 하고, 그 지적은 작성자에게 보내지 않습니다.
- **리뷰는 한 내용에 대한 것.** 검사할 때마다 그 이전 내용에 대한 리뷰는 무효가 됩니다. 커밋하려면 검사한 바로 그 내용에 대한 통과 리뷰가 필요합니다.
- **레인**은 자기 glob 안에 머뭅니다. 다른 레인의 파일을 건드리면 실패하며, 수정은 문제가 된 부분을 맡은 레인에게만 갑니다.
- **Best of N.** drover가 모든 시도를 직접 검증하고 채점합니다. 통과한 것 중 최고 점수가 이기고, 나머지 작성자는 종료되며, 승자는 이후에도 바뀌지 않습니다.
- **위원회.** 평가 전에 제안을 A, B, C…로 다시 붙이며, 어떤 심사자도 자기 계열의 제안은 보지 않습니다.
- **커밋**에는 검사와 리뷰를 거친 내용만 들어가며, 작성자, 리뷰어, 라운드 수, 인수 명령을 적은 한 줄이 붙습니다.

에이전트는 `<worktree>/.drover/`의 파일로 보고합니다. 이 폴더는 git에서 자기 자신을 무시하므로 변경에 나타나지
않고, `hc`에 닿을 수 없는 샌드박스(Codex 등) 안에서도 동작합니다.

## 한계

- 저장소에서 처음 쓸 때 Claude Code는 그 저장소를 신뢰할지 묻습니다. `drover wait`는 그 에이전트를 `needs_look`으로
  보고합니다. 한 번 답하면(`hc read <t>` 다음 `hc keys <t> ...`) 이후에는 기억합니다.
  Codex는 묻지 않습니다. drover가 Codex를 시작하는 폴더를 그 세션에서만 신뢰합니다. 그러면 Codex가 저장소의
  `.codex` 설정을 불러오므로, 신뢰하지 않는 코드를 리뷰할 때는 주의하세요.
- `start`는 `prepare`를, `check`는 인수 명령을 포그라운드에서 실행합니다. 느리다면 `hc run -- drover check <id>`로(`start`도 마찬가지) 실행해 조율자가 응답할 수 있게 하세요.
- pi에는 샌드박스가 없습니다. 리뷰할 때의 읽기 전용은 쓸 수 없어서가 아니라 `guard`로 보장됩니다.
- 레인과 시도는 각자 전용 worktree(`<root>/<repo-name>-<hash6>/<id>--<part>`)와 브랜치를 가지며, `close`가 목록을 보여 줍니다.
  추적되지 않은 잔여물(`__pycache__`)이 있는 worktree는 브랜치를 병합한 뒤 `git worktree remove --force`가 필요합니다.
- 위원회에서 제안에 작성자 이름이 들어갔는지 확인하는 장치는 없습니다(프롬프트로 금지할 뿐입니다).
- pi의 목록은 모델의 용도를 알려 주지 않고 길어지기 쉽습니다. `only`를 설정한 뒤
  `drover models pi --research`를 실행하세요. `codex debug models`는 디버그용 명령이라 바뀔 수 있습니다.
- Best of N은 점수만으로 고릅니다. 점수가 정말 원하는 것을 재지 못하면 잘못된 시도를 고릅니다. 실제 실행에서
  가장 짧은 시도가 공개 매개변수 이름을 바꿨고, 리뷰에서 되돌려 보냈습니다.

## 개발

```sh
python3 -m unittest discover tests   # 임시 저장소와 가짜 hc 사용. 실제 에이전트 불필요
```

프롬프트는 `prompts/`의 일반 Markdown이고, 리뷰 역할은 `prompts/roles/`에 있습니다. 역할을 추가하려면 거기에 파일을 넣고 `roles`에 적으세요.

## 라이선스

[MIT](LICENSE)
