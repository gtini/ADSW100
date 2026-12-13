#!/usr/bin/env python3
"""Genera SDI1/SDC1, ST2FW v4 e HEX di fabbrica dagli ELF separati ADSW100."""

import argparse
import re
import struct
import subprocess
import tempfile
from pathlib import Path

from st2fw_format import SDI1_FLAG_VERSION_MMmmpp, build_st2fw, crc32, load_device_profile

ROOT = Path(__file__).resolve().parents[1]
TARGET_HEADER = ROOT / 'Core/Boot/target_config.h'
DEVICE_CATALOG = ROOT / 'protocol/update/device_catalog.json'
CATALOG = ROOT / 'protocol/nfc/json/17FA_0060_00000001.json'


def constant(header, name):
    match = re.search(
        rf'^#define[ \t]+{name}[ \t]+(0x[0-9A-Fa-f]+|[0-9]+)[uUlL]*[ \t]*$',
        header.read_text(), re.M,
    )
    if not match:
        raise ValueError(f'{header.name}: costante {name} mancante')
    return int(match[1], 0)


def target(name):
    return constant(TARGET_HEADER, name)


def product():
    return constant(ROOT / 'Core/Inc/update_identity.h', 'ADSW_UPLOADER_PRODUCT_ID')


def version():
    header = ROOT / 'Core/Inc/defs.h'
    major, minor, patch = (constant(header, 'FW_VERSION_' + part)
                           for part in ('MAJOR', 'MINOR', 'PATCH'))
    if max(major, minor, patch) > 255 or not (major or minor or patch):
        raise ValueError('Versione firmware fuori formato MMmmpp')
    return major << 16 | minor << 8 | patch


def check_vectors(payload, base, ram_base, max_msp, vector_bytes=0):
    if len(payload) < max(8, vector_bytes + 2):
        raise ValueError('Vettori incompleti')
    msp, reset = struct.unpack_from('<2I', payload)
    if not ram_base < msp <= max_msp or msp % 8:
        raise ValueError(f'MSP fuori limite: {msp:#x}')
    if not reset & 1 or not base + vector_bytes <= reset - 1 < base + len(payload) - 1:
        raise ValueError(f'Vettore reset non valido: {reset:#x}')


def flash_binary(elf, binary, objcopy, objdump, vector, start, limit):
    """Controlla gli indirizzi di carico ELF prima che objcopy li rimuova."""
    table = subprocess.check_output([objdump, '-h', elf], text=True).splitlines()
    regions = []
    for row, flags in zip(table, table[1:]):
        section = re.match(r'^\s*\d+\s+(\S+)\s+([0-9a-fA-F]+)\s+\S+\s+([0-9a-fA-F]+)\s', row)
        if section and 'LOAD' in flags.strip().split(', '):
            name, size, address = section.groups()
            if int(size, 16):
                regions.append((int(address, 16), int(size, 16), name))
    regions.sort()
    if not regions or regions[0][0] != start or regions[0][2] != vector:
        raise ValueError(f'{elf.name}: {vector} atteso a {start:#010x}')
    end = start
    for address, size, name in regions:
        if address < end or address + size > limit:
            raise ValueError(f'{elf.name}: sezione {name} sovrapposta o fuori partizione')
        end = address + size
    subprocess.run([objcopy, '--gap-fill', '0xFF', '-O', 'binary', elf, binary], check=True)
    data = binary.read_bytes()
    if len(data) != end - start:
        raise ValueError(f'{elf.name}: dimensione BIN diversa dall’intervallo ELF')
    return data


