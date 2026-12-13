# 오픈카톡 자동 수집기 (openchat-collector)

PC 카카오톡의 **오픈채팅방 대화를 주기적으로 텍스트로 저장해 서버(Cloudflare)에 쌓아 두는** 프로그램입니다.
카카오톡이 직접 제공하는 "대화 내용 저장"(Ctrl+S) 기능을 자동으로 눌러 주고, **지난번에 보낸 뒤 새로 생긴 줄만** 서버로 보냅니다.

- 서버: **Cloudflare Workers + D1** (무료 한도로 충분합니다)
- PC: **Windows 전용** `OpenChatCollector.exe` — 카카오톡 PC 창을 조작합니다
- 여러 방: `room_title_keyword` 에 쉼표로 여러 키워드를 적거나 비워 두면 **열린 오픈채팅방을 순서대로 전부** 수집합니다 (v1.1.0)
- 개인 방 빼기: `exclude_room_keywords` 에 글자를 적으면 그 제목이 든 방(1:1 대화·'나와의 채팅' 등)은 건너뜁니다 — 예: `"exclude_room_keywords": "오정연"` (v1.2.4, 목록 표기는 v1.2.5)
- 포커스 보강: 오래 대기한 뒤에도 **수집할 방 창(hwnd)** 을 직접 앞으로 꺼냅니다 — 이미 포커스가 있으면 키 입력 없이 넘어가고, `BringWindowToTop`+`SetForegroundWindow` → `SwitchToThisWindow` → (그래도 안 되면) Alt 키로 Windows 포커스 잠금 해제 → pywinauto 폴백 순서입니다 (v1.2.1)
- 자동 업데이트: exe 가 시작할 때와 **수집 사이 대기 중 1분마다** 새 버전을 확인해, 올라오면 **기다리지 않고 스스로 교체·재시작**합니다. `ETag`/`304` 로 확인해 요청 한도는 쓰지 않습니다 (v1.2.2)
- 한글 사용자 폴더: `C:\Users\김지훈\Downloads\...` 처럼 한글이 든 경로에서도 자동 업데이트 교체가 됩니다 — 교체 배치가 폴더 경로 대신 **파일명만** 쓰고, `chcp 65001` 없이 Windows 로캘 인코딩(cp949)으로 씁니다 (v1.2.3)
- 콘솔 명령: 실행 중 콘솔에 **`u`** 또는 **`restart`** 를 치고 엔터를 누르면 대기 시간을 기다리지 않고 바로 업데이트를 확인합니다 — 새 버전이면 교체·재시작, 최신이면 그 자리에서 한 번 더 수집합니다 (v1.2.2)
- 중복 방지: 같은 줄은 몇 번을 다시 보내도 한 번만 저장됩니다. 서버(Worker v1.1.0)는 **이미 저장된 줄은 아예 쓰지 않고**(먼저 읽어서 걸러냄) 진짜 새 줄만 D1 에 넣습니다 — 대화 전체를 다시 올려도 쓰기 0행이라 **D1 무료 한도(하루 10만 행 쓰기)**를 넘기지 않습니다
- 다시 올리기 줄이기: 저장 창이 앞으로 밀려도 지난번 지점을 **파일 앞부분까지** 찾아 새 줄만 보냅니다 (v1.2.5)
- 덮어쓰기 확인 창 없애기: 저장 전에 예전 `.txt` 를 `…txt.prev` 로 옆으로 치워 `"…이(가) 이미 있습니다. 바꾸시겠습니까?"` 창이 뜨지 않습니다 — 저장이 실패하면 예전 파일을 되돌립니다 (v1.2.6)
- 5,000줄 제한 해제: 한 회차 업로드 한도 기본값이 **무제한(`max_lines_per_run: 0`)** 이라 긴 방의 옛 글도 **자르지 않고 전부** 올라갑니다. 옛 `config.json`(config_version 2)은 처음 실행할 때 한도를 0 으로 올리고 `state.json` 커서를 **1회** 비워, 제한 때문에 건너뛰었던 줄까지 자동으로 다시 보냅니다 (v1.2.7)
- 하루 저장 한도: 옛 대화를 한꺼번에 올려 Cloudflare D1 하루 쓰기 한도(계정 전체 10만 행)를 넘기지 않도록, PC 는 하루에 **새 줄 1만 개(`max_new_lines_per_day: 10000`)** 까지만 저장하고 나머지는 다음 날(한국 오전 9시 이후) 이어서 보냅니다 (v1.2.8). 서버(Worker v1.2.0)도 하루 **4만 행**을 넘기면 저장을 멈추고 `429 daily_write_cap` 으로 답해, 같은 계정의 다른 서비스는 계속 저장할 수 있습니다. 쓰지 않던 `collected_at` 인덱스도 빼서 줄마다 쓰기가 1행 줄었습니다
- 카카오톡 자체 팝업 닫기: `[폴더열기 | 확인]` 완료 팝업을 카카오톡이 **창 안에 직접 그려** 자식 버튼 글자가 비어 있어도, 제목 없는 `EVA_Window_Dblclk` 이 포커스를 쥐었거나 작은 창(너비 520·높이 360 이하)이면 그 팝업으로 보고 닫습니다 — 채팅방·메인 창·숨긴 창은 건드리지 않습니다. `WM_CLOSE` 가 안 통하면 오른쪽 아래 `[확인]` 자리를 창 메시지로 누릅니다(커서는 움직이지 않음). 포커스가 실패할 때마다 포커스를 쥔 팝업이면 그 창을 닫고 다시 시도합니다 (v1.2.9)

