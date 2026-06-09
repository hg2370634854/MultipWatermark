# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files


block_cipher = None

pyqt6_datas = []
for src, dest in collect_data_files("PyQt6"):
    name = Path(src).name
    if name in {"qt_zh_CN.qm", "qtbase_zh_CN.qm"}:
        pyqt6_datas.append((src, dest))

app_datas = [
    ("assets/logo.png", "assets"),
]


a = Analysis(
    ["app.py"],
    pathex=[],
    binaries=[],
    datas=pyqt6_datas + app_datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="MultiWatermark",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets/logo.ico",
)
