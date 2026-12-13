#!/usr/bin/env python3
"""Genera un pacchetto ST2FW con profilo Device Catalog selezionato esplicitamente."""
import argparse
from pathlib import Path
import tempfile

from package_firmware import DEVICE_CATALOG
from st2fw_format import build_st2fw, load_device_profile, validate_image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--profile', required=True)
    parser.add_argument('--device-catalog', type=Path, default=DEVICE_CATALOG)
    parser.add_argument('--version', required=True, help='Versione MMmmpp in esadecimale')
    parser.add_argument('--nfc', type=Path)
    args = parser.parse_args()
    image = args.image.read_bytes()
    if validate_image(image).firmware_version != int(args.version, 16):
        parser.error('La versione richiesta deve coincidere con quella del descriptor SDI1')
    profile = load_device_profile(args.device_catalog, args.profile)
    package = build_st2fw(image, profile, args.nfc.read_bytes() if args.nfc else None)
    if args.image.resolve() == args.output.resolve() or args.output.suffix.lower() != '.st2fw':
        parser.error('Specificare un file di destinazione .st2fw distinto dal BIN')
    with tempfile.NamedTemporaryFile(dir=args.output.parent, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(package)
    try:
        temporary.replace(args.output)
    finally:
        temporary.unlink(missing_ok=True)
    print(f'{args.output}: {len(package)} byte')


if __name__ == '__main__':
    main()
