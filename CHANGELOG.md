# Changelog

## v2.1.0 — 2026-12-14

### Added
- `--version` flag; the banner and User-Agent now report the real version.
- JSON config file support: `--config PATH`, `$PEXELS_DL_CONFIG`, or a
  `pexels-downloader.json` in the current folder. CLI flags override the
  config file; anything still missing falls back to the interactive prompts,
  so existing workflows are unchanged.
- Meaningful exit codes for scripts: `0` ok, `1` failures / interrupted /
  disk guard, `2` bad options or missing input.
- Elapsed time in the final summary.
- GitHub Actions release workflow: pushing a `v*` tag builds a Linux binary
  and a Windows `.exe` with PyInstaller and attaches both to a GitHub Release.

### Fixed
- Resuming a `.part` file could loop forever as "incomplete" when the server
  answered `206 Partial Content` without a `Content-Length` header.
- Invalid options (e.g. `--count 0`, `--threads 0`, min duration larger than
  max duration) now fail fast with a clear message instead of crashing or
  misbehaving mid-run.
- Closed/piped stdin at a prompt now exits cleanly with a hint instead of an
  `EOFError` traceback.
- A `metadata.json` with valid JSON but the wrong shape no longer crashes the
  run with `KeyError`; it is backed up like a corrupt file.
- API errors are reported properly: invalid JSON responses and HTTP 5xx now
  retry with a message, a malformed rate-limit header no longer crashes, and
  a bad API key explains where to get/check the key.
- Download failures keep the real error (HTTP status / exception message) in
  `failed.txt` instead of just the exception class name.
- Very long keywords are truncated in folder/file names so paths stay under
  Windows limits.

### Changed
- README rewritten: badges, ready-made app downloads, config-file example,
  more usage examples, exit-code documentation.
