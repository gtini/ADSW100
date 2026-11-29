#!/usr/bin/env python3
"""Generate an lwIP 2.2.x ROM filesystem from WebUI."""

from pathlib import Path
from sys import argv
import re
import tempfile


WEB_DIR = Path(__file__).resolve().parent
SOURCE_DIR = WEB_DIR
OUTPUT_DIR = WEB_DIR.parent / "Middlewares/Third_Party/LwIP/src/apps/http"
OUTPUT_FILE = OUTPUT_DIR / "fsdata.inc"
ASSETS = {
    "index.html": ("text/html; charset=utf-8", "no-cache"),
    "style.css": ("text/css", "no-cache"),
    "app.js": ("application/javascript", "no-cache"),
    "http.js": ("application/javascript", "no-cache"),
    "vendor/bootstrap.min.css": ("text/css", "max-age=3600"),
}


def c_identifier(path: str, used: set[str]) -> str:
    base = re.sub(r"[^A-Za-z0-9_]", "_", path)
    identifier = base
    suffix = 2

    while identifier in used:
        identifier = f"{base}_{suffix}"
        suffix += 1

    used.add(identifier)
    return identifier


def byte_lines(data: bytes) -> list[str]:
    values = [f"0x{value:02x}" for value in data]

    return [
        "    " + ", ".join(values[index:index + 12]) + ","
        for index in range(0, len(values), 12)
    ]


def source_files() -> list[Path]:
    return [SOURCE_DIR / name for name in ASSETS]


def format_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"

    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"

    return f"{size / (1024 * 1024):.2f} MB"


def print_summary(files: list[Path]) -> None:
    total_size = 0

    print()
    print("Web filesystem:")
    print("-" * 60)

    for path in files:
        relative = path.relative_to(SOURCE_DIR).as_posix()
        size = path.stat().st_size
        total_size += size

        print(f"  /{relative:<43} {format_size(size):>10}")

    print("-" * 60)
    print(f"  Files: {len(files)}")
    print(f"  Total web data: {format_size(total_size)}")
    print()


def generate() -> str:
    files = source_files()

    if not files:
        raise SystemExit(f"No web files found in {SOURCE_DIR}")

    if SOURCE_DIR / "index.html" not in files:
        raise SystemExit(
            f"Missing required web root: {SOURCE_DIR / 'index.html'}"
        )

    print_summary(files)

    lines = [
        "/* Automatically generated from WebUI. Do not edit manually. */",
        '#include "lwip/apps/fs.h"',
        '#include "lwip/def.h"',
        "",
        "#define file_NULL ((const struct fsdata_file *)NULL)",
        "",
    ]

    entries: list[tuple[str, int]] = []
    used: set[str] = set()

    for path in files:
        uri = "/" + path.relative_to(SOURCE_DIR).as_posix()
        name = uri.encode("utf-8") + b"\0"
        payload = path.read_bytes()
        kind, cache = ASSETS[uri[1:]]
        header = (f"HTTP/1.0 200 OK\r\nContent-Type: {kind}\r\n"
                  f"Content-Length: {len(payload)}\r\nCache-Control: {cache}\r\n"
                  "Connection: close\r\nX-Content-Type-Options: nosniff\r\n\r\n")
        data = name + header.encode("ascii") + payload

        identifier = c_identifier(uri, used)

        entries.append((identifier, len(name)))

        lines.extend([
            f"static const unsigned char data_{identifier}[] =",
            "{",
            *byte_lines(data),
            "};",
            "",
        ])

    previous = "NULL"

    for identifier, name_length in entries:
        lines.extend([
            f"const struct fsdata_file file_{identifier}[] =",
            "{",
            "    {",
            f"        file_{previous},",
            f"        data_{identifier},",
            f"        data_{identifier} + {name_length},",
            f"        sizeof(data_{identifier}) - {name_length},",
            "        FS_FILE_FLAGS_HEADER_INCLUDED",
            "    }",
            "};",
            "",
        ])

        previous = identifier

    lines.extend([
        f"#define FS_ROOT file_{previous}",
        f"#define FS_NUMFILES {len(entries)}",
        "",
    ])

    return "\n".join(lines)


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    content = generate()

    if argv[1:] == ["--check"]:
        if not OUTPUT_FILE.exists() or OUTPUT_FILE.read_text() != content:
            raise SystemExit("fsdata.inc non aggiornato")
        return

    with tempfile.NamedTemporaryFile(
        "w",
        dir=OUTPUT_DIR,
        delete=False
    ) as temporary:

        temporary.write(content)
        temporary_path = Path(temporary.name)

    temporary_path.replace(OUTPUT_FILE)

    print(
        f"Generated "
        f"{OUTPUT_FILE.relative_to(WEB_DIR.parent)} "
        f"from "
        f"{SOURCE_DIR.relative_to(WEB_DIR.parent)}"
    )


if __name__ == "__main__":
    main()