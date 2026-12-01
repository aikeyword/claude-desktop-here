# Claude Desktop for Linux, Windows, and macOS; Claude for Chrome

This repository checks Anthropic's official Linux APT, Windows MSIX, macOS
release, and Google Chrome extension update endpoints daily. Updated packages
are downloaded, verified, and published to a GitHub Release. The version
manifest and updater are synced to `main`.

## Latest version

The current platform versions and official package URLs are in
[latest.json](./latest.json). Download the matching platform/version asset from
the [GitHub Releases page](https://github.com/aikeyword/claude-desktop-here/releases).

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
[matching Claude Desktop version release](https://github.com/aikeyword/claude-desktop-here/releases).
The Windows packages can also be downloaded from the version manifest with:

```bash
python3 scripts/claude_desktop.py download --platform windows --all
```

Install the x64 package for the current Windows user with PowerShell:

```powershell
Add-AppxPackage -Path .\Claude-Desktop-6.28899.6-win-x64.msix
```

Use the `arm64` package on Windows arm64.

## macOS

The official macOS universal app archive is available from the
[matching Claude Desktop version release](https://github.com/aikeyword/claude-desktop-here/releases).
This is Anthropic's `.zip` app bundle (compatible with Intel and Apple Silicon),
discovered through its official `RELEASES.json` feed. It is not a DMG or PKG.
Download it through the version manifest with:

```bash
python3 scripts/claude_desktop.py download --platform macos
```

After extracting the ZIP, move `Claude.app` to `/Applications`.

## Claude for Chrome

The current CRX is attached to the same
[latest Linux/Windows version Release](https://github.com/aikeyword/claude-desktop-here/releases).
The updater retrieves it from Google's official Chrome Web Store update
service and verifies its SHA-256, extension ID, and version. For normal
browser-managed installation and updates, use the
[Chrome Web Store listing](https://chromewebstore.google.com/detail/claude/fcoeoabgfenejglbffodgkkbkcdhcgfn).

Download the CRX locally with:

```bash
python3 scripts/claude_desktop.py download --platform chrome
```

## Automatic updates

The GitHub Actions workflow runs daily at 04:17 UTC and can also be started
manually. It checks Linux, Windows, macOS, and Chrome extension versions
independently. If an asset is missing or its upstream version is newer, it
downloads and verifies the affected package. The current packages are grouped
under the newer of the Linux and Windows version tags; the macOS archive and
Chrome CRX are attached to that same Release even when their versions differ.
Filenames and `latest.json` retain each package's actual version. The version
manifest is synced to `main`. Binary installers are Release assets, not Git
files, and superseded local downloads are removed so the `downloads/` folder
does not accumulate old packages.