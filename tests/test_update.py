"""Compila il motore boot con NOR simulata e verifica il pacchetto della build ARM."""
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT))
from package_firmware import application_image, CATALOG, DEVICE_CATALOG, target, version
from st2fw_format import build_st2fw, extract_image, load_device_profile, validate_st2fw
from usb_update import boot_application_serial, load_update_image
from WebUI.generate_fsdata import source_files


def intel_hex(path):
    memory = {}
    high = 0
    eof = False
    for line in path.read_text().splitlines():
        assert line.startswith(':') and not eof
        row = bytes.fromhex(line[1:])
        count, address, kind = struct.unpack_from('>BHB', row)
        assert count + 5 == len(row) and sum(row) & 255 == 0
        data = row[4:-1]
        if kind == 4:
            assert count == 2 and address == 0
            high = int.from_bytes(data, 'big') << 16
        elif kind == 0:
            for i, value in enumerate(data):
                location = high + address + i
                assert location not in memory
                memory[location] = value
        else:
            assert kind == 1 and count == address == 0
            eof = True
    assert eof
    return memory


def run():
    build = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'Release'
    package = build / 'ADSW100.st2fw'
    assert load_update_image(package) == (build / 'ADSW100.application.bin').read_bytes()
    assert load_update_image(build / 'ADSW100.application.bin') == load_update_image(package)
    assert struct.unpack_from('<I', load_update_image(package), 28)[0] == version()
    assert boot_application_serial('B1020304060708090A0B0C0D0') == 'B0D0F1106070'
    boot = (build / '.boot/ADSW100.boot.bin').read_bytes()
    boot += b'\xff' * (-len(boot) % target('TARGET_FLASH_PROGRAM_UNIT'))
    boot_start, app_start = target('BOOT_START'), target('APP_START')
    app = (build / 'ADSW100.application.bin').read_bytes()
    assert boot_start + len(boot) <= target('BOOT_LIMIT') <= app_start
    assert app_start + len(app) <= target('APP_LIMIT')
    payload = app[target('APP_VECTOR_OFFSET'):]
    for asset in source_files():
        assert asset.read_bytes() in payload, f'Asset Web assente o obsoleto: {asset.name}'
    expected_boot = dict(enumerate(boot, boot_start))
    expected_app = dict(enumerate(app, app_start))
    assert intel_hex(build / 'ADSW100.boot.hex') == expected_boot
    assert intel_hex(build / 'ADSW100.application.hex') == expected_app
    assert intel_hex(build / 'ADSW100.factory.hex') == {**expected_boot, **expected_app}

    with tempfile.TemporaryDirectory(prefix='adsw-update-') as name:
        tmp = Path(name)
        (tmp / 'stm32h743xx.h').write_bytes((ROOT / 'tests/dmx_boot_registers.h').read_bytes())
        # Secondo settore quasi vuoto, collauda erase multiplo senza duplicare migliaia di fault.
        vector = target('APP_START') + target('APP_VECTOR_OFFSET')
        vector_bytes = target('APP_VECTOR_TABLE_BYTES')
        payload = struct.pack('<2I', 0x2407FFE0, vector + vector_bytes + 1)
        payload += b'\x00' * (vector_bytes - len(payload) + 99) + b'\xff' * 130221
        small = application_image(payload)
        st2fw = build_st2fw(small, load_device_profile(DEVICE_CATALOG, 'adsw100'), CATALOG.read_bytes())
        assert extract_image(validate_st2fw(st2fw)) == small
        validate_st2fw(st2fw)
        small_bin = tmp / 'faults.bin'
        small_bin.write_bytes(small)
        exe = tmp / 'boot'
        subprocess.run(
            [os.environ.get('CC', 'cc'), '-std=c11', '-g', '-Wall', '-Wextra', '-Werror',
             '-fsanitize=address,undefined', '-fno-sanitize-recover=all',
             f'-I{tmp}', '-ICore/Boot', '-ICore/Update', '-ICore/Inc',
             'tests/update_host.c', 'Core/Boot/boot_usb_protocol.c', 'Core/Boot/firmware_transfer.c',
             'Core/Boot/boot_dmx.c',
             'Core/Update/update_engine.c', 'Core/Update/image_validation.c', 'Core/Update/crc32.c',
             'Core/Update/dmx_fw_protocol.c', '-o', str(exe)], cwd=ROOT, check=True,
        )
        subprocess.run([exe, small_bin, build / 'ADSW100.application.bin'], check=True)
    print('ST2FW v4, SDI1/SDC1, catalogo NFC e geometria host USB: PASS')


if __name__ == '__main__':
    run()