```
카카오톡 오픈채팅방  ──Ctrl+S──▶  exports/방이름.txt  ──새 줄만──▶  Worker(/ingest)  ──▶  D1
      (PC)                            (PC)                                (Cloudflare)
```

---

## 1단계 — GitHub Secrets 3개 등록 (처음 한 번만)

이 저장소 → **Settings** → 왼쪽 메뉴 **Secrets and variables** → **Actions** → **New repository secret** 을 눌러 아래 3개를 하나씩 만듭니다.

| 이름 | 값 |
|---|---|
| `CLOUDFLARE_API_TOKEN` | Cloudflare → 오른쪽 위 프로필 → **My Profile** → **API Tokens** → **Create Token** → 템플릿 **"Edit Cloudflare Workers"** 선택 → 그대로 **Continue → Create Token** → 나온 토큰 문자열 복사 |
| `CLOUDFLARE_ACCOUNT_ID` | Cloudflare 대시보드 오른쪽(Workers & Pages 화면)에 있는 **Account ID** 복사 |
| `INGEST_TOKEN` | **아무 랜덤 문자열이나 직접 정해서** 넣습니다. 예: `mysecret-9f3a7c21b88e` (PC 와 서버가 이 값으로 서로 확인합니다. 나중에 PC `config.json` 에 똑같이 넣습니다.) |

> `INGEST_TOKEN` 은 Cloudflare 가 아니라 **직접 만드는 비밀번호**입니다. 길고 남이 모를 문자열이면 됩니다.

## 2단계 — Actions 실행 → 서버 배포 + exe 받기

1. 이 저장소의 **Actions** 탭으로 갑니다.
2. 왼쪽에서 **Deploy Worker (Cloudflare)** → 오른쪽 **Run workflow** → 초록 버튼 **Run workflow**.
   - 1~2분 뒤 초록 체크가 뜨면 서버 배포 완료입니다. 실행 화면 **Summary** 에 `Worker 주소: https://openchat-collector.xxxx.workers.dev` 가 적혀 있습니다. **이 주소를 복사해 두세요.**
   - Secrets 를 아직 안 넣었다면 빨간 실패 대신 **"배포를 건너뛰었습니다"** 안내가 뜹니다. 1단계를 하고 다시 실행하면 됩니다.
3. 왼쪽에서 **Build PC EXE (Windows)** → **Run workflow** → 3~5분 뒤 완료됩니다.
   - 실행 파일 받는 곳(둘 중 아무 곳):
     - **Releases** 탭 → **OpenChatCollector 최신 Windows 실행 파일** → `OpenChatCollector.exe`
     - 또는 그 Actions 실행 화면 맨 아래 **Artifacts** → `OpenChatCollector-windows-x64`

## 3단계 — PC에서 실행

