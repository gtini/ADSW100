#!/usr/bin/env python3
"""Porting CLI Studio Due RSH7/DRV_STG4 USB CDC per ADSW100; protocollo SDU1 invariato. Dipendenza hardware: python3 -m pip install pyserial."""
import argparse
import binascii
import errno
from pathlib import Path
import struct
import time
from package_firmware import check_vectors, product as adsw_product, target as adsw_target
from st2fw_format import read_st2fw, extract_image, validate_image as validate_canonical_image

MAGIC = b'SDU1'
HEADER = struct.Struct('<4sBBHI')
HELLO, BEGIN, WRITE, END, ABORT, STATUS, REBOOT = range(1, 8)
ACK, INFO, NACK, STATUS_REPLY, UPDATE_OK = range(0x80, 0x85)


def crc(data):
    return binascii.crc32(data) & 0xffffffff


def frame(command, payload=b'', request=1):
    if len(payload) > 1028:
        raise ValueError('Payload frame troppo grande')
    data = HEADER.pack(MAGIC, 1, command, len(payload), request) + payload
    return data + struct.pack('<I', crc(data))


class Client:
    def __init__(self, port, profile=False):
        self.port = port
        self.request = 0
        self.buffer = bytearray()
        self.profile = profile
        self.write_timings = {}
        self.previous_ack_ns = None

    def exchange(self, command, payload=b'', timeout=None):
        self.request += 1
        packet = frame(command, payload, self.request)
        attempts = 3 if command in (BEGIN, WRITE, END) else 1
        if timeout is None:
            timeout = 20 if command in (BEGIN, END) else 2
        for _ in range(attempts):
            write_start = time.perf_counter_ns()
            if self.port.write(packet) != len(packet):
                raise RuntimeError('Scrittura seriale incompleta')
            write_end = time.perf_counter_ns()
            data = self._read_reply(command, time.monotonic() + timeout, write_start, write_end)
            if data is not None:
                return data
        raise TimeoutError('Timeout USB dopo il tentativo SDU1; riaprire la sessione dal bootloader')

    def _read_reply(self, command, deadline, write_start, write_end):
        header_received = None
        while time.monotonic() < deadline:
            while len(self.buffer) >= 12:
                if self.buffer[:4] != MAGIC:
                    del self.buffer[0]
                    continue
                _, version, response, length, request = HEADER.unpack_from(self.buffer)
                if version != 1 or length > 1028:
                    raise RuntimeError('Header risposta incompatibile')
                size = 16 + length
                if len(self.buffer) < size:
                    break
                packet = bytes(self.buffer[:size])
                del self.buffer[:size]
                if crc(packet[:-4]) != struct.unpack_from('<I', packet, size - 4)[0]:
                    raise RuntimeError('CRC risposta errato')
                if request < self.request:
                    continue  # ACK duplicato di una ritrasmissione precedente.
                if request != self.request:
                    raise RuntimeError('Risposta fuori sequenza')
                data = packet[12:-4]
                expected = {HELLO: INFO, STATUS: STATUS_REPLY, END: UPDATE_OK}.get(command, ACK)
                if response == NACK and len(data) == 28:
                    raise RuntimeError('NACK: state/protocol/engine/received/next/platform/hardware=' +
                                       str(struct.unpack('<7I', data)))
                if response != expected or len(data) != (64 if response == INFO else 28):
                    raise RuntimeError('Tipo o dimensione risposta inattesi')
                if self.profile and command == WRITE:
                    ack = time.perf_counter_ns()
                    self.record('Serial write', write_end - write_start)
                    self.record('Write end -> ACK header', (header_received or ack) - write_end)
                    self.record('ACK header -> validated', ack - (header_received or ack))
                    self.record('WRITE round trip', ack - write_start)
                    if self.previous_ack_ns is not None:
                        self.record('ACK -> next WRITE', write_start - self.previous_ack_ns)
                    self.previous_ack_ns = ack
                return data
            self.buffer.extend(self.port.read(12 - len(self.buffer) if len(self.buffer) < 12 else
                                              min(128, 16 + HEADER.unpack_from(self.buffer)[3] - len(self.buffer))))
            if header_received is None and len(self.buffer) >= 12:
                header_received = time.perf_counter_ns()
        return None

    def record(self, label, nanoseconds):
        values = self.write_timings.setdefault(label, [nanoseconds, nanoseconds, 0, 0])
        values[0] = min(values[0], nanoseconds)
        values[1] = max(values[1], nanoseconds)
        values[2] += nanoseconds
        values[3] += 1

    def print_profile(self):
        if self.profile:
            print('WRITE profile host (min / mean / max, ms):')
            for label, (minimum, maximum, total, count) in self.write_timings.items():
                print(f'  {label}: {minimum / 1e6:.3f} / {total / count / 1e6:.3f} / '
                      f'{maximum / 1e6:.3f} (n={count})')


