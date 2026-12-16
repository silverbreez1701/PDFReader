# Security Policy

## Reporting a vulnerability

Please report security problems privately through GitHub's **Report a vulnerability** button on the Security tab of this repository, rather than in a public issue. Include the PDF or steps that trigger the problem if you can.

## Scope

PDF Reader opens untrusted files, so the most important areas are:

- PDF parsing and rendering (done by PDFium through pypdfium2)
- The Windows installer (`installer/setup.py`) and the uninstaller it installs

The latest review is in [docs/security-review.md](docs/security-review.md).
