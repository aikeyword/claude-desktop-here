# Claude Desktop for Linux

This repository checks Anthropic's official Debian package repository daily for
Claude Desktop updates (amd64 and arm64). When a newer version is published,
the packages are downloaded and verified against the repository's SHA-256
checksums, published as a GitHub Release, and the version manifest is synced to
`main`.

## Latest version

The current version and official package download URLs are in
[latest.json](./latest.json). Download the corresponding `.deb` for your
architecture from the [latest GitHub Release](https://github.com/aikeyword/claude-desktop-here/releases/latest).

## Download and verify

Run the following from the repository root to download the package for the
current machine's architecture. To choose another supported architecture, use
`--arch amd64` or `--arch arm64`.

```bash
python3 scripts/claude_desktop.py download
```

The `.deb` is saved under `downloads/` and verified against the official
repository's published size and SHA-256 checksum. Install it with:

```bash
sudo apt install ./downloads/claude-desktop_*_amd64.deb
```

For arm64, replace `amd64` with `arm64`.

The scheduled GitHub Actions workflow runs daily. It only downloads packages
when Anthropic publishes a newer version. Binary packages are kept as release
assets rather than committed to Git, because each package exceeds GitHub's
100 MB per-file limit.