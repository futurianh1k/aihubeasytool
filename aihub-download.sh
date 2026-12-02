#!/usr/bin/env bash
set +x
set -euo pipefail
umask 077

usage() {
    cat <<'HELP'
사용법
  ./aihub-download.sh --save-key     API 키를 처음 저장하거나 교체
  ./aihub-download.sh 593            지정한 데이터셋 전체 다운로드
  DATASETKEY=593 ./aihub-download.sh

키는 AIHUBAPIKEY 환경변수, GPG 암호화 파일, 터미널 입력 순서로 읽습니다.
다운로드 위치는 실행한 디렉터리 아래의 aihub-downloads/<데이터셋 번호>/입니다.
HELP
}

fail() {
    printf '%s\n' "$1" >&2
    exit 1
}

read_key() {
    [[ -t 0 ]] || fail '터미널에서 키를 입력하거나 AIHUBAPIKEY 환경변수로 전달하세요.'
    IFS= read -r -s -p 'AI Hub API 키를 입력하세요 (입력 숨김)> ' api_key
    printf '\n' >&2
    [[ -n $api_key ]] || fail 'API 키가 비어 있습니다.'
}

(( $# <= 1 )) || { usage >&2; exit 2; }
case ${1-} in
    -h|--help) usage; exit 0 ;;
esac

key_dir="${XDG_CONFIG_HOME:-$HOME/.config}/aihub"
key_file="$key_dir/api-key.gpg"
if [[ -t 0 ]]; then
    GPG_TTY=$(tty)
    export GPG_TTY
fi

if [[ ${1-} == --save-key ]]; then
    command -v gpg >/dev/null || fail '키를 암호화하려면 GnuPG(gpg)가 필요합니다.'
    read_key
    mkdir -p -- "$key_dir"
    encrypted_tmp=$(mktemp -- "$key_dir/.api-key.XXXXXXXX")
    trap 'rm -f -- "$encrypted_tmp"' EXIT
    printf '%s' "$api_key" | gpg --symmetric --cipher-algo AES256 > "$encrypted_tmp"
    mv -fT -- "$encrypted_tmp" "$key_file"
    printf '암호화된 키를 저장했습니다. %s\n' "$key_file"
    exit 0
fi

dataset_key=${1-${DATASETKEY:-}}
[[ $dataset_key =~ ^[0-9]+$ ]] || fail '숫자 데이터셋 번호를 지정하세요. 예) ./aihub-download.sh 593'
command -v aihubshell >/dev/null || fail 'aihubshell을 설치하고 PATH에 추가하세요.'

api_key=${AIHUBAPIKEY:-}
unset AIHUBAPIKEY
if [[ -z $api_key ]]; then
    if [[ -f $key_file ]]; then
        command -v gpg >/dev/null || fail '저장된 키를 읽으려면 GnuPG(gpg)가 필요합니다.'
        api_key=$(gpg --quiet --decrypt -- "$key_file") || fail '저장된 키를 복호화할 수 없습니다.'
        [[ -n $api_key ]] || fail '저장된 키가 비어 있습니다. --save-key로 다시 저장하세요.'
    else
        read_key
    fi
fi

# aihubshell은 현재 디렉터리 아래의 분할 파일을 찾아 병합한다.
download_dir="$PWD/aihub-downloads/$dataset_key"
mkdir -p -- "$download_dir"
cd -- "$download_dir"
exec 9<.
flock -n 9 || fail '이 데이터셋의 다운로드 폴더를 잠글 수 없습니다. 다른 다운로드가 실행 중인지 확인하세요.'
printf '다운로드 위치  %s\n' "$PWD"
exec aihubshell -mode d -datasetkey "$dataset_key" -aihubapikey "$api_key"
