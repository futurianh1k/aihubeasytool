# AI Hub 탐색기 (aihubeasytool)

Linux PC나 연구 서버에서 [AI Hub](https://aihub.or.kr) 데이터셋을 검색하고, 학습 파일과 부속 자료의 용량을 근거와 함께 확인한 뒤 필요한 항목만 받는 로컬 웹·CLI 프로그램이다. 기본 목록 867개는 API 키 없이 오프라인에서도 검색할 수 있다.

Windows PC에서는 단일 실행 파일 `AIHubExplorer.exe`를 더블클릭해 바로 쓸 수 있다. 실행 파일은 기본으로 **합성 데이터 모드**로 동작하므로 AI Hub 계정·API 키·인터넷 없이 검색부터 다운로드, 실패·재시도까지 전체 흐름을 시연할 수 있다. [Windows 실행 파일과 합성 데이터 안내](docs/WINDOWS_SYNTHETIC.md)

![데이터셋 상세 화면에서 라벨 파일 하나를 선택하고 다운로드 미리보기를 연 모습](docs/images/04_preview.png)

| 바로 가기 | 내용 |
|---|---|
| [발표 자료 (PPTX)](docs/presentation/aihubeasytool_발표자료.pptx) · [PDF](docs/presentation/aihubeasytool_발표자료.pdf) | 기획 의도, 시스템 구조, LLM 활용·디버깅 과정, 실행 결과 (10장) |
| [Windows 실행 파일·합성 데이터](docs/WINDOWS_SYNTHETIC.md) | `AIHubExplorer.exe` 받기·실행, 합성 데이터셋 6종과 시연 시나리오, 직접 빌드 |
| [시연 영상 (23초, MP4)](docs/demo/aihub-explorer-demo.mp4) | 검색 → 파일 선택 → 미리보기 → 부속 자료 → 작업 내역 |
| [제품 요구사항](docs/PRD.md) · [구현 구조](docs/SCAFFOLD.md) · [개발 계획](docs/DEVELOPMENT_PLAN.md) | R1~R8 요구사항, 모듈 계약, 단계별 인수 기준과 참고 구현 리뷰 |

## 목차

1. [프로젝트 개요](#1-프로젝트-개요)
2. [주요 기능](#2-주요-기능)
3. [시스템 구조](#3-시스템-구조)
4. [실행 환경 설정](#4-실행-환경-설정)
5. [구동 명령어](#5-구동-명령어)
6. [실행 결과 화면](#6-실행-결과-화면)
7. [테스트와 검증](#7-테스트와-검증)
8. [개발 과정: LLM 활용과 핵심 프롬프트](#8-개발-과정-llm-활용과-핵심-프롬프트)
9. [문제 해결 과정](#9-문제-해결-과정)
10. [한계와 후속 과제](#10-한계와-후속-과제)

## 1. 프로젝트 개요

### 기획 배경

| 문제 | 내용 |
|---|---|
| 전체 다운로드 중심 | 기존 `aihub-download.sh`는 데이터셋 번호 단위로 전체를 받는다. 라벨 구조만 확인하려 해도 원천 데이터까지 내려받아야 한다. 593번 가리비 데이터는 라벨 파일 `TL1.zip`이 108 MB, 전체는 페이지 표시량 기준 약 12.1 GB다. |
| 흩어진 부속 자료 | 저작도구, AI 모델, 각 설명서, 교육 영상이 상세 페이지마다 직접 링크 또는 클릭형 버튼 등 서로 다른 방식으로 제공된다. |
| 근거 없는 용량 | 페이지 표시량, 서버가 확인한 크기, 확인할 수 없는 항목이 구분되지 않아 서버 저장 공간을 계획하기 어렵다. |

### 목표와 범위

- **대상 사용자**: AI Hub 데이터를 학습·교육에 쓰는 연구자와 교육자
- **운영 환경**: 개인용 Linux PC 또는 연구 서버 한 대. 파일은 프로그램을 실행하는 장비에 저장한다.
- **핵심 가치**: 데이터셋을 찾고, 필요한 파일만 고르고, 근거가 분명한 용량과 저장 경로를 확인한 뒤 전송한다. 웹과 CLI는 같은 선택에 대해 같은 결과를 낸다.

## 2. 주요 기능

| 구분 | 기능 | 관련 요구사항 |
|---|---|---|
| 검색 | 기본 목록 867개 오프라인 검색, 온라인 목록 갱신(`sync`), 마지막 갱신 시각 표시 | R1 |
| 학습 파일 | 원래 폴더 구조의 파일 트리, 파일 키·표시 용량, 단일·복수·전체 선택 | R2 |
| 부속 자료 | 공개 상세 페이지에서 저작도구·모델·설명서·교육 영상과 공개 설명(문단·표·그림) 색인, 자료 종류별 검색 필터 | R3 |
| 용량 근거 | `서버 확인`·`표시·추정`·`미확인`을 구분해 합계를 따로 집계. 크기 조회만으로는 파일을 저장하지 않음 | R4 |
| 미리보기 | 선택 파일, 예상 작업 공간(병합·압축 해제 고려), 여유 공간, 최종 경로 확인. 첨부 파일당 상한(`--max-file-size 1GB`) | R5 |
| 전송 | 학습 파일은 공식 `aihubshell`과 API 키로, 로그인이 필요한 첨부는 사용자가 직접 로그인한 브라우저 세션으로 처리 | R6 |
| 작업 관리 | 웹 백그라운드 작업, 진행 단계·수신량·속도, 실패 원인, 결과 경로, 재시도 | R7 |
| 호환성 | 기존 스크립트의 저장 경로, `AIHUBAPIKEY`·GPG 키, 폴더 잠금(`flock`) 공유. 키·쿠키를 로그와 이력에서 제외 | R8 |
| 합성 데이터 | `--synthetic` 또는 `AIHUB_SYNTHETIC=1`. 결정적으로 생성한 데이터셋 6종(이미지·시계열·텍스트·음성)과 부속 자료로 크기 근거·상한 보류·로그인 실패·재시도를 재현. 상태 폴더를 분리하고 화면에 합성 모드를 표시 | 시연 |
| Windows 실행 파일 | PyInstaller 단일 파일 `AIHubExplorer.exe`. 더블클릭으로 웹 탐색기와 브라우저 자동 실행, CLI 명령 위임. GitHub Actions `windows-latest`에서 테스트·빌드·스모크 검증 | 배포 |

## 3. 시스템 구조

CLI와 로컬 웹은 같은 공통 계층(검색·미리보기·작업 실행)을 호출한다. 외부 연계는 세 개의 어댑터로 분리했다.

```mermaid
flowchart TB
    subgraph UI["사용자 접점"]
        CLI["CLI · aihub"]
        Web["로컬 웹 · FastAPI + HTML/JS<br/>127.0.0.1 전용"]
    end
    subgraph Core["공통 계층"]
        Service["service.py<br/>조회·캐시 갱신"]
        Catalog["catalog.py<br/>목록·트리 파서"]
        Index["indexing.py<br/>부속 자료 색인"]
        Plan["downloads.py<br/>미리보기·상한·여유 공간"]
        Jobs["jobs.py · worker.py<br/>작업 실행·복구·재시도"]
    end
    subgraph Ext["저장·외부 연계"]
        DB[("storage.py<br/>SQLite")]
        Shell["shell.py → 공식 aihubshell"]
        Site["site.py → aihub.or.kr HTTPS"]
        Browser["browser.py → Playwright 로그인"]
    end
    Disk["작업 폴더 .aihub-work/작업ID → 결과 폴더 aihub-downloads/번호"]
    CLI & Web -->|같은 함수 호출| Plan
    Plan -->|조회·전송·기록| Shell
    Shell -->|검증 후 게시 · flock 잠금| Disk
```

화살표는 계층 간 호출 방향을 대표로 표시한다. 공통 계층의 각 모듈은 필요한 어댑터와 SQLite를 직접 사용한다.

| 모듈 | 책임 |
|---|---|
| `cli.py` | argparse 명령, 표·JSON 출력, 종료 코드 |
| `web/app.py`, `web/static/` | FastAPI API와 한국어 단일 페이지 화면. 루프백 바인딩, 허용 호스트, POST 헤더·Origin 검사, CSP 적용 |
| `catalog.py` | 목록 파서(이름 속 쉼표 보존), 파일 트리 파서(전체 상대경로 보존), 응답 본문 검증 |
| `service.py`, `indexing.py` | 조회와 캐시 갱신, 공개 상세 페이지 순차 색인 |
| `downloads.py` | 선택 검증, 근거별 용량 합계, 여유 공간·상한 판정, 안전한 경로 결합과 결과 게시 |
| `jobs.py`, `worker.py` | 작업 등록·실행, 진행 단계, 중단 복구, 재시도, 데이터셋 폴더 잠금 |
| `adapters/shell.py` | `aihubshell` 조회·전송, API 키 전달(환경변수 → GPG → 숨김 입력) |
| `adapters/site.py` | 공개 상세 HTML 파싱, `HEAD`·`Range` 크기 확인, 리다이렉트별 도메인 검증 |
| `adapters/browser.py` | Playwright 대화형 로그인, 클릭형 첨부 처리, 원인별 실행 실패 안내 |
| `storage.py` | SQLite 스키마(`datasets`, `dataset_files`, `resources`, `jobs`)와 트랜잭션 |

상세 계약은 [구현 구조](docs/SCAFFOLD.md)에 정리했다.

## 4. 실행 환경 설정

| 항목 | 조건 | 용도 |
|---|---|---|
| OS | Linux (Ubuntu 등), Windows 10/11 x64 | Linux는 기존 스크립트와 같은 디렉터리 `flock`을, Windows는 잠금 파일(`msvcrt`)을 사용한다. Windows의 학습 데이터 전송은 bash용 `aihubshell`이 필요하므로 합성 모드 또는 WSL을 사용한다. |
| Python | 3.10 이상 | 패키지 실행. 3.13에서 테스트했다. |
| 네트워크 | `aihub.or.kr`, `api.aihub.or.kr` HTTPS | 목록 갱신, 파일 트리, 상세 페이지 조회. 기본 목록 검색은 오프라인에서 동작한다. |
| `aihubshell` | PATH에 설치 | 학습 데이터 **전송**. [AI Hub 공식 다운로드 안내](https://www.aihub.or.kr/devsport/apishell/list.do)를 따르고, 해당 데이터셋의 다운로드 승인을 받아야 한다. |
| API 키 | `AIHUBAPIKEY` 환경변수 또는 GPG 암호화 파일 | 학습 데이터 전송. CLI는 대화형 숨김 입력도 지원한다. |
| GnuPG | 선택 | `./aihub-download.sh --save-key`로 키를 암호화해 저장할 때 |
| Chrome/Chromium | 선택 (`[browser]` 의존성) | 로그인이 필요한 첨부. 없으면 `.venv/bin/playwright install chromium`으로 준비한다. |

### 설치

저장소 루트에서 실행한다.

```bash
python3 -m venv .venv
```

```bash
.venv/bin/python -m pip install -e '.[browser]'
```

테스트까지 실행하려면 `test` 의존성을 함께 설치한다.

```bash
.venv/bin/python -m pip install -e '.[browser,test]'
```

### API 키 준비

다음 중 하나를 사용한다. 키는 화면, 명령 이력, DB, 로그에 남기지 않는다.

```bash
./aihub-download.sh --save-key
```

```bash
export AIHUBAPIKEY='발급받은-키'
```

웹 작업은 실행 환경의 `AIHUBAPIKEY` 또는 이미 잠금 해제된 GPG 키를 사용한다. 키가 없으면 작업이 ‘실패’로 기록되고 설정 방법을 안내한다.

### 상태와 저장 위치

| 대상 | 위치 |
|---|---|
| SQLite와 로그인 세션 | `$XDG_STATE_HOME/aihubeasytool` (기본 `~/.local/state/aihubeasytool`, Windows `%LOCALAPPDATA%\aihubeasytool`) |
| 합성 데이터 모드 상태 | 같은 위치의 `aihubeasytool-synthetic` 폴더. 폴더마다 출처를 기록해 실제 목록과 섞이지 않는다. |
| 결과 파일 | 실행 디렉터리의 `aihub-downloads/<데이터셋 번호>/` 또는 `--output`으로 지정한 루트 |
| 시도별 부분 파일 | 저장 루트 아래 `.aihub-work/<작업ID>/` |
| 암호화된 API 키 | `$XDG_CONFIG_HOME/aihub/api-key.gpg` (기본 `~/.config/aihub/api-key.gpg`) |

## 5. 구동 명령어

### 웹 탐색기

```bash
.venv/bin/aihub web
```

브라우저에서 [로컬 탐색기](http://127.0.0.1:8765)를 연다. 웹은 루프백에서만 수신한다. 서버의 저장 위치와 포트는 다음처럼 지정한다.

```bash
.venv/bin/aihub web --output /data/aihub --port 8765
```

원격 서버는 로컬 PC에서 SSH 포트 포워딩으로 연결한다.

```bash
ssh -L 8765:127.0.0.1:8765 사용자@서버
```

### CLI 명령 요약

모든 명령은 `--json`으로 기계 판독용 출력을 낼 수 있다.

| 명령 | 설명 |
|---|---|
| `aihub search [검색어] [--kind 종류] [--page N]` | 로컬 목록 검색. `--kind`는 `tool`, `tool_manual`, `model`, `model_manual`, `video`, `document` |
| `aihub sync` | 공식 데이터셋 목록 갱신 |
| `aihub index [--limit N] [--refresh]` | 공개 상세 페이지의 부속 자료를 순차 색인. 기본은 미색인 페이지만 처리 |
| `aihub info <번호>` | 데이터셋 정보와 공식 페이지 |
| `aihub files <번호> [--refresh]` | 학습 파일 트리와 표시 용량 |
| `aihub resources <번호> [--check-size]` | 부속 자료·영상·설명과 첨부별 크기 확인 |
| `aihub download <번호> (--files ID,ID \| --all \| --resource ID,ID) [--max-file-size 1GB] [--output 경로] [--dry-run]` | 미리보기 또는 선택 다운로드 |
| `aihub jobs` | 최근 작업, 진행 단계, 실패 원인, 결과 경로 |
| `aihub retry <작업ID>` | 실패·중단 작업 재실행 |
| `aihub login` | 그래픽 세션에서 AI Hub 직접 로그인 후 세션 저장 |
| `aihub web [--port N] [--output 경로]` | 로컬 웹 탐색기 시작 |
| `aihub --synthetic <명령>` | 계정·API 키 없이 합성 데이터로 같은 명령 실행 (`AIHUB_SYNTHETIC=1`과 같음) |

### 합성 데이터 모드와 Windows 실행 파일

```bash
.venv/bin/aihub --synthetic web
```

```bash
.venv/bin/aihub --synthetic download 900002 --files 920003
```

Windows에서는 `AIHubExplorer.exe`를 더블클릭하면 같은 웹 탐색기가 합성 데이터 모드로 열린다. 받는 방법, 옵션, 합성 데이터셋 구성과 시연 순서는 [Windows 실행 파일과 합성 데이터 안내](docs/WINDOWS_SYNTHETIC.md)에 정리했다.

### 예시: 가리비 라벨 파일 하나만 받기

```bash
source .venv/bin/activate
```

```bash
aihub search 가리비
```

```bash
aihub files 593
```

```bash
aihub download 593 --files 51937 --dry-run
```

```bash
aihub download 593 --files 51937 --output /data/aihub
```

```bash
aihub jobs
```

`--files 51937,51939`로 여러 파일을 지정한다. 데이터셋 전체는 `--all`로 명시적으로 선택한다.

### 예시: 부속 자료 확인과 상한 적용

```bash
aihub sync
```

```bash
aihub resources 593 --check-size --json
```

```bash
aihub download 593 --resource <자료ID> --max-file-size 1GB --dry-run
```

자료 ID는 `resources` 출력의 첫 열에서 확인한다. 미리보기를 확인한 뒤 같은 명령에서 `--dry-run`을 빼면 전송한다. 상한이 있으면 정확한 크기가 확인된 첨부만 전송 대상에 포함하고, 추정·미확인 항목은 보류한다. 웹에서는 ‘부속 자료 색인’ 버튼으로 최대 20개씩 색인한다.

### 로그인이 필요한 첨부

그래픽 세션의 터미널에서 `aihub login`을 실행하고 열린 공식 사이트에서 직접 로그인한다. 저장한 세션은 같은 OS 사용자로 실행한 웹·CLI가 공유한다. 클릭형 첨부는 공식 창에서 진행하며, 전용 전송기가 별도 폴더에 저장할 때는 ‘첨부파일 저장’ 창에서 해당 파일을 선택하면 작업 폴더로 복사한다.

SSH로 접속한 서버에서 브라우저 로그인을 할 때는 다음 순서를 따른다.

1. **로컬 PC**에서 X 서버를 실행한다(Linux 데스크톱의 X11/XWayland, macOS의 XQuartz, Windows의 MobaXterm 내장 X 서버 등). 로컬 터미널에서 `ssh -X 사용자@서버`로 새 연결을 연다.
2. **서버 터미널**에서 `echo "$DISPLAY"`를 실행한다. `localhost:10.0`처럼 값이 보이면 프로젝트 폴더에서 `.venv/bin/aihub login`을 실행한다. 값이 비어 있으면 로컬 X 서버와 SSH 서버의 X11 전달 설정을 확인한다. [OpenSSH X11 전달 안내](https://man.openbsd.org/ssh.1#X11_FORWARDING)
3. 로컬 PC에 나타난 AI Hub 창에서 로그인하고 서버 터미널에서 Enter를 누른다. 클릭형 첨부도 브라우저 창이 필요하므로 이 SSH 연결을 유지한 채 CLI 또는 웹 서버를 실행한다.

API 키로 승인된 학습 파일을 받는 작업은 일반 SSH 터미널에서 바로 실행할 수 있다.

### 기존 스크립트 호환

```bash
./aihub-download.sh 593
```

```bash
DATASETKEY=593 ./aihub-download.sh
```

기존 스크립트와 새 도구는 같은 결과 폴더와 `flock` 잠금을 사용하므로 같은 데이터셋을 동시에 받지 않는다. 충돌하는 기존 파일은 보존한다.

## 6. 실행 결과 화면

아래 화면은 2026년 12월 15일 실제 AI Hub 공개 목록을 동기화(865개)하고 593번 데이터셋을 조회해 캡처했다. API 키는 설정하지 않았다. [시연 영상 보기 (23초)](docs/demo/aihub-explorer-demo.mp4)

| 데이터셋 목록 | 학습 파일 트리 |
|---|---|
| ![865개 데이터셋 목록과 검색, 부속 자료 필터](docs/images/01_catalog.png) | ![593번 파일 4개를 원래 폴더 구조로 표시하고 TL1.zip을 선택한 화면](docs/images/03_files.png) |
| **부속 자료** | **작업 내역** |
| ![교육 영상 1개와 첨부 6개, 크기 근거와 접근 상태](docs/images/05_resources.png) | ![API 키가 없어 실패한 작업의 원인과 저장 위치, 재시도 버튼](docs/images/07_jobs.png) |
| **공개 설명** | **모바일 레이아웃 (390px)** |
| ![상세 페이지의 공개 설명 표를 보존해 표시](docs/images/06_sections.png) | ![모바일 폭에서 본 학습 파일 트리](docs/images/08_mobile.png) |

합성 데이터 모드(Windows 실행 파일 기본 모드)의 화면이다. 상단 배너로 모드를 구분하고, 실제 모드와 같은 미리보기·보류·실패·재시도 규칙을 적용한다.

| 합성 데이터 부속 자료 미리보기 (상한 3MB) | 합성 데이터 작업 내역 |
|---|---|
| ![서버 확인 2개 전송, 클릭형·크기 미확인 4개 보류](docs/images/09_synthetic_preview.png) | ![완료 2건과 로그인 필요 첨부의 HTTP 403 실패, 재시도 버튼](docs/images/10_synthetic_jobs.png) |

같은 시점의 CLI 출력이다.

```text
$ aihub files 593
51937  111.지능형 스마트양식장 통합 데이터(가리비)/01.데이터/1.Training/라벨링데이터/TL1.zip  108 MB
51938  111.지능형 스마트양식장 통합 데이터(가리비)/01.데이터/1.Training/원천데이터/TS1.zip  11 GB
51939  111.지능형 스마트양식장 통합 데이터(가리비)/01.데이터/2.Validation/라벨링데이터/VL1.zip  14 MB
51940  111.지능형 스마트양식장 통합 데이터(가리비)/01.데이터/2.Validation/원천데이터/VS1.zip  1 GB

$ aihub download 593 --files 51937 --dry-run --output /data/aihub
51937  111.지능형 스마트양식장 통합 데이터(가리비)/01.데이터/1.Training/라벨링데이터/TL1.zip  108 MB
확인 0 B · 추정 113,246,208 B · 미확인 0개
작업 공간 226,492,416 B · 여유 공간 64,230,899,712 B · 저장 위치 /data/aihub/593

$ aihub download 593 --resource model_manual-b909d4f97c04,model-71427efc2fbf --max-file-size 1GB --dry-run
확인 0 B · 추정 0 B · 미확인 2개
보류  model_manual-b909d4f97c04  정확한 파일 크기 미확인
보류  model-71427efc2fbf  정확한 파일 크기 미확인
전송 가능한 선택 항목이 없습니다.
```

웹 미리보기의 추정 용량(113.25 MB)과 작업 공간(226.49 MB)은 CLI `--dry-run`의 바이트 값과 같다. 비로그인 상태에서는 첨부의 정확한 크기를 받을 수 없으므로 ‘미확인’으로 남기고, 상한을 적용하면 전송 대상에서 보류한다.

## 7. 테스트와 검증

```bash
.venv/bin/python -m unittest discover -s tests -v
```

| 테스트 파일 | 검증 대상 |
|---|---|
| `tests/test_catalog.py` | 목록 867개와 이름 속 쉼표, 593번 실제 트리의 전체 경로, 502·빈 응답·오류 HTML 거부 |
| `tests/test_site.py` | 상세 페이지 파싱과 안정적 자료 ID, 만료 URL 비저장, `HEAD`·`Range` 크기 판정, 리다이렉트 검증 |
| `tests/test_workflow.py` | 웹·CLI 동일 미리보기, 상한과 실제 수신량, 중단 복구, 기존 파일 보존, 폴더 잠금, 교차 출처 요청 차단 |
| `tests/test_browser.py` | 브라우저 실행 실패 원인별 안내, 클릭형 첨부와 전용 전송기 파일 선택 |
| `tests/test_synthetic.py` | 외부 호출 차단 상태의 합성 모드 E2E(웹·CLI 다운로드, 상한 보류, 로그인 실패, 백그라운드 재시도), 결정적 생성·크기, 상태 폴더 출처 분리, 파일 잠금·하드 링크 대체 복사 |
| `packaging/smoke_test.py` | 빌드한 실행 파일 구동 검증: CLI 검색·다운로드, 웹 기동, `--worker` 백그라운드 작업, 첨부 |

| 실행 일자 | 환경 | 결과 |
|---|---|---|
| 2026-12-17 | GitHub Actions `windows-latest`, Python 3.12 | 38개 중 36개 통과, 2개 건너뜀(Chrome 필요 1, POSIX 셸 스크립트 1). `AIHubExplorer.exe` 17 MB 빌드, 스모크 테스트 통과 |
| 2026-12-17 | Linux, Python 3.13 | 38개 중 37개 통과, 1개 건너뜀(Chrome 필요). Linux 단일 실행 파일 스모크 테스트와 브라우저 합성 시연 시나리오 확인 |
| 2026-12-15 | Linux, Python 3.13 | 26개 중 25개 통과, 1개 건너뜀(`test_native_download_and_external_client_picker`: Chrome과 `[browser]` 의존성 필요) |
| 2026-12-15 | 실제 AI Hub 공개 API·페이지 | 목록 865개 동기화, 593번 파일 4개와 부속 자료 7개(영상 1, 첨부 6) 판독, 웹·CLI 미리보기 값 일치 |
| 2026-12-03 | 개발 시점 기록([개발 계획](docs/DEVELOPMENT_PLAN.md)) | 자동 테스트 24개 통과, 실제 Chrome에서 선택·미리보기와 모바일 레이아웃 점검 |

## 8. 개발 과정: LLM 활용과 핵심 프롬프트

LLM 코딩 에이전트에게 곧바로 코드를 요청하지 않고, 문서로 맥락과 기준을 먼저 고정한 뒤 단계별로 구현·검증했다.

| 단계 | 산출물 | LLM에 고정한 맥락 |
|---|---|---|
| 1. 하네스 설정 | [`AGENTS.md`](AGENTS.md) | 역할(CTO·아키텍트·QA), 품질 기준, 보안 원칙, 테스트·완료 기준, 미검증 사항을 완료로 보고하지 않는 규칙 |
| 2. 요구사항 정의 | [`docs/PRD.md`](docs/PRD.md) | 사용자 시나리오, R1~R8과 측정 가능한 인수 기준(예: 593번 `51937` 선택 결과의 웹·CLI 일치) |
| 3. 구조 설계 | [`docs/SCAFFOLD.md`](docs/SCAFFOLD.md) | 모듈 경계, SQLite 레코드, 크기 판정 규칙, 인증·비밀정보 처리 |
| 4. 계획과 참고 구현 리뷰 | [`docs/DEVELOPMENT_PLAN.md`](docs/DEVELOPMENT_PLAN.md) | 4단계 구현 순서와 검증 입력, 참고 저장소의 결함과 채택 결정 |
| 5. 구현과 검증 | `src/`, `tests/` | 단계별 구현 → 고정 응답 기반 테스트 → 실사이트·실브라우저 점검 |

### 핵심 프롬프트 (요지)

> 프롬프트 원문 대화 기록은 저장소에 보관되어 있지 않다. 아래는 커밋된 `AGENTS.md`와 `docs/` 산출물을 근거로 각 단계의 지시 요지를 재구성한 것이다.

1. **기획·설계**
   > AI Hub 데이터셋을 웹과 CLI에서 검색하고, 학습 파일과 부속 자료(저작도구·모델·설명서·교육 영상)의 용량을 확인한 뒤 선택해서 받는 도구를 만든다. 운영 환경은 개인 Linux PC 또는 연구 서버 한 대다. 구현 전에 PRD, 프로젝트 스캐폴드, 개발 계획을 작성하고 각 요구사항에 측정 가능한 인수 기준을 붙여라.
2. **참고 구현 검토**
   > 참고 구현(`jungin500/aihubkr-dl`)을 특정 커밋 기준으로 코드와 실제 호출로 검토하라. 채택할 기능, 재현한 결함, 라이선스 표기 문제를 근거 링크와 함께 개발 계획에 기록하고, 의존성으로 추가하지 마라.
3. **단계별 구현**
   > 개발 계획의 1단계(오프라인 검색·파일 트리)부터 구현하라. 기존 `aihub-download.sh`의 저장 경로, 키 관리, `flock` 잠금과 호환되어야 한다. API 키와 쿠키는 로그·이력·DB에 남기지 마라.
4. **검증**
   > 593번 가리비 데이터로 웹에서 라벨 파일을 선택한 결과와 CLI `--files 51937`의 결과가 같은지 확인하라. 상한 초과, 중단 후 재시도, 기존 파일 충돌, 같은 데이터셋 동시 요청을 고정 응답 테스트로 재현하고, 실계정이 필요한 항목은 미검증으로 분리해 보고하라.
5. **문서화**
   > 실행 환경, 구동 명령어, 실제 실행 결과 화면, 테스트 결과, 남은 리스크를 README와 발표 자료에 정리하라. 추정치와 실측치를 구분하라.

## 9. 문제 해결 과정

실제 응답에서 찾은 문제는 원인을 확인한 뒤 회귀 테스트로 고정했다.

| 증상 | 원인 | 조치 | 회귀 테스트 |
|---|---|---|---|
| 파일 키 `51937`의 경로가 `01.데이터/TL1.zip`으로 축약됨 | 참고 구현의 트리 파서가 세로선(`│`)과 들여쓰기 깊이를 무시 | 들여쓰기·세로선 기반 경로 스택으로 전체 상대경로 보존 | `test_actual_tree_preserves_all_paths` |
| 다운로드 명령이 대상 없이 종료 | 참고 CLI가 `(본문, 오류)` 튜플을 그대로 문자열 파서에 전달 | 조회·미리보기·전송이 같은 파싱 결과와 같은 미리보기 함수를 사용 | `test_web_and_cli_read_the_same_preview_and_create_no_job` |
| HTTP 502인데 본문은 정상 파일 목록 | AI Hub API가 502 상태로 유효한 트리를 반환하는 경우가 있음 | 상태 코드가 아닌 본문 형식으로 판정하고, 잘못된 응답이면 마지막 정상 캐시 유지 | `test_502_must_contain_valid_metadata`, `test_stale_cache_and_failed_empty_refresh` |
| 첨부 크기를 잘못 확정할 위험 | 로그인 안내 HTML, `Range`를 무시한 전체 응답, 부분 길이 1을 파일 크기로 읽을 수 있음 | 파일 응답의 `Content-Length`와 206 `Content-Range` 총길이만 인정, 범위 무시 시 헤더에서 연결 종료 | `test_range_length_is_total_and_ignored_range_closes_stream`, `test_html_file_and_partial_response_not_saved` |
| 상한 초과·중단 시 불완전한 파일이 결과로 남을 위험 | 서버가 알린 크기와 실제 수신량이 다를 수 있음 | 청크마다 누적 바이트 검사, 작업별 임시 폴더에서 검증 후 게시, 기존 파일 보존 | `test_size_limit_and_actual_stream_growth`, `test_interrupted_publication_preserves_existing_files` |
| 서명·세션 URL이 이력에 남을 위험 | 첨부 링크에 만료 토큰(`x-amz-*`, `jsessionid` 등)이 포함될 수 있음 | 만료성 URL은 저장하지 않고, 리다이렉트마다 `aihub.or.kr` HTTPS 여부 검증 | `test_expiring_urls_not_returned`, `test_redirect_is_checked_before_reuse_of_session` |
| 웹 API를 다른 사이트에서 호출할 위험 | 로컬 서버도 브라우저의 교차 출처 요청 대상이 될 수 있음 | 허용 호스트, POST의 `X-Requested-With`·`Origin` 검사, CSP·프레임 차단 | `test_missing_target_and_cross_origin_requests` |
| SSH 서버에서 로그인 창이 열리지 않음 | `DISPLAY`가 없는 원격 세션 | 원인별 안내와 X11 전달 절차 출력 | `test_ssh_without_display_gets_forwarding_instructions` |
| 합성 ZIP이 표시 크기보다 20~46% 큼 | 작은 라벨 항목이 많아 닫을 때 쓰는 ZIP 중앙 디렉터리 크기를 계산에서 빠뜨림 | 항목마다 중앙 디렉터리 크기(46 B + 이름)를 더해 목표의 97~101%로 맞춤 | `test_generated_files_are_deterministic_and_close_to_listed_size` |
| 같은 합성 파일의 바이트가 실행 시각마다 다름 | ZIP 항목에 현재 시각이 기록됨 | 항목 시각을 고정값으로 기록 | 같은 테스트 |
| Windows에서 `fcntl`·`/proc` 사용 불가 | Linux 전용 잠금과 프로세스 식별 | `osutil`로 분리: `msvcrt` 잠금, `GetProcessTimes` 기반 프로세스 식별, `%LOCALAPPDATA%` 상태 폴더 | `test_file_lock_is_exclusive`, `test_process_token_identifies_live_process`, Windows CI |
| 단일 실행 파일에서 백그라운드 작업 실행 불가 | `python -m aihubeasytool.worker`는 실행 파일에 Python이 없어 동작하지 않음 | 실행 파일 자신을 `--worker`로 분리 실행하고 `PYINSTALLER_RESET_ENVIRONMENT=1`로 부모 종료와 무관하게 동작 | `packaging/smoke_test.py` [4] |

## 10. 한계와 후속 과제

| 구분 | 내용 |
|---|---|
| 미검증 | 실계정으로 로그인한 뒤 첨부 크기를 미리 받을 수 있는지, 승인 데이터셋의 `aihubshell` 실전송과 병합 결과는 계정이 있는 환경에서 확인해야 한다. 로그인 뒤에도 크기를 제공하지 않으면 ‘미확인’을 올바른 결과로 본다. |
| 환경 의존 | 브라우저 첨부 테스트는 Chrome과 `[browser]` 의존성이 있을 때만 실행된다. 브라우저 조작이 필요한 작업은 해당 장비에 그래픽 세션이 있어야 한다. |
| 데이터 변동 | 기본 목록은 867개이고 2026-12-15 온라인 동기화 결과는 865개였다. 화면은 동기화 시점의 실제 건수를 표시한다. |
| Windows 범위 | 실행 파일은 코드 서명이 없어 SmartScreen 경고가 뜰 수 있다. 실제 모드의 학습 데이터 전송(`aihubshell`)과 로그인 필요 첨부(Playwright)는 실행 파일에서 지원하지 않는다. 실제 Windows PC에서 더블클릭·브라우저 자동 열기·SmartScreen 동작은 CI(헤드리스 러너)로 확인할 수 없어 사용자 PC에서 확인이 필요하다. |
| 후속 과제 | 코드 서명과 GitHub Release 배포, 승인된 소용량 데이터셋으로 실환경 인수 테스트, 공식 AI Hub MCP 메타데이터 연계, 데이터패키지 조회·다운로드 지원 |