1. `OpenChatCollector.exe` 를 **바탕화면이나 `C:\OpenChatCollector` 처럼 쓰기 쉬운 폴더**에 둡니다. (Program Files 처럼 권한이 필요한 곳은 피하세요.)
2. 카카오톡 PC 를 켜고, **수집할 오픈채팅방 창을 열어 둡니다.** (최소화는 괜찮습니다. 창이 닫혀 있으면 찾지 못합니다.)
3. `OpenChatCollector.exe` 를 더블클릭합니다. 처음 실행이면 설정을 물어봅니다.

   ```
   ① Worker URL            : https://openchat-collector.xxxx.workers.dev   ← 2단계에서 복사한 주소
   ② INGEST_TOKEN          : mysecret-9f3a7c21b88e                        ← 1단계에서 정한 값
   ③ 방 제목 키워드         : 피클, 뮤즈, AI로 돈                            ← 여러 방은 쉼표로 (비우면 열린 방 전부)
   ④ 서버에 기록할 방 이름  : (엔터)   ← 비우면 방마다 창 제목 그대로 (다중 방은 엔터)
   ⑤ 수집 주기(분)          : 10      ← 엔터
   ⑥ 대화를 저장할 폴더     : ./exports ← 엔터
   ⑦ GitHub 토큰           : (엔터)   ← 자동 업데이트용. 아래 '자동 업데이트' 참고
   ```

   > ③번은 **카카오톡 채팅 창 제목에 들어 있는 글자**입니다. 창 제목이 `서충주 신도시 대화방` 이면 `서충주` 만 넣어도 됩니다.
   > **쉼표로 여러 방**을 적을 수 있고(예: `피클, 뮤즈, AI로 돈`), 비우거나 `*` 로 두면 **지금 열려 있는 채팅방을 전부** 모읍니다.
   > 어떤 제목인지 헷갈리면 `OpenChatCollector.exe --list-windows` 를 실행하면 지금 열린 창과 **수집 대상 방 목록**이 함께 나옵니다.

4. 실행되면 `collector.log` 에 진행 상황이 쌓이고, 화면에는 이렇게 나옵니다.

   ```
   2026-12-12 12:20:03  INFO    OpenChatCollector v1.2.2 시작 — 주기 10분, 수집 범위 '피클' + '뮤즈'
   2026-12-12 12:20:03  INFO    이번 회차 수집 대상 2개 방: 피클 AI 수익화 연구방 → 뮤즈 AI 연구방
   2026-12-12 12:20:03  INFO    --- [1/2] 피클 AI 수익화 연구방
   2026-12-12 12:20:09  INFO    방 '피클 AI 수익화 연구방' (창: 피클 AI 수익화 연구방 (120)) 수집 시작
   2026-12-12 12:20:14  INFO    대화 저장 완료: ...\exports\피클 AI 수익화 연구방.txt
   2026-12-12 12:20:14  INFO    저장된 줄 37871개 · 이어서 · 새 줄 12개
   2026-12-12 12:20:16  INFO    전송 완료: 보낸 줄 12개 · 새로 저장된 줄 12개 (중복 0개)
   2026-12-12 12:20:16  INFO    --- [2/2] 뮤즈 AI 연구방
   2026-12-12 12:20:31  INFO    전송 완료: 보낸 줄 3개 · 새로 저장된 줄 3개 (중복 0개)
   2026-12-12 12:20:31  INFO    다음 수집: 12:30 (약 10분 뒤) — 창을 닫지 마세요.
   ```

5. 그대로 두면 10분마다 새 대화만 서버에 쌓입니다. **PC 화면 잠금이 걸려 있으면 저장 대화상자를 조작할 수 없어 그 회차는 건너뜁니다.**

### 여러 방을 한꺼번에 모으기 (v1.1.0)

`room_title_keyword` 하나로 여러 오픈채팅방을 차례로 수집합니다.

```json
{
  "room_title_keyword": "피클, 뮤즈, AI로 돈, 로켓그로스",
  "room_name": ""
}
```

