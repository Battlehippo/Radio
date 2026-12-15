"""THIRD-PARTY-NOTICES.txt for the packaged app: the license of everything PyInstaller bundled.

matchet.spec calls write() after its Analysis, so the file follows what was really collected on the
OS being built (pythonnet only on Windows, the GTK libraries only on Linux). Each bundled file is
traced to where it came from: a Python package (its license file, or a checked-in copy in licenses/
for the few that ship none), Python itself, or on Linux a Debian package (its copyright file).
A file nothing covers stops the build: a release must not ship without its notices.
"""
import importlib.metadata as md
import os
import re
import subprocess
import sys
from pathlib import Path

FALLBACKS = Path(__file__).parent / "licenses"
LICENSE_FILE = re.compile(r"LICEN[CS]E|COPYING|NOTICE", re.I)
LIBUSB_FILE = re.compile(r"^(lib)?usb-1\.0")
LIBUSB = "libusb (GNU LGPL 2.1)"
# Indexes the system builds from what's installed (GTK's icon and MIME lookups): data, not anyone's software.
GENERATED = {"icon-theme.cache", "mime.cache", "giomodule.cache"}
HEADER = """\
Matchet is under the MIT License. The packaged app also contains the software below, each under its
own license; the full texts follow.

libusb, used by the Firmware tab, is under the GNU Lesser General Public License 2.1. Its source is at
https://github.com/libusb/libusb. It is a separate file in the app's folder (libusb-1.0.dylib, .dll or
.so), which you may replace with your own build of it.
"""


def _key(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def _owners():
    """Every installed package's files, by real path, so a bundled file can be traced to its package."""
    owners = {}
    for dist in md.distributions():
        for file in dist.files or []:
            owners[os.path.realpath(dist.locate_file(file))] = dist
    return owners


def _package_license(dist, fallbacks):
    name, version = dist.metadata["Name"], dist.version
    texts = [f.read_text(encoding="utf-8") for f in dist.files or []
             if f.parts[0].endswith(".dist-info") and LICENSE_FILE.search(f.name)]
    if texts:
        return "\n\n".join(texts)
    copy = Path(fallbacks) / f"{_key(name)}-{version}.txt"
    if copy.is_file():
        return copy.read_text(encoding="utf-8")
    raise LookupError(f"{name} {version} ships no license file: copy it from its source into "
                      f"packaging/licenses/{copy.name}")


def _dpkg_copyright(path):
    """(package, copyright text) of the Debian package that installed path, or None."""
    real = os.path.realpath(path)
    # Ubuntu 24.04 merged /lib into /usr/lib, and dpkg may know a file by either path.
    merged = real.removeprefix("/usr") if real.startswith("/usr/lib/") else real
    for candidate in dict.fromkeys([path, real, merged]):
        try:
            found = subprocess.run(["dpkg", "-S", candidate], capture_output=True, text=True, check=False)
        except FileNotFoundError:  # not Debian or Ubuntu
            return None
        if found.returncode == 0:
            package = found.stdout.split(":", 1)[0].strip()
            copyright = Path("/usr/share/doc") / package / "copyright"
            return (package, copyright.read_text(encoding="utf-8")) if copyright.is_file() else None
    return None


def collect(entries, ours, fallbacks=FALLBACKS, dpkg_copyright=_dpkg_copyright):
    """{title: license text} for (bundled name, source path) pairs. LookupError names every file
    nothing covers. Files under the ours folders are Matchet's own and need no notice."""
    owners, found, missing = _owners(), {}, []
    ours = [os.path.realpath(folder) + os.sep for folder in ours]
    python = os.path.realpath(sys.base_prefix) + os.sep
    for _name, src in entries:
        if not src or src == "-" or not os.path.exists(src):  # made by PyInstaller, not copied
            continue
        real = os.path.realpath(src)
        if any(real.startswith(folder) for folder in ours) or os.path.basename(real) in GENERATED:
            continue
        if LIBUSB_FILE.match(os.path.basename(real)):
            found[LIBUSB] = ("Source: https://github.com/libusb/libusb\n\n"
                             + (Path(fallbacks) / "libusb-LGPL-2.1.txt").read_text(encoding="utf-8"))
        if real in owners:
            dist = owners[real]
            title = f"{dist.metadata['Name']} {dist.version}"
            if title not in found:
                try:
                    found[title] = _package_license(dist, fallbacks)
                except LookupError as error:
                    missing.append(str(error))
        elif real.startswith(python):
            version = f"{sys.version_info.major}.{sys.version_info.minor}"
            copy = Path(fallbacks) / f"python-{version}.txt"
            if not copy.is_file():
                raise LookupError(f"no notice for Python {version}: add its Doc/license.rst as "
                                  f"packaging/licenses/{copy.name}")
            found[f"Python {version}"] = copy.read_text(encoding="utf-8")
        elif debian := dpkg_copyright(src):
            found[f"{debian[0]} (Debian package)"] = debian[1]
        else:
            missing.append(f"{src}: not from a Python package, Python or a Debian package")
    if missing:
        raise LookupError("No license notice for:\n  " + "\n  ".join(dict.fromkeys(missing)))
    return found


def write(entries, ours, out, **kwargs):
    """Write THIRD-PARTY-NOTICES.txt to out, sorted by title, and return its path."""
    found = collect(entries, ours, **kwargs)
    sections = [f"{'=' * 72}\n{title}\n{'=' * 72}\n\n{found[title].strip()}\n"
                for title in sorted(found, key=str.lower)]
    out = Path(out)
    out.write_text(HEADER + "\n" + "\n".join(sections), encoding="utf-8")
    return out
