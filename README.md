# 오픈카톡 자동 수집기 (openchat-collector)

PC 카카오톡의 **오픈채팅방 대화를 주기적으로 텍스트로 저장해 서버(Cloudflare)에 쌓아 두는** 프로그램입니다.
카카오톡이 직접 제공하는 "대화 내용 저장"(Ctrl+S) 기능을 자동으로 눌러 주고, **지난번에 보낸 뒤 새로 생긴 줄만** 서버로 보냅니다.

- 서버: **Cloudflare Workers + D1** (무료 한도로 충분합니다)
- PC: **Windows 전용** `OpenChatCollector.exe` — 카카오톡 PC 창을 조작합니다
- 여러 방: `room_title_keyword` 에 쉼표로 여러 키워드를 적거나 비워 두면 **열린 오픈채팅방을 순서대로 전부** 수집합니다 (v1.1.0)
- 포커스 보강: 오래 대기한 뒤에도 카카오톡 창을 앞으로 꺼낼 수 있게 **Alt 키로 Windows 포커스 잠금을 풀고**, 그래도 안 되면 pywinauto 로 한 번 더 시도합니다 (v1.1.1)
- 중복 방지: 같은 줄은 몇 번을 다시 보내도 한 번만 저장됩니다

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
   ```

   > ③번은 **카카오톡 채팅 창 제목에 들어 있는 글자**입니다. 창 제목이 `서충주 신도시 대화방` 이면 `서충주` 만 넣어도 됩니다.
   > **쉼표로 여러 방**을 적을 수 있고(예: `피클, 뮤즈, AI로 돈`), 비우거나 `*` 로 두면 **지금 열려 있는 채팅방을 전부** 모읍니다.
   > 어떤 제목인지 헷갈리면 `OpenChatCollector.exe --list-windows` 를 실행하면 지금 열린 창과 **수집 대상 방 목록**이 함께 나옵니다.

4. 실행되면 `collector.log` 에 진행 상황이 쌓이고, 화면에는 이렇게 나옵니다.

   ```
   2026-12-12 12:20:03  INFO    OpenChatCollector v1.1.1 시작 — 주기 10분, 수집 범위 '피클' + '뮤즈'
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
- **한 회차에 너무 많을 때**: 방마다 `max_lines_per_run`(기본 5000줄)까지만 보내고, 넘는 오래된 줄은 건너뜁니다(로그에 경고). 첫 수집 뒤에는 새 줄만 가므로 평소에는 걸리지 않습니다.
- **업그레이드**: 예전(v1.0.x) `state.json` 은 방 키워드를 키로 썼는데, 새 버전이 처음 실행될 때 그 지점을 방 제목 키로 옮겨 와서 **처음부터 다시 보내지 않습니다**.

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
| `OpenChatCollector.exe --setup` | 설정 다시 만들기 |
| `OpenChatCollector.exe --verbose` | 자세한 로그로 실행 |

---

## 쌓인 대화 보기 (API)

모든 요청에 `Authorization: Bearer <INGEST_TOKEN>` 헤더가 필요합니다. (`/health` 만 예외)

| 요청 | 설명 |
|---|---|
| `GET /health` | 살아 있는지 확인 → `{"ok":true}` |
| `POST /ingest` | `{"room":"방이름","lines":["줄1","줄2"]}` → `{received, unique, inserted}` |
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
| `카카오톡 창을 앞으로 꺼내지 못했습니다` | Windows 가 백그라운드 프로세스의 창 전환을 막은 경우입니다(ForegroundLockTimeout). v1.1.1 은 Alt 키로 잠금을 풀고 pywinauto 폴백까지 시도합니다. 그래도 나오면 **PC 화면 잠금·절전**을 해제하고, 로그에 찍힌 `지금 포커스를 잡고 있는 창`(예: 전체 화면 게임·원격 접속 창)을 닫아 주세요. |
| `'대화 내용 저장' 대화상자가 뜨지 않았습니다` | ① 화면이 잠겨 있음 → 잠금 해제 ② 카카오톡 채팅 창이 아닌 다른 창에 포커스 ③ 카카오톡 버전에 따라 Ctrl+S 가 안 먹는 경우 → 방 창을 직접 한 번 열어 Ctrl+S 로 저장이 되는지 확인해 보세요. |
| `토큰이 맞지 않습니다(401)` | `config.json` 의 `ingest_token` 과 GitHub Secrets 의 `INGEST_TOKEN` 이 다릅니다. Secrets 를 고쳤다면 **Deploy Worker** 를 다시 실행해 서버 쪽에도 반영해야 합니다. |
| `파일이 갱신되지 않았습니다` | 저장 대화상자에서 저장이 취소된 경우입니다. `export_dir` 경로가 있는지, 파일이 다른 프로그램에 잠겨 있지 않은지 확인하세요. |
| 화면이 잠겨 있어 건너뜁니다 | 정상 동작입니다. PC 를 쓰지 않을 때(잠금)는 카카오톡을 조작할 수 없습니다. |
| 같은 말이 반복되면 한 번만 저장됨 | 중복 제거가 **방 이름 + 줄 내용** 으로 이루어지기 때문입니다. 완전히 똑같은 줄(예: `네`)이 여러 번 오면 첫 한 건만 저장됩니다. 시간 정보까지 들어간 줄이면 구분됩니다. |

## 알아 둘 점 (개인정보·한계)

- 저장되는 것은 **텍스트 대화 내용**입니다. 사진·파일·이모티콘은 카카오톡 저장 파일에 글자로 남지 않습니다.
- 오픈채팅에는 **다른 사람들의 대화와 닉네임**이 들어 있습니다. 이 저장소를 **비공개**로 유지하고, 토큰·`config.json`·`state.json`·`exports/` 는 절대 공유하지 마세요. (`.gitignore` 에 이미 들어 있습니다.)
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
  collector.py              본체 (pywinauto + Win32 API) — v1.1.1 다중 방 + 포커스 보강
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
  test_pc_agent_focus.py    창 포커스(Alt 키 잠금 해제·pywinauto 폴백·잠금 안내) 테스트 (pytest)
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
python collector.py --verbose          # 또는 --once / --selftest / --list-windows
```

exe 를 직접 만들려면 (Windows 에서):

```
pyinstaller --noconfirm --onefile --console --name OpenChatCollector --collect-all pywinauto collector.py
```
