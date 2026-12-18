#!/usr/bin/env python3
"""Baut die Live-Demo (statische Seite für GitHub Pages).

    python demo/build.py --pyodide PFAD/zum/pyodide-npm-paket --out _site

PFAD ist der entpackte Ordner des npm-Pakets "pyodide" (enthält pyodide.mjs, pyodide.asm.wasm, …).
Die Seite lädt nichts von fremden Servern: Pyodide, Python-Pakete und App liegen alle in _site.
"""
import argparse
import glob
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
DEMO = os.path.join(ROOT, "demo")
PYODIDE_FILES = ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]
# Reine Python-Pakete, die Flask braucht. MarkupSafe kommt ohne C-Erweiterung aus dem Quellpaket.
WHEELS = ["flask", "werkzeug", "jinja2", "itsdangerous", "click", "blinker"]


def run(*cmd):
    print("+", " ".join(cmd))
    subprocess.run(cmd, check=True)


def version():
    sys.path.insert(0, SRC)
    from version import __version__
    return __version__


def build_bundle(target_zip):
    """ZIP mit site-packages/ (Flask & Co.) und app/ (Quellcode + Demo-Start)."""
    with tempfile.TemporaryDirectory() as tmp:
        wheels = os.path.join(tmp, "wheels")
        run(sys.executable, "-m", "pip", "download", *WHEELS, "--only-binary=:all:", "--no-deps",
            "--disable-pip-version-check", "-q", "-d", wheels)
        run(sys.executable, "-m", "pip", "download", "markupsafe", "--no-binary=:all:", "--no-deps",
            "--disable-pip-version-check", "-q", "-d", wheels)

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as out:
            for whl in sorted(glob.glob(os.path.join(wheels, "*.whl"))):
                with zipfile.ZipFile(whl) as w:
                    for name in w.namelist():
                        if name.endswith((".pyc", ".so", ".pyd")):
                            continue
                        out.writestr("site-packages/" + name, w.read(name))
            sdist = glob.glob(os.path.join(wheels, "markupsafe-*.tar.gz"))[0]
            with tarfile.open(sdist) as tar:
                for member in tar.getmembers():
                    parts = member.name.split("/")
                    if len(parts) == 4 and parts[1:3] == ["src", "markupsafe"] and parts[3].endswith((".py", ".typed")):
                        out.writestr("site-packages/markupsafe/" + parts[3], tar.extractfile(member).read())
            for path in glob.glob(os.path.join(SRC, "*.py")):
                out.write(path, "app/" + os.path.basename(path))
            for path in glob.glob(os.path.join(SRC, "templates", "*.html")):
                out.write(path, "app/templates/" + os.path.basename(path))
            out.write(os.path.join(DEMO, "demo_boot.py"), "app/demo_boot.py")
        with open(target_zip, "wb") as fh:
            fh.write(buf.getvalue())


def render_index(target):
    """Die echte index.html der App, mit relativen Pfaden und den Demo-Skripten."""
    with open(os.path.join(SRC, "templates", "index.html"), encoding="utf-8") as fh:
        html = fh.read()
    html = html.replace("{{ title }}", "Urlaubsplanung – Demo")
    html = html.replace("{{ url_for('static', filename='style.css') }}", "static/style.css")
    html = html.replace("{{ url_for('static', filename='app.js') }}", "static/app.js")
    html = html.replace('<link rel="stylesheet" href="static/style.css">',
                        '<link rel="stylesheet" href="static/style.css">\n<link rel="stylesheet" href="demo/demo.css">\n'
                        '<meta name="description" content="Live-Demo der Urlaubsplanung – läuft vollständig im Browser.">')
    html = html.replace('<script src="static/app.js"></script>',
                        '<script src="demo/demo.js"></script>\n  <script src="static/app.js"></script>')
    assert "{{" not in html and "demo/demo.js" in html, "index.html konnte nicht umgesetzt werden"
    html = html.replace("<body>", f'<body data-version="{version()}">', 1)
    with open(target, "w", encoding="utf-8") as fh:
        fh.write(html)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pyodide", required=True, help="entpacktes npm-Paket pyodide (Ordner 'package')")
    parser.add_argument("--out", default=os.path.join(ROOT, "_site"))
    args = parser.parse_args()

    out = os.path.abspath(args.out)
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(os.path.join(out, "demo"))
    os.makedirs(os.path.join(out, "pyodide"))

    shutil.copytree(os.path.join(SRC, "static"), os.path.join(out, "static"))
    for name in ("demo.js", "demo.css"):
        shutil.copy(os.path.join(DEMO, name), os.path.join(out, "demo", name))
    for name in PYODIDE_FILES:
        shutil.copy(os.path.join(args.pyodide, name), os.path.join(out, "pyodide", name))
    build_bundle(os.path.join(out, "demo", "bundle.zip"))
    render_index(os.path.join(out, "index.html"))
    open(os.path.join(out, ".nojekyll"), "w").close()

    total = sum(os.path.getsize(p) for p in glob.glob(os.path.join(out, "**"), recursive=True) if os.path.isfile(p))
    print(f"Demo gebaut: {out} ({total / 1048576:.1f} MB)")


if __name__ == "__main__":
    main()
