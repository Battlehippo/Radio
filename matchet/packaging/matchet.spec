# PyInstaller build. Run from this folder's parent: pyinstaller --noconfirm packaging/matchet.spec
# A folder, not one file: it starts faster, and one-file builds trip more antivirus tools.
import os
import sys

# SPECPATH (this folder), so it works from any folder and without matchet installed, as in CI.
src = os.path.join(SPECPATH, "..", "src")
ui = os.path.join(src, "matchet", "ui")
analysis = Analysis(
    ["app_entry.py"],
    pathex=[src],
    # Named one by one, so nothing else in the project (output/ with your sweeps) can come along.
    datas=[(f"{ui}/index.html", "matchet/ui"), (f"{ui}/app.css", "matchet/ui"), (f"{ui}/app.js", "matchet/ui")],
    excludes=["pytest", "playwright", "pip_audit", "PyInstaller"],
)
# Every bundled library's license, from what this OS's build collected (packaging/notices.py). A file
# with no notice stops the build here. Files from src (ours) and workpath (PyInstaller's own, such as
# base_library.zip, made from Python's standard library) need none.
sys.path.insert(0, SPECPATH)
import notices
third_party = notices.write([(name, path) for name, path, _ in analysis.pure + analysis.binaries + analysis.datas],
                            [src, SPECPATH, workpath], os.path.join(workpath, "THIRD-PARTY-NOTICES.txt"))
analysis.datas += [("THIRD-PARTY-NOTICES.txt", str(third_party), "DATA")]
archive = PYZ(analysis.pure)
# The icon (packaging/icon.svg, drawn into these by make_icons.py). Linux apps take theirs from the desktop.
icon = os.path.join(SPECPATH, "Matchet.icns" if sys.platform == "darwin" else "Matchet.ico")
executable = EXE(archive, analysis.scripts, [], exclude_binaries=True, name="Matchet", console=False, icon=icon)
collected = COLLECT(executable, analysis.binaries, analysis.datas, name="Matchet")
if sys.platform == "darwin":
    app = BUNDLE(collected, name="Matchet.app", bundle_identifier="io.github.Battlehippo.dipstick", icon=icon,
                 info_plist={"CFBundleShortVersionString": "0.1.0", "NSHighResolutionCapable": True})
