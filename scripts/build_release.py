#!/usr/bin/env python3
"""Build and package a native Fianco desktop release on the current OS."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import platform
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile


ROOT = Path(__file__).resolve().parents[1]
DIST_DIR = ROOT / "dist"
RELEASE_DIR = ROOT / "release"
APP_NAME = "Fianco"
APP_ID = "io.github.zrebar.Fianco"
ICON_PNG = ROOT / "assets" / "fianco-icon.png"
ICON_SVG = ROOT / "assets" / "fianco-icon.svg"
DESKTOP_FILE = ROOT / "packaging" / "linux" / f"{APP_ID}.desktop"
METAINFO_FILE = ROOT / "packaging" / "linux" / f"{APP_ID}.metainfo.xml"


def run(*args: str | Path, cwd: Path = ROOT) -> None:
    command = [str(arg) for arg in args]
    print("+", " ".join(command), flush=True)
    subprocess.run(command, cwd=cwd, check=True)


def release_version() -> str:
    """Return a filename- and Debian-safe version string."""
    raw = os.environ.get("FIANCO_VERSION", "0.0.0-dev").strip()
    if raw.startswith("v") and len(raw) > 1 and raw[1].isdigit():
        raw = raw[1:]
    version = re.sub(r"[^A-Za-z0-9.+:~-]", "-", raw)
    if not version or not version[0].isdigit():
        version = f"0.0.0+{version or 'dev'}"
    return version


def architecture() -> str:
    # A 32-bit Python process on 64-bit Windows can still report the host as
    # AMD64, while PyInstaller correctly emits an x86 executable.
    if sys.platform == "win32" and struct.calcsize("P") == 4:
        return "x86"
    machine = platform.machine().lower()
    if machine in {"amd64", "x86_64"}:
        return "x64"
    if machine in {"arm64", "aarch64"}:
        return "arm64"
    if machine in {"x86", "i386", "i686"}:
        return "x86"
    return re.sub(r"[^a-z0-9_-]", "-", machine)


def target_os() -> str:
    if sys.platform == "win32":
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    if sys.platform.startswith("linux"):
        return "linux"
    raise RuntimeError(f"Unsupported release platform: {sys.platform}")


def build_with_pyinstaller() -> None:
    args = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--onedir",
        "--name",
        APP_NAME,
        "--add-data",
        f"{ICON_PNG}{os.pathsep}assets",
    ]
    if sys.platform in {"win32", "darwin"}:
        args.extend(["--icon", ICON_PNG])
    if sys.platform == "darwin":
        args.extend(["--osx-bundle-identifier", "io.github.zrebar.fianco"])
    args.append("main.py")
    run(*args)


def executable_path() -> Path:
    if sys.platform == "darwin":
        return DIST_DIR / f"{APP_NAME}.app" / "Contents" / "MacOS" / APP_NAME
    suffix = ".exe" if sys.platform == "win32" else ""
    return DIST_DIR / APP_NAME / f"{APP_NAME}{suffix}"


def smoke_test() -> None:
    executable = executable_path()
    if not executable.is_file():
        raise FileNotFoundError(f"PyInstaller did not create {executable}")
    run(executable, "--help")


def make_portable_archive(version: str, os_name: str, arch: str) -> Path:
    base = RELEASE_DIR / f"{APP_NAME}-{version}-{os_name}-{arch}"
    if os_name == "macos":
        output = base.with_suffix(".zip")
        run(
            "ditto",
            "-c",
            "-k",
            "--sequesterRsrc",
            "--keepParent",
            DIST_DIR / f"{APP_NAME}.app",
            output,
        )
        return output

    archive_format = "zip" if os_name == "windows" else "gztar"
    archive = shutil.make_archive(
        str(base),
        archive_format,
        root_dir=DIST_DIR,
        base_dir=APP_NAME,
    )
    return Path(archive)


def make_deb(version: str, arch: str) -> Path:
    deb_arch = {"x64": "amd64", "arm64": "arm64", "x86": "i386"}.get(arch, arch)
    output = RELEASE_DIR / f"fianco_{version}_{deb_arch}.deb"

    with tempfile.TemporaryDirectory(prefix="fianco-deb-") as temp_dir:
        package_root = Path(temp_dir) / "fianco"
        app_dir = package_root / "opt" / "fianco"
        bin_dir = package_root / "usr" / "bin"
        desktop_dir = package_root / "usr" / "share" / "applications"
        metainfo_dir = package_root / "usr" / "share" / "metainfo"
        icon_png_dir = package_root / "usr" / "share" / "icons" / "hicolor" / "512x512" / "apps"
        icon_svg_dir = package_root / "usr" / "share" / "icons" / "hicolor" / "scalable" / "apps"
        control_dir = package_root / "DEBIAN"
        shutil.copytree(DIST_DIR / APP_NAME, app_dir, symlinks=True)
        for directory in (bin_dir, desktop_dir, metainfo_dir, icon_png_dir, icon_svg_dir, control_dir):
            directory.mkdir(parents=True)

        launcher = bin_dir / "fianco"
        launcher.write_text('#!/bin/sh\nexec /opt/fianco/Fianco "$@"\n', encoding="utf-8")
        launcher.chmod(0o755)

        shutil.copy2(DESKTOP_FILE, desktop_dir / DESKTOP_FILE.name)
        shutil.copy2(METAINFO_FILE, metainfo_dir / METAINFO_FILE.name)
        shutil.copy2(ICON_PNG, icon_png_dir / f"{APP_ID}.png")
        shutil.copy2(ICON_SVG, icon_svg_dir / f"{APP_ID}.svg")

        installed_kib = sum(
            path.stat().st_size for path in app_dir.rglob("*") if path.is_file()
        ) // 1024
        (control_dir / "control").write_text(
            "Package: fianco\n"
            f"Version: {version}\n"
            "Section: games\n"
            "Priority: optional\n"
            f"Architecture: {deb_arch}\n"
            "Depends: libc6 (>= 2.35)\n"
            f"Installed-Size: {installed_kib}\n"
            "Maintainer: Fianco contributors\n"
            "Homepage: https://github.com/zrebar/Fianco\n"
            "Description: Fianco abstract strategy game with classical symbolic AI\n",
            encoding="utf-8",
        )
        _write_deb_archive(package_root, output)
    return output


def _root_owned(tar_info: tarfile.TarInfo) -> tarfile.TarInfo:
    tar_info.uid = 0
    tar_info.gid = 0
    tar_info.uname = "root"
    tar_info.gname = "root"
    return tar_info


def _write_deb_archive(package_root: Path, output: Path) -> None:
    """Create the simple ar/tar structure used by Debian binary packages."""
    with tempfile.TemporaryDirectory(prefix="fianco-deb-archive-") as temp_dir:
        temp = Path(temp_dir)
        control_tar = temp / "control.tar.gz"
        data_tar = temp / "data.tar.gz"

        with tarfile.open(control_tar, "w:gz", dereference=False) as archive:
            archive.add(
                package_root / "DEBIAN" / "control",
                arcname="./control",
                recursive=False,
                filter=_root_owned,
            )
        with tarfile.open(data_tar, "w:gz", dereference=False) as archive:
            for directory in ("opt", "usr"):
                archive.add(
                    package_root / directory,
                    arcname=f"./{directory}",
                    filter=_root_owned,
                )

        with output.open("wb") as deb:
            deb.write(b"!<arch>\n")
            _write_ar_member(deb, "debian-binary", b"2.0\n")
            _write_ar_member(deb, "control.tar.gz", control_tar)
            _write_ar_member(deb, "data.tar.gz", data_tar)


def _write_ar_member(deb, name: str, source: bytes | Path) -> None:
    if isinstance(source, bytes):
        size = len(source)
    else:
        size = source.stat().st_size
    header = (
        f"{name + '/':<16}"
        f"{0:<12}"
        f"{0:<6}"
        f"{0:<6}"
        f"{'100644':<8}"
        f"{size:<10}`\n"
    ).encode("ascii")
    if len(header) != 60:
        raise AssertionError(f"Invalid ar member header for {name}")
    deb.write(header)
    if isinstance(source, bytes):
        deb.write(source)
    else:
        with source.open("rb") as member:
            shutil.copyfileobj(member, deb)
    if size % 2:
        deb.write(b"\n")


def appimage_architecture(arch: str) -> str:
    return {
        "x64": "x86_64",
        "arm64": "aarch64",
        "x86": "i686",
    }.get(arch, arch)


def find_appimagetool() -> Path | None:
    configured = os.environ.get("FIANCO_APPIMAGETOOL", "").strip()
    if configured:
        path = Path(configured)
        if not path.is_file():
            raise FileNotFoundError(f"FIANCO_APPIMAGETOOL does not exist: {path}")
        return path
    found = shutil.which("appimagetool")
    return Path(found) if found else None


def stage_appdir(appdir: Path, source_bundle: Path | None = None) -> Path:
    """Populate a FreeDesktop/AppImageHub-compliant AppDir from the frozen bundle."""
    bundle = source_bundle or (DIST_DIR / APP_NAME)
    app_lib_dir = appdir / "usr" / "lib" / "fianco"
    bin_dir = appdir / "usr" / "bin"
    desktop_dir = appdir / "usr" / "share" / "applications"
    metainfo_dir = appdir / "usr" / "share" / "metainfo"
    icon_png_dir = appdir / "usr" / "share" / "icons" / "hicolor" / "512x512" / "apps"
    icon_svg_dir = appdir / "usr" / "share" / "icons" / "hicolor" / "scalable" / "apps"

    shutil.copytree(bundle, app_lib_dir, symlinks=True)
    for directory in (bin_dir, desktop_dir, metainfo_dir, icon_png_dir, icon_svg_dir):
        directory.mkdir(parents=True, exist_ok=True)

    launcher = bin_dir / "fianco"
    launcher.write_text(
        '#!/bin/sh\n'
        'set -eu\n'
        'HERE="$(dirname "$(readlink -f "$0")")"\n'
        'exec "${HERE}/../lib/fianco/Fianco" "$@"\n',
        encoding="utf-8",
    )
    launcher.chmod(0o755)

    apprun = appdir / "AppRun"
    apprun.write_text(
        '#!/bin/sh\n'
        'set -eu\n'
        'HERE="$(dirname "$(readlink -f "$0")")"\n'
        'export PATH="${HERE}/usr/bin:${PATH}"\n'
        'export XDG_DATA_DIRS="${HERE}/usr/share:${XDG_DATA_DIRS:-/usr/local/share:/usr/share}"\n'
        'exec "${HERE}/usr/lib/fianco/Fianco" "$@"\n',
        encoding="utf-8",
    )
    apprun.chmod(0o755)

    # Root metadata files required by AppImage / AppImageHub.
    shutil.copy2(DESKTOP_FILE, appdir / DESKTOP_FILE.name)
    shutil.copy2(DESKTOP_FILE, desktop_dir / DESKTOP_FILE.name)
    shutil.copy2(METAINFO_FILE, metainfo_dir / METAINFO_FILE.name)

    root_icon_name = f"{APP_ID}.png"
    shutil.copy2(ICON_PNG, appdir / root_icon_name)
    shutil.copy2(ICON_PNG, icon_png_dir / root_icon_name)
    shutil.copy2(ICON_SVG, icon_svg_dir / f"{APP_ID}.svg")

    dir_icon = appdir / ".DirIcon"
    if dir_icon.exists() or dir_icon.is_symlink():
        dir_icon.unlink()
    dir_icon.symlink_to(root_icon_name)

    return appdir


def validate_appdir(appdir: Path) -> None:
    """Run FreeDesktop and AppStream validators when installed."""
    if shutil.which("desktop-file-validate"):
        run("desktop-file-validate", appdir / DESKTOP_FILE.name)
        run("desktop-file-validate", appdir / "usr" / "share" / "applications" / DESKTOP_FILE.name)
    if shutil.which("appstreamcli"):
        run(
            "appstreamcli",
            "validate",
            "--no-net",
            appdir / "usr" / "share" / "metainfo" / METAINFO_FILE.name,
        )


def make_appimage(version: str, arch: str) -> list[Path]:
    tool = find_appimagetool()
    if tool is None:
        if os.environ.get("FIANCO_REQUIRE_APPIMAGE", "").strip() in {"1", "true", "yes"}:
            raise FileNotFoundError(
                "appimagetool was not found. Install it or set FIANCO_APPIMAGETOOL."
            )
        print("Skipping AppImage build: appimagetool not found on PATH.", flush=True)
        return []

    appimage_arch = appimage_architecture(arch)
    output = RELEASE_DIR / f"{APP_NAME}-{version}-{appimage_arch}.AppImage"
    update_info = os.environ.get("FIANCO_APPIMAGE_UPDATE_INFO", "").strip()
    if not update_info and shutil.which("zsyncmake"):
        update_info = (
            f"gh-releases-zsync|zrebar|Fianco|latest|"
            f"{APP_NAME}-*-{appimage_arch}.AppImage.zsync"
        )

    with tempfile.TemporaryDirectory(prefix="fianco-appimage-") as temp_dir:
        appdir = stage_appdir(Path(temp_dir) / f"{APP_NAME}.AppDir")
        validate_appdir(appdir)

        env = os.environ.copy()
        env["ARCH"] = appimage_arch
        env["APPIMAGE_EXTRACT_AND_RUN"] = "1"
        env["VERSION"] = version

        command: list[str] = [str(tool)]
        if update_info:
            command.extend(["-u", update_info])
        command.extend([str(appdir), str(output)])

        print("+", " ".join(command), flush=True)
        subprocess.run(command, cwd=RELEASE_DIR, env=env, check=True)

    output.chmod(0o755)
    artifacts = [output]
    zsync_path = Path(f"{output}.zsync")
    if zsync_path.is_file():
        artifacts.append(zsync_path)
    return artifacts


def make_dmg(version: str, arch: str) -> Path:
    app = DIST_DIR / f"{APP_NAME}.app"
    output = RELEASE_DIR / f"{APP_NAME}-{version}-macos-{arch}.dmg"
    run(
        "hdiutil",
        "create",
        "-volname",
        APP_NAME,
        "-srcfolder",
        app,
        "-ov",
        "-format",
        "UDZO",
        output,
    )
    return output


def print_hashes(paths: list[Path]) -> None:
    for path in paths:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        print(f"SHA256 {path.name}: {digest}")


def main() -> None:
    version = release_version()
    os_name = target_os()
    arch = architecture()
    RELEASE_DIR.mkdir(exist_ok=True)

    print(f"Building Fianco {version} for {os_name}-{arch}", flush=True)
    build_with_pyinstaller()
    smoke_test()

    if os_name == "macos":
        # Ad-hoc signing makes both distributed copies internally consistent. Public
        # releases still need a Developer ID and notarization to avoid Gatekeeper prompts.
        run(
            "codesign",
            "--force",
            "--deep",
            "--sign",
            "-",
            DIST_DIR / f"{APP_NAME}.app",
        )

    artifacts = [make_portable_archive(version, os_name, arch)]
    if os_name == "linux":
        artifacts.append(make_deb(version, arch))
        artifacts.extend(make_appimage(version, arch))
    elif os_name == "macos":
        artifacts.append(make_dmg(version, arch))

    print_hashes(artifacts)
    print("Release artifacts:", flush=True)
    for artifact in artifacts:
        print(f"  {artifact.relative_to(ROOT)}", flush=True)


if __name__ == "__main__":
    main()
