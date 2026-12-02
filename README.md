# AI Hub 탐색기

Linux PC나 연구 서버에서 AI Hub 데이터셋을 검색하고, 학습 파일과 부속 자료의 용량을 확인한 뒤 선택해서 받는 웹·CLI 프로그램이다. 기본 목록 867개는 오프라인에서도 검색할 수 있다.

## 설치와 웹 시작

Python 3.10 이상에서 저장소 루트를 기준으로 실행한다.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[browser]'
.venv/bin/aihub web
```

브라우저에서 [로컬 탐색기](http://127.0.0.1:8765)를 연다. 웹은 루프백에서만 수신한다. 원격 서버는 SSH 포트 포워딩(`ssh -L 8765:127.0.0.1:8765 사용자@서버`)을 사용할 수 있다. `aihub web --output /data/aihub --port 8765`로 서버의 저장 위치와 포트를 지정한다.

Chrome 또는 Chromium이 있으면 로그인 연동에 사용한다. 설치된 브라우저가 없으면 `.venv/bin/playwright install chromium`으로 준비한다. 학습 데이터 **전송**에는 공식 `aihubshell`을 PATH에 설치하고 AI Hub에서 해당 데이터셋의 다운로드 승인을 받아야 한다. [AI Hub 공식 다운로드 안내](https://www.aihub.or.kr/devsport/apishell/list.do)

## CLI로 가리비 라벨 파일 선택

```bash
source .venv/bin/activate
aihub search 가리비
aihub files 593
aihub download 593 --files 51937 --dry-run
aihub download 593 --files 51937 --output /data/aihub
aihub jobs
```

`--files 51937,51939`로 여러 파일을 지정한다. 데이터셋 전체는 `--all`로 선택한다. 기본 저장 위치는 실행 디렉터리의 `aihub-downloads/<데이터셋 번호>/`이다. API 키는 기존 스크립트의 `AIHUBAPIKEY`, GPG 암호화 파일, 대화형 숨김 입력을 지원한다. 웹 작업은 실행 환경의 키나 이미 잠금 해제된 GPG 키를 사용한다. `./aihub-download.sh --save-key`로 키를 저장할 수 있다.

## 첨부자료와 용량

```bash
aihub sync
aihub resources 593 --check-size --json
aihub index --limit 20
aihub search --kind tool_manual
```

`sync`는 데이터셋 명단을 갱신한다. `index`는 공개 상세 페이지를 순차적으로 읽는다. 기본 동작은 아직 색인하지 못한 페이지를 대상으로 하고, `--limit` 없이 실행하면 전체 미색인 목록을 처리한다. 웹에서도 ‘부속 자료 색인’으로 최대 20개씩 읽을 수 있다. 제공 자료별 검색 필터는 색인된 페이지에 적용된다.

부속 자료 목록에는 교육 영상, 저작도구, 모델, 각 설명서가 표시된다. 첨부 옆의 ID로 `aihub download 593 --resource <자료ID> --max-file-size 1GB --dry-run`을 실행한 뒤, 같은 명령에서 `--dry-run`을 빼면 전송한다. 서버가 확인한 용량, 페이지 표시·추정 용량, 미확인 개수를 따로 집계한다. 상한이 있으면 정확한 크기가 확인된 첨부만 전송 대상에 포함한다.

로그인이 필요한 첨부는 그래픽 세션의 터미널에서 `aihub login`을 실행하고 열린 공식 사이트에서 직접 로그인한다. 저장한 세션은 같은 사용자로 실행한 웹·CLI가 공유한다. 클릭형 첨부는 공식 창에서 진행한다. 전용 전송기가 별도 폴더에 저장할 때는 전송이 끝난 파일을 ‘첨부파일 저장’ 창에서 선택하면 작업 폴더로 복사한다. 브라우저 조작이 필요한 작업은 해당 장비에 그래픽 세션이 있어야 한다.

### SSH로 접속한 서버에서 브라우저 로그인

1. **로컬 PC**에서 X 서버를 실행한다. Linux 데스크톱의 X11/XWayland, macOS의 XQuartz, Windows의 MobaXterm 내장 X 서버 등을 사용할 수 있다. 로컬 터미널에서 `ssh -X 사용자@서버`로 새 SSH 연결을 연다.
2. **새로 연결한 서버 터미널**에서 `echo "$DISPLAY"`를 실행한다. `localhost:10.0`처럼 값이 표시되면 프로젝트 폴더에서 `.venv/bin/aihub login`을 실행한다. 값이 비어 있으면 로컬 X 서버 실행 상태와 SSH 서버의 X11 전달 설정을 확인한다. SSH가 화면 주소를 할당한다. [OpenSSH X11 전달 안내](https://man.openbsd.org/ssh.1#X11_FORWARDING)
3. 로컬 PC에 나타난 AI Hub 창에서 로그인하고 서버 터미널로 돌아와 Enter를 누른다. 클릭형 첨부도 브라우저 창이 필요하므로 해당 SSH 연결을 유지하고 그 터미널에서 CLI 또는 웹 서버를 실행한다.

API 키로 승인된 학습 파일을 받는 작업은 일반 SSH 터미널에서 바로 실행할 수 있다.

## 결과와 검증

SQLite와 로그인 상태는 `$XDG_STATE_HOME/aihubeasytool`(기본 `~/.local/state/aihubeasytool`)에 저장한다. 작업 내역에는 완료 파일 경로와 실패 원인이 남는다. `aihub retry <작업ID>`로 실패·중단 작업을 다시 실행한다. 충돌하는 기존 파일은 보존하며, 실패한 시도의 부분 파일은 저장 루트 아래 `.aihub-work/<작업ID>/`에서 확인할 수 있다.

```bash
.venv/bin/python -m pip install -e '.[test]'
.venv/bin/python -m unittest discover -s tests -v
```

[요구사항](docs/PRD.md) · [구현 구조](docs/SCAFFOLD.md) · [개발 단계와 실환경 검증 범위](docs/DEVELOPMENT_PLAN.md)
