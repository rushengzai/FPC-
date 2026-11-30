# -*- mode: python ; coding: utf-8 -*-

from PyInstaller.building.datastruct import Tree

qml_datas = Tree('ui/qml', prefix='ui/qml')


a = Analysis(
    ['app_qml.py'],
    pathex=['.'],
    binaries=[],
    datas=[('assets', 'assets'), *qml_datas],
    hiddenimports=['PySide2.QtQml', 'PySide2.QtQuick', 'PySide2.QtQuickControls2'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='FPCDebug',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='FPCDebug',
)