- **순서**: 적은 키워드 순서대로 1번방 → 2번방 → … . 한 창이 두 키워드에 걸려도 한 번만 저장합니다.
- **방 이름**: `room_name` 이 비어 있으면 방마다 **창 제목 그대로**(안읽음 숫자만 뺀 값)를 `room` 으로 보내니 방별로 따로 쌓입니다. `state.json` 도 방 제목을 키로 써서 방끼리 섞이지 않습니다. **다중 방이면 `room_name` 은 비워 두세요.** (비우지 않으면 `이름 / 방제목` 으로 나눠 보냅니다.)
- **전부 모으기**: 키워드를 비우거나 `"*"` 로 두면 **지금 열려 있는 카카오톡 채팅방 전부**(카카오톡 메인 창 제외)를 제목 순으로 수집합니다. 방을 새로 열면 다음 회차부터 자동으로 포함됩니다(창이 열려 있어야 함).
- **한 방이 실패해도** 나머지 방은 계속 수집하고, 실패한 방은 `state.json` 의 `last_error` 에 남겨 다음 회차에 다시 시도합니다.
- **한 회차에 너무 많을 때**: 기본은 **무제한**입니다(`max_lines_per_run: 0`, v1.2.7) — 저장된 대화를 자르지 않고 전부 보냅니다(100줄씩 나춰 전송). 직접 `0` 보다 큰 값을 넣으면 그 줄 수만큼만 보내고 넘는 **오래된** 줄은 건너뜁니다(로그에 경고). 첫 수집 뒤에는 새 줄만 가므로 평소에는 걸리지 않습니다.
- **옛 버전에서 올라온 경우(v1.2.7)**: `config.json` 의 `config_version` 이 3 보다 작으면 한도를 자동으로 0 으로 올리고, `state.json` 의 방별 커서를 **한 번만** 비뤄 각 방의 저장된 대화를 처음부터 다시 보냅니다. 이미 서버에 있는 줄은 Worker 가 `skipped_existing` 으로 걸러 D1 쓰기 0행이라 중복·한도 걱정이 없습니다. (`state.json` 의 `backfill_version` 에 완료 세대가 적히므로 다음 실행부터는 다시 비우지 않습니다.)
- **업그레이드**: 예전(v1.0.x) `state.json` 은 방 키워드를 키로 썼는데, 새 버전이 처음 실행될 때 그 지점을 방 제목 키로 옮겨 와서 **처음부터 다시 보내지 않습니다**.

### 개인 방(1:1 · '나와의 채팅') 빼기 (v1.2.4 → v1.2.5)

키워드를 비워 "열린 방 전부"로 모으면 **1:1 대화나 '나와의 채팅'(내 프로필 이름이 제목)** 까지 들어옵니다. `config.json` 의 `exclude_room_keywords` 에 제목 글자를 적으면 그 방은 회차에서 조용히 빠집니다.

```json
{
  "room_title_keyword": "",
  "exclude_room_keywords": "오정연"
}
```

- 목록으로 적어도 됩니다: `"exclude_room_keywords": ["오정연", "나와의 채팅"]` (v1.2.5). 쉼표 문자열(`"오정연, 나와의 채팅"`)과 결과가 같습니다.
- **부분 일치**입니다. `"오정연"` 이면 제목이 `오정연(충일 97)`·`오정연(충일 97) (3)` 인 창이 모두 빠집니다. 반대로 그 글자가 들어간 오픈채팅방도 같이 빠지니 짧은 글자는 피하세요.
- 빠진 방은 로그에 `제외 목록('오정연')에 걸린 방 1개는 건너뜁니다: 오정연(충일 97)` 으로 한 번 찍힙니다. `--list-windows` 로 **수집 대상 방 목록**과 제외 목록을 함께 확인할 수 있습니다.
- 설정을 고친 뒤에는 exe 를 다시 시작하세요(`u`+Enter 는 업데이트 확인이라 설정은 다시 읽지 않습니다).
- 이미 서버(D1)에 쌓인 그 방의 대화는 지워지지 않습니다. 지우려면 아래 **알아 둘 점**의 `DELETE` 문을 쓰세요.

### 자동 업데이트 (v1.2.0 → v1.2.3)

`OpenChatCollector.exe` 는 새 버전이 올라오면 **스스로 내려받아 바꾸고 다시 시작**합니다. 파일을 다시 받아 덮어쓸 필요가 없습니다.