def application_image(payload):
    start, limit, vector = (target(n) for n in ('APP_START', 'APP_LIMIT', 'APP_VECTOR_OFFSET'))
    commit, slot, unit = (target(n) for n in
                          ('APP_COMMIT_OFFSET', 'APP_COMMIT_SLOT_SIZE', 'TARGET_FLASH_PROGRAM_UNIT'))
    check_vectors(payload, start + vector, 0x24000000, 0x2407FFE0, target('APP_VECTOR_TABLE_BYTES'))
    logical = vector + len(payload)
    physical = (logical + unit - 1) & -unit
    if physical > limit - start:
        raise ValueError('Applicazione fuori partizione')
    image = bytearray(b'\xff' * physical)
    payload_crc = crc32(payload)
    struct.pack_into(
        '<4sHH10I', image, 0, b'SDI1', 1, 64, product(), target('ADSW_UPDATE_TARGET_ID'),
        start, vector, len(payload), version(), payload_crc, SDI1_FLAG_VERSION_MMmmpp, commit, slot,
    )
    descriptor_crc = crc32(image[:60])
    struct.pack_into('<I', image, 60, descriptor_crc)
    struct.pack_into('<4s3I', image, commit, b'SDC1', descriptor_crc, payload_crc, logical)
    image[vector:logical] = payload
    return bytes(image)


def hex_record(address, kind, data):
    record = bytes((len(data), address >> 8, address & 255, kind)) + data
    return ':' + (record + bytes((-sum(record) & 255,))).hex().upper()


def write_hex(path, regions):
    with path.open('w') as stream:
        for start, data in regions:
            high = None
            for offset in range(0, len(data), 16):
                address = start + offset
                if address >> 16 != high:
                    high = address >> 16
                    stream.write(hex_record(0, 4, struct.pack('>H', high)) + '\n')
                stream.write(hex_record(address & 65535, 0, data[offset:offset + 16]) + '\n')
        stream.write(hex_record(0, 1, b'') + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-dir', type=Path, default=ROOT / 'Release')
    parser.add_argument('--objcopy', default='arm-none-eabi-objcopy')
    parser.add_argument('--objdump', default='arm-none-eabi-objdump')
    args = parser.parse_args()
    output = args.build_dir
    start, limit, unit = (target(n) for n in ('BOOT_START', 'BOOT_LIMIT', 'TARGET_FLASH_PROGRAM_UNIT'))
    app_start, app_limit, vector = (target(n) for n in ('APP_START', 'APP_LIMIT', 'APP_VECTOR_OFFSET'))
    if not start < limit <= app_start < app_start + vector < app_limit:
        raise ValueError('Partizioni boot e app incoerenti')
    with tempfile.TemporaryDirectory(prefix='.package-', dir=output) as name:
        staging = Path(name)
        boot = flash_binary(output / '.boot/ADSW100.boot.elf', staging / 'boot.bin',
                            args.objcopy, args.objdump, '.vectors', start, limit)
        check_vectors(boot, start, 0x20000000, 0x2001FFE0)
        boot += b'\xff' * (-len(boot) % unit)
        if start + len(boot) > limit:
            raise ValueError('Boot fuori settore')
        payload = flash_binary(output / 'ADSW100.elf', staging / 'payload.bin',
                               args.objcopy, args.objdump, '.isr_vector', app_start + vector, app_limit)
        image = application_image(payload)
        profile = load_device_profile(DEVICE_CATALOG, 'adsw100')
        if (profile['app_limit'] != app_limit or profile['program_bytes'] != unit or
                profile['device'] != target('TARGET_MCU_DEVICE_ID') or
                profile['flash_bytes'] != 1024 * target('TARGET_FLASH_KIB') or
                profile['min_boot'] != target('ADSW_BOOT_VERSION')):
            raise ValueError('Profilo ADSW100 incoerente con il linker')
        package = build_st2fw(image, profile, CATALOG.read_bytes())
        app = (app_start, image)
        (staging / 'ADSW100.application.bin').write_bytes(image)
        (staging / 'ADSW100.st2fw').write_bytes(package)
        write_hex(staging / 'ADSW100.boot.hex', [(start, boot)])
        write_hex(staging / 'ADSW100.application.hex', [app])
        write_hex(staging / 'ADSW100.factory.hex', [(start, boot), app])

        # Pubblica il file di fabbrica per ultimo, a file completi e validati.
        for artifact in ('ADSW100.application.bin', 'ADSW100.st2fw', 'ADSW100.boot.hex',
                         'ADSW100.application.hex', 'ADSW100.factory.hex'):
            (staging / artifact).replace(output / artifact)
    print(f'ADSW100 boot {len(boot)} B, app {len(image)} B, ST2FW {len(package)} B, versione {version():08X}')


if __name__ == '__main__':
    main()
