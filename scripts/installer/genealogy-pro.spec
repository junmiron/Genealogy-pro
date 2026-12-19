# PyInstaller onedir bundle for the Windows desktop release (D1).
# Produces one folder with both entry points: gpro.exe (console CLI) and GenealogyPro.exe
# (windowed desktop shell), plus the built React SPA under web/dist.

from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parents[1]
WEB_DIST = ROOT / "web" / "dist"
if not WEB_DIST.is_dir():
    raise SystemExit(f"build the SPA first: {WEB_DIST} is missing")

datas = [
    (str(WEB_DIST), "web/dist"),
    (
        str(ROOT / "src" / "genealogy_pro" / "storage" / "migrations"),
        "genealogy_pro/storage/migrations",
    ),
]
hiddenimports = [
    "genealogy_pro.app.cli",
    "genealogy_pro.app.desktop",
    "genealogy_pro.app.routes.setup",
    "genealogy_pro.ai.local_runtime.supervisor",
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
    *collect_submodules("webview"),
]

a = Analysis(
    [str(ROOT / "scripts" / "installer" / "entry.py")],
    pathex=[str(ROOT / "src")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # Optional retrieval/ML packages are imported lazily by the app; never ship them.
    excludes=[
        "pytest",
        "playwright",
        "hypothesis",
        "sentence_transformers",
        "torch",
        "transformers",
        "scipy",
        "sklearn",
        "tokenizers",
        "huggingface_hub",
        "safetensors",
        "onnxruntime",
        "pandas",
        "matplotlib",
        "tensorflow",
    ],
    noarchive=False,
    optimize=1,
)
pyz = PYZ(a.pure)

exe_cli = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="gpro",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
)
exe_window = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="GenealogyPro",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)
coll = COLLECT(
    exe_cli,
    exe_window,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="GenealogyPro",
)
