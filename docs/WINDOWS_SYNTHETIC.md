# Windows 실행 파일과 합성 데이터 모드

`AIHubExplorer.exe` 하나로 Windows PC에서 AI Hub 탐색기를 실행한다. Python 설치, AI Hub 계정, API 키, 인터넷 연결 없이 합성 데이터로 검색 → 파일 선택 → 용량 미리보기 → 다운로드 → 작업 내역까지 전체 흐름을 확인할 수 있다.

![합성 데이터 모드에서 부속 자료 6개를 고르고 파일당 상한 3MB로 미리보기한 화면](images/09_synthetic_preview.png)

## 1. 받기

| 방법 | 절차 |
|---|---|
| GitHub Actions 아티팩트 | 저장소 **Actions → Windows exe** 실행 기록에서 성공한 실행을 열고, 하단 **Artifacts**의 `AIHubExplorer-windows-x64`를 받는다(GitHub 로그인 필요, 30일 보관). 압축을 풀면 `AIHubExplorer.exe`와 SHA-256 값 파일이 있다. |
| 직접 빌드 | 아래 [5. 직접 빌드](#5-직접-빌드)를 따른다. |

받은 파일의 무결성은 PowerShell에서 확인한다.

```powershell
Get-FileHash .\AIHubExplorer.exe -Algorithm SHA256
```

결과가 함께 받은 `AIHubExplorer.exe.sha256.txt`의 값과 같아야 한다.

## 2. 실행

| 실행 방법 | 동작 |
|---|---|
| 더블클릭 | 합성 데이터 모드 웹 탐색기를 시작하고 기본 브라우저로 `http://127.0.0.1:8765/`를 연다. 포트가 사용 중이면 다음 빈 포트를 쓴다. |
| 콘솔 창 | 실행 주소, 저장 위치, 상태 폴더를 표시한다. 창을 닫거나 `Ctrl+C`를 누르면 종료된다. |
| 저장 위치 | 기본 `%USERPROFILE%\AIHub-Downloads\<데이터셋 번호>\` |
| 상태 폴더 | `%LOCALAPPDATA%\aihubeasytool-synthetic` (실제 모드는 `%LOCALAPPDATA%\aihubeasytool`) |

서명되지 않은 실행 파일이므로 처음 실행할 때 Microsoft Defender SmartScreen이 “Windows의 PC 보호” 창을 띄울 수 있다. 출처와 SHA-256을 확인한 뒤 **추가 정보 → 실행**을 누른다.

### 명령 프롬프트·PowerShell 옵션

```powershell
.\AIHubExplorer.exe --port 9000 --output D:\aihub-demo --no-browser
```

CLI 명령도 그대로 쓸 수 있다. 실행 파일에서는 합성 데이터 모드가 기본이다.

```powershell
.\AIHubExplorer.exe search 합성
```

```powershell
.\AIHubExplorer.exe download 900002 --files 920003 --dry-run
```

```powershell
.\AIHubExplorer.exe download 900002 --files 920003 --output D:\aihub-demo
```

```powershell
.\AIHubExplorer.exe jobs
```

| 옵션 | 의미 |
|---|---|
| `--real` | 실제 AI Hub 모드. 목록 갱신·파일 트리·부속 자료 조회는 인터넷 연결이 필요하다. |
| `--port`, `--output`, `--no-browser` | 웹 실행 포트, 저장 루트, 브라우저 자동 열기 끄기 |
| `--worker` | 백그라운드 다운로드 실행기(내부용, 직접 실행하지 않는다) |

## 3. 합성 데이터 구성

모든 이름에 `[합성]`이 붙고 번호는 실제 AI Hub와 겹치지 않는 `900001`~`900006`이다. 화면 상단에는 ‘합성 데이터 모드’ 배너가, 상세 화면에는 공식 페이지 링크 대신 합성 데이터 안내가 표시된다.

| 번호 | 데이터셋 | 원천 형식 | 부속 자료로 재현하는 상황 |
|---|---|---|---|
| 900001 | 스마트양식장 가리비 생육 이미지 | PNG + bbox 라벨 JSON | 영상(링크 없음), 클릭형 첨부 2, 서버 확인 모델, 표시·추정 문서, 로그인 필요 문서 |
| 900002 | 제조 설비 진동 센서 시계열 | 3축 CSV + 이상 구간 라벨 | 서버 확인 모델, 표시·추정 문서 |
| 900003 | 고객 상담 대화 텍스트 | 대화 JSON + 의도 라벨 | 영상, 서버 확인 설명서 |
| 900004 | 스마트홈 음성 명령 | 16 kHz WAV + 전사 라벨 | 클릭형 저작도구, 서버 확인 설명서 |
| 900005 | 농작물 잎 병해 이미지 | PNG + bbox 라벨 | 부속 자료 없음 |
| 900006 | 물류 창고 AMR 주행 로그 | CSV + 이벤트 라벨 | 로그인 필요 모델, 서버 확인 명세서 |

| 특성 | 내용 |
|---|---|
| 결정성 | 같은 파일 번호는 언제 생성해도 같은 바이트다(시드 고정, ZIP 시각 고정). |
| 크기 | 파일당 15 KB~5.2 MB, 목록 표시 크기의 97~101%. 데이터셋 전체 약 4~10 MB. |
| 내용 | 라벨과 원천이 서로 맞는다(예: 이미지의 타원 위치 = bbox, 이상 구간 = CSV 진폭 변화). ZIP마다 `README_합성데이터.md`를 넣는다. |
| 전송 속도 | 진행 단계와 속도를 볼 수 있도록 기본 6 MB/s로 늦춘다. `AIHUB_SYNTHETIC_RATE`(B/s)로 바꾸고 `0`이면 제한하지 않는다. |
| 동일 규칙 | 미리보기, 파일당 상한, 기존 파일 보존, 폴더 잠금, 재시도, 작업 이력은 실제 모드와 같은 코드를 쓴다. 전송 계층만 합성 생성기로 바뀐다. |

### 시연 시나리오

1. 목록에서 `합성` 검색 → 6건, 부속 자료 필터 `AI 모델` → 3건.
2. `900002` → 학습 파일 → `VL_진동.zip` 선택 → 다운로드 미리보기 → 다운로드 시작 → 작업 내역에서 진행·완료 확인.
3. `900001` → 부속 자료 → 전체 선택, 파일당 상한 `3MB` → 미리보기. 서버 확인 모델만 전송 대상이 되고, 클릭형·크기 미확인 항목은 이유와 함께 보류된다.
4. `900006` → 부속 자료 → `경로 이탈 예측 모델` → 다운로드. 로그인 필요 첨부라 HTTP 403으로 실패하고 **다시 시도** 버튼이 나타난다.
5. 같은 파일을 다시 받으면 기존 결과를 보존하고 실패로 기록한다.

![작업 내역: 완료 2건과 로그인 필요 첨부의 실패·재시도 버튼](images/10_synthetic_jobs.png)

## 4. Windows 실제 모드의 범위

| 기능 | Windows `--real` |
|---|---|
| 기본 목록 867개 검색, 목록 갱신, 파일 트리, 부속 자료·공개 설명, 크기 확인 | 동작(공개 API·페이지 HTTPS) |
| 공개 직접 링크 첨부 다운로드 | 동작 |
| 학습 데이터 전송 | 공식 `aihubshell`(bash 스크립트)이 필요하다. Windows 기본 환경에서는 실행할 수 없으므로 WSL 또는 Linux에서 Python 설치판을 사용한다. |
| 로그인 필요 첨부(`login`) | Playwright를 실행 파일에 넣지 않았다. Python 설치판에서 `[browser]` 의존성으로 사용한다. |

## 5. 직접 빌드

Windows 10/11 x64, Python 3.10 이상에서 저장소 루트를 기준으로 실행한다. PyInstaller는 교차 컴파일을 지원하지 않으므로 Windows용 exe는 Windows에서 빌드한다.

```powershell
py -3.12 -m venv .venv
```

```powershell
.venv\Scripts\python -m pip install ".[test]" "pyinstaller>=6.10,<7"
```

```powershell
.venv\Scripts\python -m unittest discover -s tests -v
```

```powershell
.venv\Scripts\pyinstaller --noconfirm --clean packaging\AIHubExplorer.spec
```

```powershell
.venv\Scripts\python packaging\smoke_test.py dist\AIHubExplorer.exe
```

결과는 `dist\AIHubExplorer.exe`다. `.github/workflows/windows-exe.yml`이 같은 절차를 `windows-latest`에서 자동으로 수행한다.

| 파일 | 역할 |
|---|---|
| `src/aihubeasytool/synthetic.py` | 합성 목록·트리·부속 자료·크기 확인·파일 생성 |
| `src/aihubeasytool/osutil.py` | Windows/POSIX 공통 파일 잠금, 프로세스 식별, 상태 폴더, 분리 실행 |
| `src/aihubeasytool/desktop.py` | 실행 파일 진입점(웹 자동 실행, CLI 위임, `--worker`) |
| `packaging/AIHubExplorer.spec` | PyInstaller 단일 파일 명세(정적 웹 자원·기본 목록 포함, Playwright 제외) |
| `packaging/smoke_test.py` | 빌드 결과 실행 검증(CLI 검색·다운로드, 웹 기동, 백그라운드 작업, 첨부) |

## 6. 검증 기록

| 일자 | 환경 | 결과 |
|---|---|---|
| 2026-12-17 | GitHub Actions `windows-latest`, Python 3.12.10, PyInstaller 6.22.3 | 단위·E2E 테스트 38개 중 36개 통과, 2개 건너뜀(Chrome 필요 1, POSIX 셸 스크립트 1). exe 빌드 17 MB, 스모크 테스트 통과(8.7초) |
| 2026-12-17 | Linux, Python 3.13, PyInstaller 6.22.3 | 테스트 38개 중 37개 통과, 1개 건너뜀(Chrome 필요). Linux 단일 실행 파일 스모크 테스트 통과, 브라우저에서 합성 시연 시나리오 1~4 확인 |

## 7. 문제 해결

| 증상 | 조치 |
|---|---|
| 브라우저가 열리지 않는다 | 콘솔에 표시된 주소를 브라우저에 직접 입력한다. |
| 실행 직후 창이 닫힌다 | 명령 프롬프트에서 `AIHubExplorer.exe`를 실행해 오류 메시지를 확인한다. |
| “같은 데이터셋 폴더에서 다른 다운로드가 실행 중입니다” | 같은 데이터셋 작업이 끝난 뒤 **다시 시도**를 누른다. |
| “기존 파일을 보존했습니다” | 저장 위치의 기존 파일을 옮기거나 `--output`으로 다른 폴더를 지정한다. |
| 실행이 느리다 | 단일 파일은 실행할 때마다 임시 폴더에 압축을 푼다. 백신 실시간 검사가 첫 실행을 늦출 수 있다. |
| 합성 데이터를 처음 상태로 되돌리기 | 프로그램을 종료한 뒤 `%LOCALAPPDATA%\aihubeasytool-synthetic` 폴더를 삭제한다. |
