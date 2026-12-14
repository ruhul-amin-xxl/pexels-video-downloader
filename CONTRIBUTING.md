# Contributing

Thanks for your interest in contributing to pexels-video-downloader! This short guide explains how to run the tests, report bugs, and submit changes.

## Running tests

Run the test suite from the repository root with:

```bash
python -m unittest discover -s tests
```

Please make sure all tests pass before opening a pull request.

## Reporting bugs

Open an issue describing the problem. Include the exact command you ran and the full error message or output you saw, so the bug can be reproduced.

## Pull requests

- Keep the command-line interface backward compatible: existing commands and options should keep working the way they do today.
- Add tests for any new behaviour, and update existing tests when behaviour changes on purpose.
- Keep each pull request focused on a single change, and describe what it does and why.
