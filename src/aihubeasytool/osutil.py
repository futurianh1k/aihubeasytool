"""운영체제별 차이를 한곳에 모은다.

Linux에서는 기존 스크립트와 같은 `flock`·`/proc` 기반 동작을 유지하고,
Windows에서는 `msvcrt` 파일 잠금과 Win32 프로세스 생성 시각으로 대체한다.
"""

from __future__ import annotations

import os
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

WINDOWS = os.name == "nt"


class LockBusy(RuntimeError):
    """다른 프로세스가 같은 잠금을 쥐고 있다."""


def state_home() -> Path:
    """SQLite·로그인 세션을 둘 사용자별 상태 디렉터리의 상위 경로."""
    if os.environ.get("XDG_STATE_HOME"):
        return Path(os.environ["XDG_STATE_HOME"])
    if WINDOWS:
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    return Path.home() / ".local" / "state"


def frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def bundle_dir() -> Path | None:
    """PyInstaller 실행 파일이 압축을 푼 자원 경로."""
    base = getattr(sys, "_MEIPASS", None)
    return Path(base) if base else None


# ---------------------------------------------------------------- 프로세스 식별
def process_token(pid: int) -> str | None:
    """PID 재사용과 이전 부팅 기록을 구별하는 프로세스 식별자. 종료된 프로세스는 None."""
    if WINDOWS:
        return _windows_token(pid)
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        if fields[0] == "Z":
            return None
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        return f"{pid}:{fields[19]}:{boot}"
    except (OSError, IndexError):
        if Path("/proc/self/stat").exists():
            return None
    # /proc이 없는 POSIX(macOS 등)는 생존 여부만 확인한다.
    try:
        os.kill(pid, 0)
    except PermissionError:
        return f"{pid}:posix"
    except OSError:
        return None
    return f"{pid}:posix"


def _windows_token(pid: int) -> str | None:
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    kernel32.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    try:
        code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)) or code.value != 259:
            return None  # 259 = STILL_ACTIVE
        times = [wintypes.FILETIME() for _ in range(4)]
        if not kernel32.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)):
            return None
        created = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
        return f"{pid}:{created}:win"
    finally:
        kernel32.CloseHandle(handle)


# ---------------------------------------------------------------- 파일 잠금
class FileLock:
    """비차단 배타 잠금. 다른 프로세스가 쥐고 있으면 LockBusy."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.handle = None

    def acquire(self) -> FileLock:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = self.path.open("a+b")
        try:
            if WINDOWS:
                import msvcrt

                handle.seek(0)
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError:
                    raise LockBusy(str(self.path)) from None
            else:
                import fcntl

                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise LockBusy(str(self.path)) from None
        except BaseException:
            handle.close()
            raise
        self.handle = handle
        return self

    def release(self) -> None:
        handle, self.handle = self.handle, None
        if handle is None:
            return
        try:
            if WINDOWS:
                import msvcrt

                handle.seek(0)
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                except OSError:
                    pass
        finally:
            handle.close()

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *exc):
        self.release()


@contextmanager
def directory_lock(target: Path):
    """결과 디렉터리 잠금.

    Linux는 기존 `aihub-download.sh`와 같은 디렉터리 `flock`을 사용해 두 도구가
    같은 폴더를 동시에 쓰지 않게 한다. Windows는 디렉터리를 열 수 없으므로
    결과 루트의 `.aihub-work/<폴더명>.lock` 파일을 잠근다.
    """
    if target.is_symlink():
        raise ValueError("결과 경로에는 심볼릭 링크를 사용할 수 없습니다.")
    target.mkdir(mode=0o700, parents=True, exist_ok=True)
    if WINDOWS:
        lock = FileLock(target.parent / ".aihub-work" / f"{target.name}.lock")
        try:
            lock.acquire()
        except LockBusy:
            raise RuntimeError("같은 데이터셋 폴더에서 다른 다운로드가 실행 중입니다.") from None
        try:
            yield
        finally:
            lock.release()
        return
    import fcntl

    fd = os.open(target, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("같은 데이터셋 폴더에서 다른 다운로드가 실행 중입니다.") from None
        yield
    finally:
        os.close(fd)


# ---------------------------------------------------------------- 백그라운드 실행기
def worker_command(directory: Path, job_id: str) -> list[str]:
    if frozen():
        return [sys.executable, "--worker", str(directory), job_id]
    return [sys.executable, "-m", "aihubeasytool.worker", str(directory), job_id]


def detached_options() -> dict:
    """웹 서버나 콘솔 창이 닫혀도 작업 실행기가 계속 동작하도록 분리한다."""
    env = None
    if frozen():
        # PyInstaller 단일 파일: 자식이 부모의 임시 압축 해제 폴더에 의존하지 않게 한다.
        env = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}
    if WINDOWS:
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
        return {"creationflags": flags, "env": env}
    return {"start_new_session": True, "env": env}
