#!/usr/bin/env python3
import argparse
import hashlib
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path


APT_ROOT = "https://downloads.claude.ai/claude-desktop/apt/stable"
ARCHITECTURES = ("amd64", "arm64")
MANIFEST = Path("latest.json")
DOWNLOAD_DIR = Path("downloads")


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
        result = subprocess.run(
            ["dpkg", "--compare-versions", package["Version"], "gt", latest["Version"]],
            check=False,
        )
        if result.returncode == 0:
            latest = package
    return latest


def official_package(architecture):
    index_url = (
        f"{APT_ROOT}/dists/stable/main/binary-{architecture}/Packages"
    )
    with urllib.request.urlopen(index_url, timeout=60) as response:
        text = response.read().decode("utf-8")
    package = parse_packages(text, architecture)

    version = package["Version"]
    if not re.fullmatch(r"[0-9][A-Za-z0-9.+:~_-]*", version):
        raise RuntimeError(f"Unexpected package version: {version!r}")

    filename = package["Filename"]
    expected_filename = f"pool/main/c/claude-desktop/claude-desktop_{version}_{architecture}.deb"
    if filename != expected_filename:
        raise RuntimeError(f"Unexpected package path in official index: {filename!r}")

    return {
        "filename": Path(filename).name,
        "url": f"{APT_ROOT}/{filename}",
        "size": int(package["Size"]),
        "sha256": package["SHA256"],
        "version": version,
    }


def check_for_update():
    packages = {arch: official_package(arch) for arch in ARCHITECTURES}
    versions = {package["version"] for package in packages.values()}
    if len(versions) != 1:
        raise RuntimeError(f"Official architecture versions do not match: {versions}")
    version = versions.pop()

    current = None
    if MANIFEST.exists():
        current = json.loads(MANIFEST.read_text(encoding="utf-8")).get("version")
    if current:
        result = subprocess.run(
            ["dpkg", "--compare-versions", version, "gt", current],
            check=False,
        )
        if result.returncode != 0:
            print(f"Claude Desktop {version} is not newer than {current}")
            return

    manifest = {
        "version": version,
        "packages": {
            arch: {key: value for key, value in package.items() if key != "version"}
            for arch, package in packages.items()
        },
    }
    MANIFEST.write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Found Claude Desktop {version}")


def download_packages(architectures):
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    version = manifest["version"]
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

    for architecture in architectures:
        package = manifest["packages"][architecture]
        filename = package["filename"]
        expected_name = f"claude-desktop_{version}_{architecture}.deb"
        if filename != expected_name:
            raise RuntimeError(f"Unexpected manifest filename: {filename!r}")

        destination = DOWNLOAD_DIR / filename
        temporary = destination.with_suffix(destination.suffix + ".part")
        digest = hashlib.sha256()
        size = 0
        try:
            with urllib.request.urlopen(package["url"], timeout=60) as response:
                with temporary.open("wb") as output:
                    while chunk := response.read(1024 * 1024):
                        output.write(chunk)
                        digest.update(chunk)
                        size += len(chunk)
            if size != package["size"]:
                raise RuntimeError(
                    f"Size mismatch for {filename}: expected {package['size']}, got {size}"
                )
            if digest.hexdigest() != package["sha256"]:
                raise RuntimeError(f"SHA-256 mismatch for {filename}")
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)
        print(f"Downloaded and verified {destination}")


def local_architecture():
    result = subprocess.run(
        ["dpkg", "--print-architecture"],
        check=True,
        capture_output=True,
        text=True,
    )
    architecture = result.stdout.strip()
    if architecture not in ARCHITECTURES:
        raise RuntimeError(f"Unsupported architecture: {architecture}")
    return architecture


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("check", "download", "version"))
    architecture = parser.add_mutually_exclusive_group()
    architecture.add_argument("--arch", choices=ARCHITECTURES)
    architecture.add_argument("--all", action="store_true")
    args = parser.parse_args()

    if args.command == "check":
        check_for_update()
    elif args.command == "download":
        if args.all:
            selected_architectures = ARCHITECTURES
        else:
            selected_architectures = (args.arch or local_architecture(),)
        download_packages(selected_architectures)
    else:
        print(json.loads(MANIFEST.read_text(encoding="utf-8"))["version"])


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, ValueError, RuntimeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)
