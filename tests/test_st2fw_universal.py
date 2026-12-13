"""A–G: un solo eseguibile URC01 nativo, con SD e trasmettitore DMX simulati."""
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from package_firmware import DEVICE_CATALOG, CATALOG
from st2fw_format import build_st2fw, crc32, crc32c, load_device_profile, validate_st2fw


def seal_header(data):
    size, = struct.unpack_from('<H', data, 6)
    struct.pack_into('<I', data, size - 4, crc32(data[:size - 4]))
    struct.pack_into('<I', data, len(data) - 4, crc32c(data[:-4]))
    return data


def synthetic(profile):
    vector, commit = 0x400, 0x40
    base = profile['app_start']
    payload = struct.pack('<2I', 0x20017FE0, base + vector + 665) + b'new-device' * 67
    logical = vector + len(payload)
    unit = profile['program_bytes']
    image = bytearray(b'\xff' * ((logical + unit - 1) & -unit))
    struct.pack_into('<4sHH10I', image, 0, b'SDI1', 1, 64, profile['product'], profile['target'],
                     base, vector, len(payload), 0x10000, crc32(payload), 1, commit, 32)
    struct.pack_into('<I', image, 60, crc32(image[:60]))
    struct.pack_into('<4I', image, commit, 0x31434453, crc32(image[:60]), crc32(payload), logical)
    image[vector:logical] = payload
    return bytes(image)


def run():
    studio = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / 'micro/Studio Due'
    urc = studio / 'URC_100'
    release = ROOT / 'Release'
    samples = {
        'adsw100': (release / 'ADSW100.application.bin', CATALOG.read_bytes()),
        'drv-stg4': (studio / 'DRV_STG4/Release/DRV_STG4.application.bin', None),
        'rsh7': (studio / 'RDM_SPLITTER_H7/Release/RDM_SPLITTER_H7.application.bin', None),
    }
    output = release / 'st2fw-v4'
    output.mkdir(exist_ok=True)
    cases = []
    for key, (path, nfc) in samples.items():
        package = build_st2fw(path.read_bytes(), load_device_profile(DEVICE_CATALOG, key), nfc)
        result = validate_st2fw(package)
        assert result.image == path.read_bytes()
        destination = output / f'{key}.st2fw'
        destination.write_bytes(package)
        if key == 'adsw100':
            cases.extend([str(destination), 'DROP'])
        cases.extend([str(destination), 'OK'])

    p = load_device_profile(DEVICE_CATALOG, 'drv-stg4')
    p.update(product=0x54455354, target=7, label='Test G474 256 KiB', block_bytes=113,
             gap_ms=31, wait_ms=8110, flash_bytes=0x40000, app_start=0x08004000, app_limit=0x08038000,
             regions=[[0, 2048, 8, 1, 1], [0x4000, 2048, 104, 1, 2], [0x38000, 2048, 16, 1, 3]])
    package = build_st2fw(synthetic(p), p)
    renamed = build_st2fw(synthetic(p), dict(p, label='Test G474 256 KiB B'))
    assert crc32c(b'123456789') == 0xe3069283
    assert len(renamed) == len(package) and crc32(renamed) != crc32(package)
    with tempfile.TemporaryDirectory(prefix='st2fw-v4-host-') as name:
        tmp = Path(name)
        example = tmp / 'product-unknown-to-uploader.st2fw'
        example.write_bytes(package)
        cases.extend([str(example), 'DROP', str(example), 'OK'])
        for index, (offset, fmt, value, error) in enumerate((
            (4, '<H', 3, 'VERSION'),
            (116, '<H', 0x450, 'MCU'),
            (114, '<H', 99, 'MCU'),
            (120, '<H', 2, 'PROTOCOL'),
            (126, '<H', 481, 'PROTOCOL'),
            (108, '<I', 9, 'CAPABILITY'),
            (96, '<I', 0x09000000, 'LAYOUT'),
            (160, '<I', 0, 'LAYOUT'),
            (8, '<I', 7, 'LAYOUT'),
        )):
            damaged = bytearray(package)
            struct.pack_into(fmt, damaged, offset, value)
            binary = seal_header(damaged)
            try:
                validate_st2fw(binary)
            except ValueError:
                pass
            else:
                raise AssertionError(error)
            path = tmp / f'bad-{index}.st2fw'
            path.write_bytes(binary)
            cases.extend([str(path), error])
        for offset, error in ((-1, 'CONTAINER_CRC'), (-5, 'PADDING'), (140, 'HEADER_CRC')):
            damaged = bytearray(package)
            damaged[offset] ^= 1
            path = tmp / f'crc-{error}.st2fw'
            path.write_bytes(damaged)
            cases.extend([str(path), error])
        exe = tmp / 'st2fw-host'
        (tmp / 'main.h').write_text('#include <stdint.h>\nuint32_t HAL_GetTick(void);\n')
        (tmp / 'stm32h743xx.h').write_bytes((ROOT / 'tests/dmx_boot_registers.h').read_bytes())
        subprocess.run(['cc', '-std=c11', '-g', '-Wall', '-Wextra', '-Werror',
                        '-fsanitize=address,undefined', '-fno-sanitize-recover=all', f'-I{tmp}',
                        f'-I{urc}/Core/Inc', str(ROOT/'tests/st2fw_universal_host.c'),
                        str(ROOT/'Core/Boot/boot_dmx.c'), str(ROOT/'Core/Boot/firmware_transfer.c'),
                        str(ROOT/'Core/Update/update_engine.c'),
                        str(ROOT/'Core/Update/image_validation.c'),
                        *(str(urc/'Core/Src'/item) for item in
                          ('st2fw_parser.c', 'fw_uploader.c', 'st2fw_broadcast_tx.c',
                           'dmx_fw_protocol.c', 'crc32.c')), '-o', str(exe)], check=True)
        subprocess.run([exe, *cases], check=True)


if __name__ == '__main__':
    run()