- **언제 확인하나**: 시작할 때 1회, 그리고 **수집 사이 대기 중 60초마다**(v1.2.2). 30분을 통째로 자지 않고 60초마다 깨어 확인하므로, 새 버전이 올라오면 다음 수집을 기다리지 않고 바로 바뀝니다. 간격은 `update_check_minutes`(기본 **1분**, `0` 이면 회차마다)로 조절합니다.
- **요청 한도 걱정 없이**: 릴리스 응답의 **`ETag`** 를 `update_etag.json` 에 저장해 두고 다음 확인 때 `If-None-Match` 로 보냅니다. 바뀐 것이 없으면 GitHub 이 **`304 Not Modified`** 로 답하고, 이때는 **요청 한도(익명 60회/시간)를 쓰지 않으므로** 1분마다 확인해도 한도가 남습니다. `304` 는 콘솔에 찍지 않고 로그 파일에만(DEBUG) 남깁니다.
- **바로 확인하고 싶을 때**: 실행 중인 콘솔 창에 `u` (또는 `update`·`r`·`restart`) 를 치고 **엔터**. 대기 중이어도 즉시 확인해서, 새 버전이면 교체·재시작하고 최신이면 그 자리에서 한 번 더 수집합니다. 같은 일을 `OpenChatCollector.exe --update-now` 로도 할 수 있습니다(이때는 ETag 없이 강제로 확인).
- **어떻게 비교하나**: 지금 실행 중인 exe 의 **SHA-256** 과 GitHub `pc-latest` 릴리스의 `OpenChatCollector.exe` 자산 `digest`(`sha256:…`)를 비교합니다. **같으면 아무 것도 하지 않습니다**(불필요한 16MB 다운로드 없음).
- **바뀌었을 때만**: `OpenChatCollector.exe.new` 로 내려받아 **크기와 sha256 을 다시 검증**한 뒤, `update_collector.bat` 을 띄워 **ping 대기 → `move /y` 로 덮어쓰기 → 새 exe 실행 → bat 자기 삭제** 순서로 교체합니다. 잠시 새 콘솔 창이 떴다가 닫히고, 새 버전 창이 다시 열립니다.
- **한글 사용자 폴더(v1.2.3)**: `C:\Users\김지훈\Downloads\...` 처럼 폴더 이름에 한글이 있어도 교체됩니다. 배치 파일 안에서 `cd /d "%~dp0"` 로 작업 폴더를 먼저 고정하고, exe 와 새 파일이 같은 폴더에 있으면 **파일명만**(`OpenChatCollector.exe`) 씁니다 — 한글 경로 자체가 배치에 들어가지 않습니다. `chcp 65001` 대신 Windows 로캘 코드페이지(cp949/mbcs)로 배치를 써서, 한국어 Windows 의 `cmd.exe` 가 경로를 깨뜨리지 않습니다. (폴더가 서로 다르면 전체 경로, 그 코드페이지에 없는 글자가 있으면 그때만 UTF-8 + `chcp 65001`.)
- **조용히 실패**: 네트워크 끊김·시간 초과·403(속도 제한)·404(권한) 는 **경고 로그만** 남기고 수집을 그대로 계속합니다. 교체에 실패하면 `OpenChatCollector.exe.new` 가 남고 다음 확인 때 다시 시도하며, 결과는 `update.log` 에도 적힙니다.
- **끄고 싶을 때**: `config.json` 에 `"auto_update": false`.

> ⚠️ 저장소를 **비공개**로 바꾸면, 릴리스 정보를 읽으려면 **토큰이 한 번 필요**합니다(지금은 공개라 토큰 없이도 읽습니다). 없으면 `collector.log` 에 `저장소가 비공개라 업데이트 정보를 읽지 못했습니다(404)` 만 남고 수집은 정상으로 돌아갑니다.
>
> 1. GitHub → **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**
> 2. **Repository access**: Only select repositories → `sumk11033-commits/openchat-collector`
> 3. **Permissions → Repository permissions → Contents: Read-only** (그 외는 건드리지 않음)
> 4. 만료일을 정해 만들고, 나온 토큰을 `config.json` 의 `"github_token"` 에 넣으세요. (`--setup` 으로 다시 만들 때 ⑦번에 붙여 넣어도 됩니다.)
>
> 토큰은 `config.json` 에만 두세요. `config.json` 은 `.gitignore` 에 있어 저장소에 올라가지 않습니다.
> 환경변수 `OPENCHAT_GITHUB_TOKEN` 으로 넘겨도 됩니다(둘 다 있으면 `config.json` 이 우선).

| 명령 | 하는 일 |
|---|---|
| `OpenChatCollector.exe --check-update` | 새 버전이 있는지만 확인 (내려받지 않음 · 토큰이 맞는지 확인할 때 좋음) |
| `OpenChatCollector.exe --update-now` | 지금 확인해서 새 버전이 있으면 바로 교체·재시작 (`auto_update` 가 꺼져 있어도 실행) |

### PC를 켤 때 자동으로 시작하기 (선택)

`Win + R` → `shell:startup` → 열린 폴더에 `OpenChatCollector.exe` **바로가기**를 넣어 두면 로그인할 때 자동으로 켜집니다.
(작업 스케줄러를 쓴다면 "로그온할 때" 트리거 + "사용자가 로그온한 경우에만 실행" 으로 만드세요. 화면 잠금 상태에서는 조작이 안 됩니다.)

### 자주 쓰는 명령

