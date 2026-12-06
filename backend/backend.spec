# PyInstaller spec: builds dist/backend/backend(.exe) (onedir = fast startup).
# Build: .venv/Scripts/pyinstaller backend.spec --noconfirm
from PyInstaller.utils.hooks import collect_submodules

hiddenimports = collect_submodules("uvicorn") + [
    "ebooklib.epub",
    "lxml.etree",
    "pymupdf",
    "docx",
    "striprtf.striprtf",
] + collect_submodules("app.parsers")

a = Analysis(
    ["run.py"],
    pathex=["."],
    hiddenimports=hiddenimports,
    excludes=["tkinter", "pytest", "pyright"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="backend",
    console=True,  # keeps stdin/stdout valid; Electron spawns it with windowsHide
)
coll = COLLECT(exe, a.binaries, a.datas, name="backend")
