#!/usr/bin/env python3
import argparse
import base64
import hashlib
import json
import plistlib
import re
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import urlencode, urlparse
from xml.etree import ElementTree


APT_ROOT = "https://downloads.claude.ai/claude-desktop/apt/stable"
WINDOWS_ROOT = "https://claude.ai/api/desktop/win32"
MACOS_ROOT = "https://downloads.claude.ai/releases/darwin/universal"
CHROME_UPDATE_ROOT = "https://clients2.google.com/service/update2/crx"
CHROME_EXTENSION_ID = "fcoeoabgfenejglbffodgkkbkcdhcgfn"
LINUX_ARCHITECTURES = ("amd64", "arm64")
WINDOWS_ARCHITECTURES = ("x64", "arm64")
MACOS_ARCHITECTURES = ("universal",)
CHROME_ARCHITECTURES = ("extension",)
PLATFORMS = ("linux", "windows", "macos", "chrome")
PLATFORM_ARCHITECTURES = {
    "linux": LINUX_ARCHITECTURES,
    "windows": WINDOWS_ARCHITECTURES,
    "macos": MACOS_ARCHITECTURES,
    "chrome": CHROME_ARCHITECTURES,
}
MANIFEST = Path("latest.json")
DOWNLOAD_DIR = Path("downloads")
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"


def compare_versions(candidate, current):
    result = subprocess.run(
        ["dpkg", "--compare-versions", candidate, "gt", current],
        check=False,
    )
    if result.returncode == 0:
        return 1
    result = subprocess.run(
        ["dpkg", "--compare-versions", candidate, "eq", current],
        check=False,
    )
    return 0 if result.returncode == 0 else -1


def parse_packages(text, architecture):
    packages = []
    for stanza in text.strip().split("\n\n"):
        fields = {}
        for line in stanza.splitlines():
            if line[:1].isspace() and fields:
                key = next(reversed(fields))
                fields[key] += "\n" + line.strip()
            elif ": " in line:
                key, value = line.split(": ", 1)
                fields[key] = value
        if (
            fields.get("Package") == "claude-desktop"
            and fields.get("Architecture") == architecture
        ):
            packages.append(fields)

    if not packages:
        raise RuntimeError(f"No Claude Desktop package found for {architecture}")

    latest = packages[0]
    for package in packages[1:]:
        if compare_versions(package["Version"], latest["Version"]) > 0:
            latest = package
    return latest


def official_linux_package(architecture):
    index_url = f"{APT_ROOT}/dists/stable/main/binary-{architecture}/Packages"
    with urllib.request.urlopen(index_url, timeout=60) as response:
        text = response.read().decode("utf-8")
    package = parse_packages(text, architecture)

    version = package["Version"]
    if not re.fullmatch(r"[0-9][A-Za-z0-9.+:~_-]*", version):
        raise RuntimeError(f"Unexpected package version: {version!r}")

    filename = package["Filename"]
    expected_filename = (
        f"pool/main/c/claude-desktop/claude-desktop_{version}_{architecture}.deb"
    )
    if filename != expected_filename:
        raise RuntimeError(f"Unexpected package path in official index: {filename!r}")

    return {
        "filename": Path(filename).name,
        "url": f"{APT_ROOT}/{filename}",
        "size": int(package["Size"]),
        "sha256": package["SHA256"],
        "version": version,
    }