| 명령 | 하는 일 |
|---|---|
| `OpenChatCollector.exe` | 설정대로 주기 수집 (평소엔 이걸 실행) |
| `OpenChatCollector.exe --once` | 한 번만 수집하고 종료 (테스트용) |
| `OpenChatCollector.exe --list-windows` | 지금 열려 있는 카카오톡 창 제목과 **수집 대상 방 목록** 보기 |
| `OpenChatCollector.exe --selftest` | 설치 환경 점검 (카카오톡을 건드리지 않음) |
| `OpenChatCollector.exe --test-worker` | Worker 연결·토큰 확인 |
| `OpenChatCollector.exe --check-update` | 새 버전이 있는지만 확인 (내려받지 않음) |
| `OpenChatCollector.exe --update-now` | 새 버전이 있으면 바로 교체·재시작 |
| `OpenChatCollector.exe --setup` | 설정 다시 만들기 |
| `OpenChatCollector.exe --verbose` | 자세한 로그로 실행 |
| (실행 중) `u` · `restart` + Enter | 대기 중이어도 바로 업데이트 확인 — 새 버전이면 교체·재시작, 최신이면 바로 한 번 더 수집 (v1.2.2) |

---

## 쌓인 대화 보기 (API)

모든 요청에 `Authorization: Bearer <INGEST_TOKEN>` 헤더가 필요합니다. (`/health` 만 예외)

| 요청 | 설명 |
|---|---|
| `GET /health` | 살아 있는지 확인 → `{"ok":true}` |
| `POST /ingest` | `{"room":"방이름","lines":["줄1","줄2"]}` → `{received, unique, inserted, skipped_existing}` — `skipped_existing` 은 이미 저장돼 있어 건너뛴 줄 수 (v1.1.0). 하루 상한에 걸리면 들어갈 만큼만 넣고 `capped·deferred·retry_after` 를 붙이며, 다 쓰면 `429 {"error":"daily_write_cap"}` (v1.2.0) |
| `GET /messages?room=방이름&since_id=0&limit=200` | 저장된 줄 읽기 (id 오름차순, `last_id` 로 다음 페이지) |
| `GET /stats` | 방별 개수·최근 수집 시각 |

브라우저 주소창에 그냥 넣으면 토큰이 없어 401 이 나옵니다. 터미널 예시:

```bash
curl -H "Authorization: Bearer mysecret-9f3a7c21b88e" \
     "https://openchat-collector.xxxx.workers.dev/stats"
```

## 문제가 생기면

