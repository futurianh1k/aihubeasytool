Windows PC에서 설치 없이 실행하는 단일 실행 파일과, AI Hub 계정·API 키 없이 전체 흐름을 시연하는 합성 데이터 모드를 처음 배포한다.

## 받기와 실행

1. 아래 Assets에서 `AIHubExplorer.exe`를 받는다 (Windows 10/11 x64).
2. 같은 위치의 `AIHubExplorer.exe.sha256.txt` 값과 PowerShell `Get-FileHash .\AIHubExplorer.exe -Algorithm SHA256` 결과가 같은지 확인한다.
3. 더블클릭하면 합성 데이터 모드 웹 탐색기가 열린다. 결과 파일은 `%USERPROFILE%\AIHub-Downloads`에 저장된다.

코드 서명이 없으므로 SmartScreen 경고가 뜨면 출처와 SHA-256을 확인한 뒤 **추가 정보 → 실행**을 누른다.

## 포함 기능

- 합성 데이터셋 6종(이미지·시계열·텍스트·음성): 검색, 파일 트리, 부속 자료, 용량 근거, 파일당 상한 보류, 로그인 필요 첨부의 실패·재시도 재현
- 웹 탐색기 자동 실행과 브라우저 열기, 포트 충돌 시 다음 포트 사용
- CLI 명령 위임: `AIHubExplorer.exe search 합성`, `AIHubExplorer.exe download 900002 --files 920003`
- `--real`: 실제 AI Hub 모드(검색·목록 갱신·파일 트리·부속 자료·공개 첨부)

## 제한

- Windows 실제 모드의 학습 데이터 전송(bash용 `aihubshell`)과 로그인 필요 첨부(Playwright)는 실행 파일에서 지원하지 않는다. WSL 또는 Linux에서 Python 설치판을 사용한다.
- 자세한 내용: [Windows 실행 파일과 합성 데이터 안내](https://github.com/futurianh1k/aihubeasytool/blob/main/docs/WINDOWS_SYNTHETIC.md)

## 검증

이 Release의 exe는 GitHub Actions `windows-latest`에서 단위·E2E 테스트와 실행 파일 스모크 테스트(CLI 검색·다운로드, 웹 기동, 백그라운드 작업, 첨부)를 통과한 빌드 결과다.