def official_windows_package(architecture):
    redirect_url = f"{WINDOWS_ROOT}/{architecture}/msix/latest/redirect"
    request = urllib.request.Request(
        redirect_url,
        headers={"User-Agent": USER_AGENT, "Range": "bytes=0-0"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        resolved_url = response.geturl()
        parsed_url = urlparse(resolved_url)
        match = re.fullmatch(
            rf"/releases/win32/{architecture}/([0-9]+(?:\.[0-9]+){{1,3}})/Claude-[A-Za-z0-9]+\.msix",
            parsed_url.path,
        )
        if parsed_url.scheme != "https" or parsed_url.hostname != "downloads.claude.ai":
            raise RuntimeError(f"Unexpected Windows package host: {resolved_url}")
        if not match:
            raise RuntimeError(f"Cannot determine Windows package version from {resolved_url}")

        content_range = response.headers.get("Content-Range", "")
        range_match = re.fullmatch(r"bytes \d+-\d+/(\d+)", content_range)
        size_header = response.headers.get("Content-Length")
        size = int(range_match.group(1)) if range_match else int(size_header or 0)
        if size <= 0:
            raise RuntimeError(f"Cannot determine Windows package size from {resolved_url}")

    version = match.group(1)
    return {
        "filename": f"Claude-Desktop-{version}-win-{architecture}.msix",
        "url": resolved_url,
        "size": size,
        "version": version,
    }


def official_macos_package():
    releases_url = f"{MACOS_ROOT}/RELEASES.json"
    with urllib.request.urlopen(releases_url, timeout=60) as response:
        releases = json.load(response)

    version = releases.get("currentRelease")
    release = next(
        (
            item
            for item in releases.get("releases", [])
            if item.get("version") == version
        ),
        None,
    )
    update = release.get("updateTo") if release else None
    package_url = update.get("url") if update else None
    if not version or not update or update.get("version") != version:
        raise RuntimeError("Official macOS release manifest has no current package")
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}", version):
        raise RuntimeError(f"Unexpected macOS version: {version!r}")

    parsed_url = urlparse(package_url or "")
    match = re.fullmatch(
        rf"/releases/darwin/universal/{re.escape(version)}/Claude-([A-Za-z0-9]+)\.zip",
        parsed_url.path,
    )
    if parsed_url.scheme != "https" or parsed_url.hostname != "downloads.claude.ai":
        raise RuntimeError(f"Unexpected macOS package host: {package_url}")
    if not match:
        raise RuntimeError(f"Unexpected macOS package path: {package_url}")

    request = urllib.request.Request(
        package_url,
        headers={"User-Agent": USER_AGENT, "Range": "bytes=0-0"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        content_range = response.headers.get("Content-Range", "")
        range_match = re.fullmatch(r"bytes \d+-\d+/(\d+)", content_range)
        size_header = response.headers.get("Content-Length")
        size = int(range_match.group(1)) if range_match else int(size_header or 0)
    if size <= 0:
        raise RuntimeError(f"Cannot determine macOS package size from {package_url}")

    return {
        "filename": f"Claude-Desktop-{version}-macos-universal.zip",
        "url": package_url,
        "size": size,
        "version": version,
    }


def official_chrome_package():
    params = {
        "response": "updatecheck",
        "prodversion": "131.0.0.0",
        "acceptformat": "crx2,crx3",
        "x": f"id={CHROME_EXTENSION_ID}&installsource=ondemand&uc",
    }
    request_url = f"{CHROME_UPDATE_ROOT}?{urlencode(params)}"
    request = urllib.request.Request(
        request_url,
        headers={"User-Agent": "Mozilla/5.0 Chrome/131.0.0.0"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        root = ElementTree.fromstring(response.read())

    app = next(
        (
            element
            for element in root.iter()
            if element.tag.endswith("app")
            and element.attrib.get("appid") == CHROME_EXTENSION_ID
        ),
        None,
    )
    update = next(
        (
            element
            for element in app
            if element.tag.endswith("updatecheck")
            and element.attrib.get("status") == "ok"
        ),
        None,
    ) if app is not None else None
    if update is None:
        raise RuntimeError(f"Google returned no update for Chrome extension {CHROME_EXTENSION_ID}")

    version = update.attrib.get("version", "")
    package_url = update.attrib.get("codebase", "")
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}", version):
        raise RuntimeError(f"Unexpected Chrome extension version: {version!r}")
    parsed_url = urlparse(package_url)
    if (
        parsed_url.scheme != "https"
        or parsed_url.hostname != "clients2.googleusercontent.com"
    ):
        raise RuntimeError(f"Unexpected Chrome extension package host: {package_url}")

    filename = f"{CHROME_EXTENSION_ID}_{version.replace('.', '_')}_0.crx"
    if Path(parsed_url.path).name.lower() != filename:
        raise RuntimeError(f"Unexpected Chrome extension package path: {package_url}")
    size = int(update.attrib.get("size", "0"))
    sha256 = update.attrib.get("hash_sha256", "")
    if size <= 0 or not re.fullmatch(r"[0-9a-fA-F]{64}", sha256):
        raise RuntimeError("Google's update response has invalid package integrity metadata")

    return {
        "filename": filename,
        "url": package_url,
        "size": size,
        "sha256": sha256.lower(),
        "version": version,
    }


def current_platform_manifest(manifest, platform):
    if platform in manifest:
        return manifest[platform]
    if platform == "linux" and "version" in manifest and "packages" in manifest:
        return {"version": manifest["version"], "packages": manifest["packages"]}
    return None


def check_for_update():
    latest = {}
    for platform, architectures, package_lookup in (
        ("linux", LINUX_ARCHITECTURES, official_linux_package),
        ("windows", WINDOWS_ARCHITECTURES, official_windows_package),
        (
            "macos",
            MACOS_ARCHITECTURES,
            lambda _architecture: official_macos_package(),
        ),
        (
            "chrome",
            CHROME_ARCHITECTURES,
            lambda _architecture: official_chrome_package(),
        ),
    ):
        packages = {arch: package_lookup(arch) for arch in architectures}
        versions = {package["version"] for package in packages.values()}
        if len(versions) != 1:
            raise RuntimeError(
                f"Official {platform} architecture versions do not match: {versions}"
            )
        version = versions.pop()
        latest[platform] = {
            "version": version,
            "packages": {
                arch: {key: value for key, value in package.items() if key != "version"}
                for arch, package in packages.items()
            },
        }

    previous = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
    manifest = {}
    for platform in PLATFORMS:
        current = current_platform_manifest(previous, platform)
        candidate = latest[platform]
        if current and compare_versions(candidate["version"], current["version"]) < 0:
            manifest[platform] = current
            print(
                f"{platform}: official version {candidate['version']} is older than "
                f"manifest version {current['version']}; keeping current manifest"
            )
        else:
            manifest[platform] = candidate
            print(f"{platform}: official latest version is {candidate['version']}")

    serialized = json.dumps(manifest, indent=2) + "\n"
    if not MANIFEST.exists() or MANIFEST.read_text(encoding="utf-8") != serialized:
        MANIFEST.write_text(serialized, encoding="utf-8")


def validate_msix(path, version, architecture):
    if not zipfile.is_zipfile(path):
        raise RuntimeError(f"Downloaded package is not a valid MSIX: {path.name}")
    with zipfile.ZipFile(path) as archive:
        manifest_name = next(
            (
                name
                for name in archive.namelist()
                if name.lower().endswith("appxmanifest.xml")
            ),
            None,
        )
        if not manifest_name or "AppxSignature.p7x" not in archive.namelist():
            raise RuntimeError(f"MSIX manifest or package signature is missing: {path.name}")
        root = ElementTree.fromstring(archive.read(manifest_name))
        identity = next(
            (element for element in root.iter() if element.tag.endswith("Identity")),
            None,
        )
        if identity is None:
            raise RuntimeError(f"MSIX identity is missing: {path.name}")
        package_version = identity.attrib.get("Version", "")
        if (
            identity.attrib.get("Name") != "Claude"
            or identity.attrib.get("ProcessorArchitecture") != architecture
            or "Anthropic, PBC" not in identity.attrib.get("Publisher", "")
            or not package_version.startswith(f"{version}.")
        ):
            raise RuntimeError(f"Unexpected MSIX identity in {path.name}: {identity.attrib}")


def validate_macos_zip(path, version):
    if not zipfile.is_zipfile(path):
        raise RuntimeError(f"Downloaded package is not a valid macOS ZIP: {path.name}")
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        info_path = next(
            (name for name in names if name.endswith("Claude.app/Contents/Info.plist")),
            None,
        )
        if not info_path or not any(
            name.endswith("Claude.app/Contents/_CodeSignature/CodeResources")
            for name in names
        ):
            raise RuntimeError(f"Claude app bundle or signature is missing: {path.name}")
        info = plistlib.loads(archive.read(info_path))
        if (
            info.get("CFBundleIdentifier") != "com.anthropic.claudefordesktop"
            or not str(info.get("CFBundleShortVersionString", "")).startswith(version)
        ):
            raise RuntimeError(f"Unexpected macOS app metadata in {path.name}: {info}")


def validate_chrome_crx(path, version):
    with path.open("rb") as package:
        header = package.read(12)
        if len(header) != 12 or header[:4] != b"Cr24":
            raise RuntimeError(f"Invalid Chrome extension package header: {path.name}")
        crx_version = int.from_bytes(header[4:8], "little")
        if crx_version == 3:
            zip_offset = 12 + int.from_bytes(header[8:12], "little")
        elif crx_version == 2:
            signature_length = int.from_bytes(package.read(4), "little")
            zip_offset = (
                16
                + int.from_bytes(header[8:12], "little")
                + signature_length
            )
        else:
            raise RuntimeError(f"Unsupported CRX format version {crx_version}")
        if zip_offset >= path.stat().st_size:
            raise RuntimeError(f"Invalid Chrome extension package header: {path.name}")

    if not zipfile.is_zipfile(path):
        raise RuntimeError(f"Chrome extension package has no valid ZIP payload: {path.name}")
    with zipfile.ZipFile(path) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    if manifest.get("name") != "Claude" or manifest.get("version") != version:
        raise RuntimeError(f"Unexpected Chrome extension manifest in {path.name}")
    public_key = manifest.get("key")
    if not public_key:
        raise RuntimeError(f"Chrome extension public key is missing: {path.name}")
    key_hash = hashlib.sha256(base64.b64decode(public_key, validate=True)).digest()[:16]
    extension_id = "".join(
        chr(ord("a") + nibble)
        for byte in key_hash
        for nibble in (byte >> 4, byte & 0x0F)
    )
    if extension_id != CHROME_EXTENSION_ID:
        raise RuntimeError(
            f"Chrome extension ID mismatch: expected {CHROME_EXTENSION_ID}, got {extension_id}"
        )


def remove_superseded_packages(platform, architecture, current_filename):
    patterns = {
        "linux": f"claude-desktop_*_{architecture}.deb",
        "windows": f"Claude-Desktop-*-win-{architecture}.msix",
        "macos": "Claude-Desktop-*-macos-universal.zip",
        "chrome": f"{CHROME_EXTENSION_ID}_*.crx",
    }
    pattern = patterns[platform]
    for path in DOWNLOAD_DIR.glob(pattern):
        if path.name != current_filename:
            path.unlink()
            print(f"Removed superseded package {path}")


def download_packages(platform, architectures):
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    platform_manifest = current_platform_manifest(manifest, platform)
    if not platform_manifest:
        raise RuntimeError(f"No {platform} package information in {MANIFEST}")
    version = platform_manifest["version"]
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

    for architecture in architectures:
        package = platform_manifest["packages"][architecture]
        filename = package["filename"]
        if Path(filename).name != filename:
            raise RuntimeError(f"Unexpected package filename: {filename!r}")
        if platform == "linux":
            expected_name = f"claude-desktop_{version}_{architecture}.deb"
            if architecture not in LINUX_ARCHITECTURES or filename != expected_name:
                raise RuntimeError(f"Unexpected Linux package filename: {filename!r}")
        else:
            if platform == "windows":
                expected_name = f"Claude-Desktop-{version}-win-{architecture}.msix"
                if architecture not in WINDOWS_ARCHITECTURES or filename != expected_name:
                    raise RuntimeError(f"Unexpected Windows package filename: {filename!r}")
            else:
                if platform == "macos":
                    expected_name = f"Claude-Desktop-{version}-macos-universal.zip"
                    if architecture not in MACOS_ARCHITECTURES or filename != expected_name:
                        raise RuntimeError(f"Unexpected macOS package filename: {filename!r}")
                else:
                    expected_name = (
                        f"{CHROME_EXTENSION_ID}_{version.replace('.', '_')}_0.crx"
                    )
                    if architecture not in CHROME_ARCHITECTURES or filename != expected_name:
                        raise RuntimeError(f"Unexpected Chrome package filename: {filename!r}")

        destination = DOWNLOAD_DIR / filename
        temporary = destination.with_suffix(destination.suffix + ".part")
        digest = hashlib.sha256()
        size = 0
        try:
            with urllib.request.urlopen(package["url"], timeout=90) as response:
                with temporary.open("wb") as output:
                    while chunk := response.read(1024 * 1024):
                        output.write(chunk)
                        digest.update(chunk)
                        size += len(chunk)
            if size != package["size"]:
                raise RuntimeError(
                    f"Size mismatch for {filename}: expected {package['size']}, got {size}"
                )
            if platform == "linux" and digest.hexdigest() != package["sha256"]:
                raise RuntimeError(f"SHA-256 mismatch for {filename}")
            if platform == "chrome" and digest.hexdigest() != package["sha256"]:
                raise RuntimeError(f"SHA-256 mismatch for {filename}")
            if platform == "windows":
                validate_msix(temporary, version, architecture)
            if platform == "macos":
                validate_macos_zip(temporary, version)
            if platform == "chrome":
                validate_chrome_crx(temporary, version)
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)
        remove_superseded_packages(platform, architecture, filename)
        print(
            f"Downloaded and verified {destination} "
            f"(SHA-256 {digest.hexdigest()})"
        )


def local_linux_architecture():
    result = subprocess.run(
        ["dpkg", "--print-architecture"],
        check=True,
        capture_output=True,
        text=True,
    )
    architecture = result.stdout.strip()
    if architecture not in LINUX_ARCHITECTURES:
        raise RuntimeError(f"Unsupported Linux architecture: {architecture}")
    return architecture


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("check", "download", "version"))
    parser.add_argument("--platform", choices=PLATFORMS)
    architecture = parser.add_mutually_exclusive_group()
    architecture.add_argument(
        "--arch",
        choices=(*LINUX_ARCHITECTURES, *WINDOWS_ARCHITECTURES),
    )
    architecture.add_argument("--all", action="store_true")
    args = parser.parse_args()

    if args.command == "check":
        if args.platform or args.arch or args.all:
            parser.error("check does not accept platform or architecture options")
        check_for_update()
    elif args.command == "version":
        if args.platform not in PLATFORMS or args.arch or args.all:
            parser.error("version requires --platform linux|windows|macos|chrome")
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        platform_manifest = current_platform_manifest(manifest, args.platform)
        if not platform_manifest:
            raise RuntimeError(f"No {args.platform} version found in {MANIFEST}")
        print(platform_manifest["version"])
    else:
        if args.platform not in PLATFORMS:
            parser.error("download requires --platform linux|windows|macos|chrome")
        supported_architectures = PLATFORM_ARCHITECTURES[args.platform]
        if args.all:
            selected_architectures = supported_architectures
        elif args.arch:
            if args.arch not in supported_architectures:
                parser.error(f"{args.arch} is not valid for {args.platform}")
            selected_architectures = (args.arch,)
        elif args.platform == "linux":
            selected_architectures = (local_linux_architecture(),)
        elif args.platform == "macos":
            selected_architectures = MACOS_ARCHITECTURES
        elif args.platform == "chrome":
            selected_architectures = CHROME_ARCHITECTURES
        else:
            selected_architectures = ("x64",)
        download_packages(args.platform, selected_architectures)


if __name__ == "__main__":
    try:
        main()
    except (
        OSError,
        KeyError,
        ValueError,
        RuntimeError,
        zipfile.BadZipFile,
        plistlib.InvalidFileException,
        ElementTree.ParseError,
    ) as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)