| 증상 | 원인과 해결 |
|---|---|
| `수집할 카카오톡 채팅방 창을 찾지 못했습니다` | 카카오톡이 꺼져 있거나 그 방 창이 닫혀 있습니다. 방 창을 열고 다시 실행하세요. 로그에 지금 열린 카카오톡 창 목록이 함께 찍힙니다. `--list-windows` 로 제목과 **수집 대상 방 목록**을 확인해 `room_title_keyword` 를 맞춰 주세요. 쉼표로 여러 개를 적었는데 하나만 나오면 오타·창 닫힘을 확인하세요. |
| `카카오톡 창을 앞으로 꺼내지 못했습니다` | Windows 가 백그라운드 프로세스의 창 전환을 막은 경우입니다(ForegroundLockTimeout). v1.2.1 은 ① 이미 포커스가 있으면 그대로 ② `SetForegroundWindow` ③ `SwitchToThisWindow(hwnd)` ④ Alt 키로 잠금 해제 뒤 ②③ 다시 ⑤ pywinauto(`app.window(handle=hwnd)`) 순서로 시도합니다. v1.2.9 는 **포커스를 쥔 창이 카카오톡 자체 팝업(`EVA_Window_Dblclk`, 자식 글자 없음)이면 그 창을 닫고 다시 시도**합니다. 그래도 나오면 **PC 화면 잠금·절전**을 해제하고, 로그에 찍힌 `지금 포커스를 잡고 있는 창`(제목이 없으면 `클래스 … (0x…)` 로 핸들까지 찍힙니다 — 예: `클래스 EVA_Window_Dblclk (0x…) [KakaoTalk.exe]`)을 닫아 주세요. |
| `'대화 내용 저장' 대화상자가 뜨지 않았습니다` | ① 화면이 잠겨 있음 → 잠금 해제 ② 카카오톡 채팅 창이 아닌 다른 창에 포커스 ③ 카카오톡 버전에 따라 Ctrl+S 가 안 먹는 경우 → 방 창을 직접 한 번 열어 Ctrl+S 로 저장이 되는지 확인해 보세요. |
| `다른 이름으로 저장 확인` 창이 떠서 멈춤 — `"…이(가) 이미 있습니다. 바꾸시겠습니까? [예(Y)] [아니요(N)]"` | v1.2.6 부터는 저장 전에 같은 이름의 예전 파일을 `…txt.prev` 로 옆으로 치워 **이 창이 뜨지 않습니다**. 그래도 뜨면(파일을 다른 프로그램이 잠깐 잡고 있었거나 `overwrite_confirm: false` 인 경우) `예(Y)` 를 자동으로 눌러야 합니다 — `config.json` 에서 `"overwrite_confirm": true`(기본값)를 확인하세요. `exports/` 폴더의 `*.txt.prev` 는 저장이 실패해 되돌리지 못한 경우에만 남고, 다음 수집이 성공하면 지워집니다. |
| `토큰이 맞지 않습니다(401)` | `config.json` 의 `ingest_token` 과 GitHub Secrets 의 `INGEST_TOKEN` 이 다릅니다. Secrets 를 고쳤다면 **Deploy Worker** 를 다시 실행해 서버 쪽에도 반영해야 합니다. |
| `파일이 갱신되지 않았습니다` | 저장 대화상자에서 저장이 취소된 경우입니다. `export_dir` 경로가 있는지, 파일이 다른 프로그램에 잠겨 있지 않은지 확인하세요. |
| 화면이 잠겨 있어 건너뜁니다 | 정상 동작입니다. PC 를 쓰지 않을 때(잠금)는 카카오톡을 조작할 수 없습니다. |
| `저장소가 비공개라 업데이트 정보를 읽지 못했습니다(404)` | 자동 업데이트용 `github_token` 이 없거나 만료되었습니다. 위 **자동 업데이트** 절차대로 Fine-grained 토큰(Contents: Read-only)을 만들어 `config.json` 에 넣으세요. 토큰이 없어도 수집은 그대로 됩니다. |
| `업데이트 확인 실패(rate_limit)` | GitHub 요청 한도(403)입니다. 잠시 기다리면 다시 됩니다. 자주 나오면 `github_token` 을 넣으세요(한도가 훨씬 큽니다). |
| `OpenChatCollector.exe.new` 가 계속 남아 있음 | exe 를 바꾸지 못한 경우입니다. 실행 중인 창을 모두 닫고 다시 실행하면 다시 시도합니다. 급하면 `.new` 파일을 `OpenChatCollector.exe` 로 직접 덮어쓰세요. `update.log` 에 시도 기록이 남습니다. |
| 로그에 `304`·`릴리스가 그대로입니다` 가 안 보임 | 정상입니다. 바뀐 것이 없을 때(304)는 콘솔·INFO 로그에 남기지 않고 로그 파일의 DEBUG 로만 남깁니다. `--verbose` 로 실행하면 보입니다. |
| `u` 를 쳤는데 아무 일도 없음 | 콘솔 창을 한 번 클릭해 **포커스**를 준 뒤 입력하세요(작업 표시줄에서 복원한 창은 바로 입력을 못 받을 수 있습니다). |
| 같은 말이 반복되면 한 번만 저장됨 | 중복 제거가 **방 이름 + 줄 내용** 으로 이루어지기 때문입니다. 완전히 똑같은 줄(예: `네`)이 여러 번 오면 첫 한 건만 저장됩니다. 시간 정보까지 들어간 줄이면 구분됩니다. |
| Cloudflare 메일로 `D1 일일 쓰기 한도(10만 행)를 넘었다` | 예전에는 PC 가 방 전체 대화를 다시 올릴 때마다 이미 있는 수천 줄까지 D1 에 쓰려 해서 한도를 넘겼습니다. v1.1.0(Worker)부터는 **이미 저장된 줄은 먼저 읽어 걸러내고 진짜 새 줄만 넣어** 재전송의 쓰기가 0행이 됩니다. PC 도 v1.2.5 에서 다시 올리는 경우를 줄였습니다. 한도는 매일 **UTC 00:00(한국 09:00)** 에 초기화되고, 그 전까지는 쓰기가 `D1_ERROR: too many rows written` 으로 거부될 수 있습니다(이때도 PC 는 다음 회차에 다시 시도합니다). |

## 알아 둘 점 (개인정보·한계)