def validate_image(data, info):
    if len(info) != 16 or len(data) < 1024:
        raise ValueError('Info/image incomplete')
    product, target, start, limit, vector, commit, slot, unit, sector, block = info[:10]
    if info[11] != 1:
        raise ValueError('Image format del dispositivo incompatibile')
    descriptor = validate_canonical_image(data)
    if (descriptor.product_id, descriptor.target_id) != (product, target):
        raise ValueError('Product/Target incompatibili')
    if (descriptor.link_address, descriptor.vector_offset, descriptor.commit_offset, descriptor.commit_slot_size) != (start, vector, commit, slot):
        raise ValueError('Layout incompatibile')
    if (product, target, start, limit, vector, commit, slot, unit, sector, block) != expected_geometry():
        raise ValueError('Geometria ADSW100 incompatibile')
    if not descriptor.flags or not descriptor.firmware_version:
        raise ValueError('Versione immagine SDI1 incompatibile')
    size = descriptor.logical_size
    physical = (size + unit - 1) & -unit
    if start % sector or physical > limit - start or len(data) != physical or any(x != 255 for x in data[size:]):
        raise ValueError('Dimensione/padding fisico non canonici')
    check_vectors(data[vector:size], start + vector, 0x24000000, 0x2407FFE0,
                  adsw_target('APP_VECTOR_TABLE_BYTES'))
    for address in range(start, start + physical, sector):
        base = address - address % sector
        if base < start or base + sector > limit:
            raise ValueError('Erase unit invade bootloader/limiti')
    return size


def expected_geometry():
    return (adsw_product(), adsw_target('ADSW_UPDATE_TARGET_ID'),
            *(adsw_target(name) for name in ('APP_START', 'APP_LIMIT', 'APP_VECTOR_OFFSET', 'APP_COMMIT_OFFSET',
                                            'APP_COMMIT_SLOT_SIZE', 'TARGET_FLASH_PROGRAM_UNIT',
                                            'TARGET_FLASH_ERASE_UNIT')), 1024)


def boot_application_serial(boot_serial):
    if not boot_serial or len(boot_serial) != 25 or not boot_serial.startswith('B'):
        return None
    try:
        uid0, uid1_high, uid2 = int(boot_serial[1:9], 16), boot_serial[9:13], int(boot_serial[17:25], 16)
        int(boot_serial[9:17], 16)
    except ValueError:
        return None
    return f'{(uid0 + uid2) & 0xFFFFFFFF:08X}{uid1_high.upper()}'


def load_update_image(path, *, include_boot_minimum=False):
    # Un file non valido viene rifiutato prima di aprire la CDC o richiedere il bootloader.
    path = Path(path)
    minimum = 0
    with path.open('rb') as stream:
        magic = stream.read(4)
    if path.suffix.lower() == '.st2fw' or magic == b'ST2F':
        package = read_st2fw(path)
        plan = package.plan
        if not (plan.transports & 2) or (plan.device, plan.flash_bytes, plan.app_limit) != (
                adsw_target('TARGET_MCU_DEVICE_ID'), 1024 * adsw_target('TARGET_FLASH_KIB'),
                adsw_target('APP_LIMIT')):
            raise ValueError('Profilo del pacchetto incompatibile con USB ADSW100')
        minimum = plan.min_boot
        data = extract_image(package)
    else:
        data = path.read_bytes()
    validate_image(data, (*expected_geometry(), 0, 1, 0, 0, 0, 0))
    return (data, minimum) if include_boot_minimum else data


