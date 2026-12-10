# Especificación de PyInstaller para generar PlanillasMovilidad.exe
#   pip install -r requirements-exe.txt
#   pyinstaller PlanillasMovilidad.spec
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

datas = [("planilla/static", "planilla/static")] + collect_data_files("reportlab")
hidden = (collect_submodules("uvicorn") + collect_submodules("planilla")
          + ["sqlalchemy.dialects.sqlite", "multipart", "python_multipart"])

a = Analysis(
    ["lanzador.py"],
    pathex=["."],
    datas=datas,
    hiddenimports=hidden,
    excludes=["tkinter", "pytest", "IPython", "numpy", "pandas", "matplotlib"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    name="PlanillasMovilidad",
    icon="recursos/icono.ico",
    console=True,
    upx=False,
)
