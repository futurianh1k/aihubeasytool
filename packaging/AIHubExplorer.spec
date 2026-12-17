# PyInstaller 단일 실행 파일 명세. 저장소 루트에서 실행한다.
#   pyinstaller --noconfirm --clean packaging/AIHubExplorer.spec
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

root = Path(SPECPATH).parent
package = root / "src" / "aihubeasytool"

a = Analysis(
    [str(root / "packaging" / "aihub_desktop.py")],
    pathex=[str(root / "src")],
    datas=[
        (str(package / "web" / "static"), "aihubeasytool/web/static"),
        (str(root / "aihubdatasets.list"), "."),
    ],
    hiddenimports=[
        *collect_submodules("uvicorn"),
        *collect_submodules("aihubeasytool"),
    ],
    # 브라우저 로그인(Playwright)은 실행 파일에 포함하지 않는다. 필요하면 Python 설치판을 사용한다.
    excludes=["playwright", "tkinter", "pytest", "IPython", "numpy", "pandas", "matplotlib"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="AIHubExplorer",
    console=True,
    upx=False,
    runtime_tmpdir=None,
)