def is_disconnect(error):
    # pyserial su macOS incorpora errno nel messaggio, senza valorizzare .errno.
    codes = (errno.ENXIO, errno.ENODEV, errno.EIO)
    return (error.errno in codes or
            any(f'[Errno {code}]' in str(error) for code in codes) or
            'device reports readiness to read but returned no data' in str(error))


def reboot(client):
    print('Rebooting device...')
    try:
        client.exchange(REBOOT)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            client.port.read(1)
        print('REBOOT ACK (disconnect not observed within 5 s)')
    except OSError as error:
        if not is_disconnect(error):
            raise
        print('Device disconnected')


def update(client, data, started=None, boot_serial=None, min_boot=0):
    if started is None:
        started = time.monotonic()
    info = struct.unpack('<16I', client.exchange(HELLO))
    reported_serial = 'B' + ''.join(f'{word:08X}' for word in info[12:15])
    if boot_serial is not None and boot_serial.upper() != reported_serial:
        raise ValueError('UID HELLO diverso dalla CDC selezionata')
    if info[10] < min_boot:
        raise ValueError('Versione bootloader inferiore al requisito ST2FW')
    size = validate_image(data, info)  # Tutti i controlli PC precedono BEGIN e qualsiasi erase.
    print('DEVICE_INFO:', ' '.join(f'{x:08X}' for x in info))
    connected = time.monotonic()
    client.exchange(BEGIN, data[:64])
    begun = time.monotonic()
    for offset in range(0, size, 1024):
        block = data[offset:min(offset+1024, size)]
        status = struct.unpack('<7I', client.exchange(WRITE, struct.pack('<I', offset) + block))
        if status[4] != offset + len(block):
            raise RuntimeError('ACK next_offset incompatibile')
        print(f'\r{offset+len(block)}/{size} byte', end='', flush=True)
    transferred = time.monotonic()
    client.exchange(END)
    finalized = time.monotonic()
    print('\nUPDATE_OK: Flash verificata e commit completato')
    # Solo un UPDATE_OK validato consente di accettare la scomparsa della CDC.
    reboot(client)
    finished = time.monotonic()
    print('Commit confermato; verifica applicativa in corso')
    print(f'Image size: {size} bytes ({size / 1024:.1f} KiB, transmitted image)')
    duration = transferred - begun
    print(f'Average transfer rate: {size / 1024 / duration:.1f} KiB/s' if duration > 0
          else 'Average transfer rate: unavailable')
    print('Timing:')
    for label, seconds in [('Connect', connected - started), ('Begin/Erase', begun - connected),
                           ('Transfer', duration), ('Finalize', finalized - transferred),
                           ('Reboot/Disconnect', finished - finalized), ('Total', finished - started)]:
        print(f'  {label + ":":19s} {seconds:.3f} s')
    client.print_profile()




def application_reply(port, request):
    deadline = time.monotonic() + 3
    reply_id = f'@{request}'.encode()
    while time.monotonic() < deadline:
        fields = port.readline().strip().split()
        if fields and fields[0] == reply_id:
            return fields
    raise TimeoutError('Risposta CDC non ricevuta per ' + reply_id.decode())

