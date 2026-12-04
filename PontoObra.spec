# -*- mode: python ; coding: utf-8 -*-
# Receita do PyInstaller: gera a pasta dist/PontoObra com o PontoObra.exe e tudo o que ele precisa.
from PyInstaller.utils.hooks import collect_submodules

ocultos = collect_submodules("reportlab.pdfbase") + collect_submodules("reportlab.graphics.barcode")

a = Analysis(
    ["app.py"],
    pathex=[],
    datas=[("icone.ico", ".")],
    hiddenimports=ocultos + ["autoteste"],
    excludes=["tkinter", "unittest", "pydoc_data", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
              "PySide6.Qt3DCore", "PySide6.QtMultimedia", "PySide6.QtQuick", "PySide6.QtQml"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PontoObra",
    icon="icone.ico",
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="PontoObra")
