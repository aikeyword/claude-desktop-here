# Claude Desktop for Linux and Windows

This repository checks Anthropic's official Linux APT repository and Windows
MSIX download endpoints daily. When a platform publishes a newer version, its
packages are downloaded, verified, and published to a GitHub Release. The
version manifest and updater are synced to `main`.

## Latest version

The current platform versions and official package URLs are in
[latest.json](./latest.json). Download the package for your platform and
architecture from the [latest GitHub Release](https://github.com/aikeyword/claude-desktop-here/releases/latest).

## Download and verify

Run the following from the repository root to download the package for the
current machine's architecture. To choose another supported architecture, use
`--arch amd64` or `--arch arm64`.

```bash
python3 scripts/claude_desktop.py download --platform linux
```

The `.deb` is saved under `downloads/` and verified against the official
repository's published size and SHA-256 checksum. Install it with:

```bash
sudo apt install ./downloads/claude-desktop_*_amd64.deb
```

For arm64, replace `amd64` with `arm64`.

## Windows

Download the latest x64 or arm64 MSIX from the
[Claude Desktop Release](https://github.com/aikeyword/claude-desktop-here/releases/latest).
The Windows packages can also be downloaded from the version manifest with:

```bash
python3 scripts/claude_desktop.py download --platform windows --all
```

Install the x64 package for the current Windows user with PowerShell:

```powershell
Add-AppxPackage -Path .\Claude-Desktop-6.28899.6-win-x64.msix
```

Use the `arm64` package on Windows arm64.

## Automatic updates

The GitHub Actions workflow runs daily at 04:17 UTC and can also be started
manually. It checks Linux and Windows versions independently. If either
platform has a newer version or its release assets are missing, it downloads
and verifies the relevant architecture packages and publishes them. Platforms
with matching version numbers share one Release; differing platform versions
are published under their respective version tags. The version manifest is
synced to `main`. Binary installers are Release assets, not Git files, and
superseded local downloads are removed so the `downloads/` folder does not
accumulate old installers.