def enter_sdu1(port, image):
    """Check the application identity before asking its physical service gate for handoff."""
    descriptor = validate_canonical_image(image)
    port.write(b'@1 device.info\n')
    fields = application_reply(port, 1)
    if fields[:2] != [b'@1', b'OK']:
        raise RuntimeError('Identità applicativa CDC non verificata')
    info = dict(field.split(b'=', 1) for field in fields[2:] if b'=' in field)
    if (info.get(b'protocol_major') != b'1' or
            info.get(b'product_id') != f'{descriptor.product_id:08X}'.encode() or
            info.get(b'target_id') != f'{descriptor.target_id:08X}'.encode()):
        raise RuntimeError('Applicazione USB incompatibile con Product/Target del BIN')
    port.write(b'@2 update.status\n')
    status = application_reply(port, 2)
    if status[:2] != [b'@2', b'OK'] or not {b'ready=1', b'interlock=1', b'marker=1', b'transport=SDU1'} <= set(status[2:]):
        raise RuntimeError('Tenere premuto l’encoder e attendere la disponibilità del dispositivo')
    port.write(f'@3 update.enter version={descriptor.firmware_version:08X}\n'.encode())
    response = application_reply(port, 3)
    if response != [b'@3', b'OK', b'state=queued', b'transport=SDU1']:
        raise RuntimeError('Ingresso SDU1 rifiutato: ' + repr(b' '.join(response)))



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port')
    parser.add_argument('--image', type=Path, help='BIN application finalizzato oppure container .st2fw')
    parser.add_argument('--info', action='store_true')
    parser.add_argument('--profile', action='store_true', help='Min/media/max tempi WRITE lato host')
    parser.add_argument('--list', action='store_true')
    parser.add_argument('--enter-bootloader', action='store_true')
    parser.add_argument('--app-port')
    args = parser.parse_args()
    started = time.monotonic()
    if not args.list and not args.info and args.image is None:
        parser.error('Specificare --info, --list oppure --image')
    data, min_boot = None, 0
    if args.image is not None and not args.info and not args.list:
        data, min_boot = load_update_image(args.image, include_boot_minimum=True)
    import serial
    from serial.tools import list_ports
    if args.list:
        for port in list_ports.comports():
            print(port.device, port.vid, port.pid, port.serial_number, port.product)
        return
    app_serial = None
    if args.enter_bootloader:
        if not args.app_port or data is None or args.port:
            parser.error('--enter-bootloader richiede --app-port e --image, senza --port')
        apps = [p for p in list_ports.comports() if p.device == args.app_port]
        if len(apps) != 1 or not apps[0].serial_number or len(apps[0].serial_number) != 12:
            parser.error('Seriale USB applicativo non disponibile')
        app_serial = apps[0].serial_number.upper()
        with serial.Serial(args.app_port, 115200, timeout=1, write_timeout=3) as app:
            enter_sdu1(app, data)
            time.sleep(1.2)  # DTR resta attivo durante l'invio della risposta finale.
        print('Rilasciare l’encoder quando appare la porta ADSW100 Bootloader.')
    deadline = time.monotonic() + 10
    boot_serial = None
    while not args.port or boot_serial is None:
        ports = [p for p in list_ports.comports() if p.vid == 0x0483 and p.pid == 0x5740 and
                 boot_application_serial(p.serial_number) is not None and
                 (app_serial is None or boot_application_serial(p.serial_number) == app_serial) and
                 (args.port is None or p.device == args.port)]
        if len(ports) > 1:
            parser.error('Più bootloader presenti: selezionare --port')
        if ports:
            args.port, boot_serial = ports[0].device, ports[0].serial_number
            break
        if time.monotonic() >= deadline:
            raise RuntimeError('CDC bootloader non trovata; usare --list/--port')
        time.sleep(.1)
    with serial.Serial(args.port, 115200, timeout=.1, write_timeout=5) as port:
        client = Client(port, profile=args.profile)
        if args.info:
            print('DEVICE_INFO:', struct.unpack('<16I', client.exchange(HELLO)))
            print('STATUS:', struct.unpack('<7I', client.exchange(STATUS)))
        else:
            update(client, data, started, boot_serial, min_boot)
    if data is not None:
        app_serial = boot_application_serial(boot_serial)
        descriptor = validate_canonical_image(data)
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            ports = [p for p in list_ports.comports() if p.serial_number and p.serial_number.upper() == app_serial]
            if len(ports) > 1:
                raise RuntimeError('Seriale USB applicativo ambiguo')
            if ports:
                with serial.Serial(ports[0].device, 115200, timeout=.25, write_timeout=3) as app:
                    app.write(b'@1 device.info\n')
                    reply = application_reply(app, 1)
                    if reply[:2] != [b'@1', b'OK'] or not {
                        f'product_id={descriptor.product_id:08X}'.encode(),
                        f'target_id={descriptor.target_id:08X}'.encode(),
                        f'app_version_id={descriptor.firmware_version:08X}'.encode(),
                    } <= set(reply[2:]):
                        raise RuntimeError('Identità o versione applicazione riavviata incompatibili')
                    print(f'Applicazione verificata via CDC: versione {descriptor.firmware_version:08X}')
                    return
            time.sleep(.1)
        raise TimeoutError('Commit Flash confermato; applicazione CDC non ricomparsa')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, RuntimeError, TimeoutError, OSError) as error:
        raise SystemExit(str(error))