- 저장되는 것은 **텍스트 대화 내용**입니다. 사진·파일·이모티콘은 카카오톡 저장 파일에 글자로 남지 않습니다.
- 오픈채팅에는 **다른 사람들의 대화와 닉네임**이 들어 있습니다. **수집한 데이터**는 공유하지 마세요: `config.json`·`state.json`·`exports/`·D1 내용은 저장소에 올라가지 않습니다(`.gitignore`). 저장소에는 수집기 **소스와 exe** 만 있습니다.
- `update_etag.json` 은 새 버전 확인에 쓰는 **`ETag`(릴리스 지문)만 담는 작은 파일**입니다. 지워도 다음 확인 때 다시 만들어지고, 그 한 번만 요청 한도를 씁니다.
- 자동 업데이트용 `github_token` 은 **이 저장소의 릴리스 읽기(Contents: Read)만** 주는 Fine-grained 토큰을 쓰세요. 다른 저장소·쓰기 권한은 주지 않아도 됩니다. 토큰을 바꾸면 `config.json` 만 고치면 되고, 프로그램을 다시 받을 필요는 없습니다.
- 지우고 싶을 때: Cloudflare D1 에서 `DELETE FROM messages WHERE room = '방이름';` 을 실행하거나, PC 의 `state.json`·`exports/` 를 지우면 됩니다.
- 카카오톡 정책상 자동화 도구 사용이 제한될 수 있습니다. 본인 계정·본인이 속한 방에서만 쓰세요.

## 폴더 구조

```
worker/                     Cloudflare Worker + D1
  src/index.js              엔드포인트 (/health, /ingest, /messages, /stats)
  schema.sql                D1 테이블 (messages) — 여러 번 실행해도 안전
  wrangler.toml             Worker 설정 (database_id 는 배포 때 자동으로 채워짐)
  package.json              wrangler 설치용
pc-agent/                   Windows PC 수집기
  collector.py              본체 (pywinauto + Win32 API) — v1.2.6 (다중 방·포커스 수정·자동 업데이트(ETag/304·1분 확인·콘솔 명령·한글 경로 교체)·개인 방 제외·덮어쓰기 창 방지)
  config.example.json       설정 예시 → config.json 으로 복사해서 사용
  requirements.txt          pywinauto, requests, pyinstaller
.github/workflows/
  deploy-worker.yml         Worker 배포 + D1 준비 + 배포 확인(실제 ingest 테스트)
  build-pc-exe.yml          Windows 러너에서 OpenChatCollector.exe 빌드 → Releases
tests/
  test_worker_logic.py      Worker 엔드포인트 로직 테스트 (가짜 D1, Node 없이)
  test_pc_agent_logic.py    PC 에이전트 설정·상태·줄 비교 테스트 (스크립트 실행)
  test_pc_agent_flow.py     PC 에이전트 수집 흐름 테스트 (가짜 카톡·가짜 서버, 스크립트 실행)
  test_pc_agent_multiroom.py 다중 방·키워드 파싱·전체 방 선택·worker_url 정리 테스트 (pytest)
  test_pc_agent_focus.py    창 포커스(대상 hwnd 지정·SwitchToThisWindow·Alt 키는 실패 시에만·pywinauto `window(handle=hwnd)`·잠금 안내) 테스트 (pytest)
  test_pc_agent_update.py   자동 업데이트(자산 고르기·sha256 판단·검증·무중단·교체 배치·ETag/304·대기 루프·콘솔 명령) 검증
  test_legacy_scripts.py    위 스크립트 2개도 pytest 한 번에 같이 돌리는 래퍼
  conftest.py               pytest 설정 (위 스크립트는 하위 프로세스로 실행)
```

전체 테스트는 저장소 루트에서:

```
python -m pytest tests -q
```

## 개발자용: 로컬에서 직접 돌리기

```bash
# 서버
cd worker
npm install
npx wrangler d1 create openchat-collector-db     # 최초 1회, 나온 database_id 를 wrangler.toml 에
npx wrangler d1 execute openchat-collector-db --remote --file=./schema.sql
npx wrangler secret put INGEST_TOKEN
npx wrangler deploy

# PC (Windows, Python 3.12)
cd pc-agent
pip install -r requirements.txt
python collector.py --verbose          # 또는 --once / --selftest / --list-windows / --check-update
```

exe 를 직접 만들려면 (Windows 에서):

```
pyinstaller --noconfirm --onefile --console --name OpenChatCollector --collect-all pywinauto collector.py
```
