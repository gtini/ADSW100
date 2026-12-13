"""Container ST2F v4 e immagine SDI1: API host riutilizzabile, senza dipendenze esterne."""
from dataclasses import dataclass
from pathlib import Path
import binascii
import os
import json
import struct

MAGIC = b'ST2F'
CONTAINER_VERSION = 4
HEADER_SIZE = 144  # Prefisso fisso, seguito dalla mappa e dal CRC header.
MAX_REGIONS = 16
MAX_HEADER_SIZE = HEADER_SIZE + 16 * MAX_REGIONS + 4
MAX_FILE_SIZE = MAX_HEADER_SIZE + 0x200000 + 65536 + 4
FIRMWARE_MODEL_SIZE = 32
DESCRIPTOR_SIZE = 64
SDI1_FLAG_VERSION_MMmmpp = 1 << 0
UINT32_MAX = 0xffffffff


def crc32(data):
    """CRC-32/ISO-HDLC, check('123456789') = CBF43926."""
    return binascii.crc32(data) & UINT32_MAX


def _crc32c_table():
    table = []
    for byte in range(256):
        value = byte
        for _ in range(8):
            value = (value >> 1) ^ (0x82f63b78 if value & 1 else 0)
        table.append(value)
    return tuple(table)


_CRC32C_TABLE = _crc32c_table()


def crc32c(data):
    """CRC-32C/Castagnoli, check('123456789') = E3069283."""
    value = UINT32_MAX
    for byte in data:
        value = (value >> 8) ^ _CRC32C_TABLE[(value ^ byte) & 255]
    return value ^ UINT32_MAX


def _ff(data, label):
    if any(value != 0xff for value in data):
        raise ValueError(label + ': richiesti byte 0xFF')


def _end(offset, size, limit, label):
    # Python non trabocca, ma gli offset serializzati e gli indirizzi firmware sono uint32.
    if offset > limit or size > limit - offset:
        raise ValueError(label + ': limiti/overflow')
    return offset + size


@dataclass(frozen=True)
class ImageDescriptor:
    product_id: int
    target_id: int
    link_address: int
    vector_offset: int
    payload_size: int
    firmware_version: int
    payload_crc: int
    flags: int
    commit_offset: int
    commit_slot_size: int
    descriptor_crc: int

    @property
    def logical_size(self):
        return self.vector_offset + self.payload_size


@dataclass(frozen=True)
class TargetPlan:
    flash_base: int
    flash_bytes: int
    app_start: int
    app_limit: int
    logical_size: int
    min_boot: int
    capabilities: int
    vendor: int
    family: int
    device: int
    program_bytes: int
    protocol: int
    protocol_version: int
    transports: int
    block_bytes: int
    gap_ms: int
    wait_ms: int
    bank_mask: int
    regions: tuple


@dataclass(frozen=True)
class Container:
    version: int
    header_size: int
    image_size: int
    flags: int
    image_crc: int
    header_crc: int
    firmware_model: str
    image: bytes
    descriptor: ImageDescriptor
    manufacturer_id: int
    model_id: int
    schema_revision: int
    catalog_offset: int
    catalog_length: int
    catalog_crc32: int
    catalog: bytes
    plan: TargetPlan


def read_image_descriptor(image):
    """Legge SDI1 e ne verifica formato, reserved e CRC; non valida ancora il payload."""
    if len(image) < DESCRIPTOR_SIZE:
        raise ValueError('Descriptor troncato')
    magic, version, size = struct.unpack_from('<4sHH', image)
    if magic != b'SDI1':
        raise ValueError('Descriptor magic errata')
    if version != 1 or size != DESCRIPTOR_SIZE:
        raise ValueError('Descriptor version/size incompatibili')
    values = struct.unpack_from('<10I', image, 8)
    stored_crc = struct.unpack_from('<I', image, 60)[0]
    if crc32(image[:60]) != stored_crc:
        raise ValueError('Descriptor CRC errato')
    if values[7] & ~SDI1_FLAG_VERSION_MMmmpp or (values[7] and values[5] > 0xFFFFFF):
        raise ValueError('Descriptor flags o codifica versione incompatibili')
    _ff(image[48:60], 'Descriptor reserved')
    return ImageDescriptor(*values, stored_crc)


def validate_image(image):
    """Valida immagine finalizzata; geometria Flash e intervalli RAM spettano al target."""
    d = read_image_descriptor(image)
    if len(image) > UINT32_MAX:
        raise ValueError('Image size fuori uint32')
    if d.vector_offset < DESCRIPTOR_SIZE or d.payload_size < 8:
        raise ValueError('Vector/payload layout incoerente')
    size = _end(d.vector_offset, d.payload_size, len(image), 'Payload')
    _end(d.link_address, len(image), UINT32_MAX, 'Image address')
    if d.commit_offset < DESCRIPTOR_SIZE or d.commit_slot_size < 16:
        raise ValueError('Commit layout incoerente')
    _end(d.commit_offset, d.commit_slot_size, d.vector_offset, 'Commit slot')
    expected = struct.pack('<4I', 0x31434453, d.descriptor_crc, d.payload_crc, size)
    if image[d.commit_offset:d.commit_offset + 16] != expected:
        raise ValueError('Commit non valido')
    _ff(image[DESCRIPTOR_SIZE:d.commit_offset], 'Padding prima del commit')
    _ff(image[d.commit_offset + 16:d.vector_offset], 'Padding commit/vector')
    _ff(image[size:], 'Padding fisico finale')
    if crc32(image[d.vector_offset:size]) != d.payload_crc:
        raise ValueError('Payload CRC errato')
    msp, reset = struct.unpack_from('<2I', image, d.vector_offset)
    if msp == 0 or msp % 8 or not reset & 1 or not (
            d.link_address + d.vector_offset <= (reset & ~1) < d.link_address + size):
        raise ValueError('Vector table incoerente')
    return d


def encode_firmware_model(model):
    """Campo obbligatorio UTF-8, senza troncamento né NUL nel testo."""
    if not isinstance(model, str) or not model or '\x00' in model:
        raise ValueError('Firmware model obbligatorio, non vuoto e senza NUL')
    try:
        encoded = model.encode('utf-8', errors='strict')
    except UnicodeEncodeError as error:
        raise ValueError('Firmware model UTF-8 invalido') from error
    if len(encoded) > FIRMWARE_MODEL_SIZE - 1:
        raise ValueError('Firmware model: massimo 31 byte UTF-8, senza troncamento')
    return encoded + bytes(FIRMWARE_MODEL_SIZE - len(encoded))


def decode_firmware_model(field):
    """Termine NUL obbligatorio e tutti i byte successivi azzerati."""
    if len(field) != FIRMWARE_MODEL_SIZE:
        raise ValueError('Firmware model: dimensione invalida')
    end = field.find(b'\x00')
    if end <= 0 or any(field[end:]):
        raise ValueError('Firmware model: vuoto, terminatore o padding invalidi')
    try:
        return field[:end].decode('utf-8', errors='strict')
    except UnicodeDecodeError as error:
        raise ValueError('Firmware model UTF-8 invalido') from error


def load_device_profile(path, key):
    catalog = json.loads(Path(path).read_text())
    if catalog['schema'] != 1:
        raise ValueError('Schema Device Catalog non supportato')
    device = catalog['devices'][key]
    return {**device, **catalog['mcus'][device['mcu']]}


def _target_plan(data, header_size, image_size):
    base, flash, app, limit, logical, minimum_boot, caps = struct.unpack_from('<7I', data, 84)
    vendor, family, device, unit, protocol, protocol_version, transports, block, gap, wait, count, reserved = (
        struct.unpack_from('<12H', data, 112))
    bank_mask, extra = struct.unpack_from('<2I', data, 136)
    if base != 0x08000000 or vendor != 1:
        raise ValueError('Famiglia MCU non supportata')
    if (family, device, flash, unit) == (1, 0x450, 0x200000, 32):
        bank_bytes, erase_bytes = 0x100000, 0x20000
    elif (family, device, flash, unit) == (2, 0x469, 0x80000, 8):
        bank_bytes, erase_bytes = 0x40000, 0x800
    elif (family, device, flash, unit) == (2, 0x469, 0x40000, 8):
        bank_bytes, erase_bytes = flash, 0x800
    else:
        raise ValueError('Famiglia/Device ID/capacità MCU non supportati')
    if (protocol, protocol_version) != (1, 1) or not transports or transports & ~7:
        raise ValueError('Protocollo o trasporto non supportato')
    if caps != 1 or not minimum_boot or reserved or extra:
        raise ValueError('Capability o estensione non supportata')
    if transports & 1:
        if not (1 <= block <= 480 and 20 <= gap <= 1000 and 7000 <= wait <= 25000):
            raise ValueError('Parametri DMX incompatibili')
    elif block or gap or wait:
        raise ValueError('Parametri DMX senza trasporto DMX')
    if (not 2 <= count <= MAX_REGIONS or header_size != HEADER_SIZE + 16 * count + 4 or
            not base < app < limit <= base + flash or logical < 72 or
            image_size != (logical + unit - 1) // unit * unit or image_size > limit - app):
        raise ValueError('Layout immagine/Flash incoerente')
    cursor, app_covered, actual_mask = 0, app, 0
    regions = []
    for i in range(count):
        row = struct.unpack_from('<IIIHH', data, HEADER_SIZE + 16 * i)
        offset, erase, units, bank, kind = row
        last = offset + erase * units
        if (offset != cursor or erase != erase_bytes or offset % erase or not units or
                last > flash or bank != 1 + offset // bank_bytes or
                last > bank * bank_bytes or kind not in (1, 2, 3) or (offset == 0 and kind != 1)):
            raise ValueError('Unità erase, bank o regioni Flash incoerenti')
        if kind == 2:
            if base + offset != app_covered or base + last > limit:
                raise ValueError('Regione applicativa incoerente')
            app_covered = base + last
            actual_mask |= 1 << (bank - 1)
        elif base + offset < limit and base + last > app:
            raise ValueError('Regione protetta sovrapposta all’applicazione')
        regions.append(row)
        cursor = last
    if cursor != flash or app_covered != limit or bank_mask != actual_mask:
        raise ValueError('Mappa Flash o bank applicative incomplete')
    return TargetPlan(base, flash, app, limit, logical, minimum_boot, caps, vendor, family,
                      device, unit, protocol, protocol_version, transports, block, gap, wait,
                      bank_mask, tuple(regions))


def _read_header(data, file_size):
    if len(data) < HEADER_SIZE:
        raise ValueError('Header troncato')
    magic, version, size = struct.unpack_from('<4sHH', data)
    if (magic, version) != (MAGIC, CONTAINER_VERSION):
        raise ValueError('Formato/versione ST2FW non supportati')
    if not HEADER_SIZE + 4 <= size <= MAX_HEADER_SIZE or len(data) < size or file_size > MAX_FILE_SIZE:
        raise ValueError('Dimensione header/contenitore invalida')
    product, target, fw_version, offset, length, image_crc, cat_offset, cat_length, cat_crc = struct.unpack_from('<9I', data, 8)
    manufacturer, model, revision = struct.unpack_from('<HHI', data, 44)
    if not (product and target and fw_version and 0 < manufacturer < 65535):
        raise ValueError('Identità pacchetto invalida')
    header_crc, = struct.unpack_from('<I', data, size - 4)
    if crc32(data[:size - 4]) != header_crc:
        raise ValueError('Header CRC errato')
    if offset != size or length < DESCRIPTOR_SIZE:
        raise ValueError('Image offset/size invalidi')
    end = _end(offset, length, file_size - 4, 'Image')
    if cat_length:
        if cat_length > 65536 or cat_offset != end or not revision:
            raise ValueError('Catalog offset/size/identity invalidi')
        end = _end(cat_offset, cat_length, file_size - 4, 'Catalog')
    elif cat_offset or cat_crc or revision:
        raise ValueError('Catalog assente: campi richiesti a zero')
    if end != file_size - 4:
        raise ValueError('Dimensione contenitore incoerente')
    plan = _target_plan(data, size, length)
    if plan.transports & 1 and target > 255:
        raise ValueError('Target fuori range del protocollo DMX')
    return dict(version=version, header_size=size, image_size=length, flags=0,
        image_crc=image_crc, header_crc=header_crc, firmware_model=decode_firmware_model(data[52:84]),
        manufacturer_id=manufacturer, model_id=model, schema_revision=revision, plan=plan,
        catalog_offset=cat_offset, catalog_length=cat_length, catalog_crc32=cat_crc), (product, target, fw_version)


def _check_image_plan(image, descriptor, plan):
    if (descriptor.link_address != plan.app_start or descriptor.logical_size != plan.logical_size or
            descriptor.commit_offset % plan.program_bytes or
            descriptor.commit_slot_size % plan.program_bytes or descriptor.commit_slot_size > 32 or
            descriptor.vector_offset % 1024):
        raise ValueError('Descriptor incoerente con piano Flash')
    msp, reset = struct.unpack_from('<2I', image, descriptor.vector_offset)
    ram = ((0x20000000, 0x20018000),) if plan.family == 2 else (
        (0x20000000, 0x20020000), (0x24000000, 0x24080000),
        (0x30000000, 0x30048000), (0x38000000, 0x38010000))
    if not any(start < msp <= limit for start, limit in ram) or (reset & ~1) + 2 > plan.app_start + plan.logical_size:
        raise ValueError('Vettori incompatibili con il target')


def validate_st2fw(data):
    fields, identity = _read_header(data, len(data))
    offset = fields['header_size']
    image = bytes(data[offset:offset + fields['image_size']])
    if crc32(image) != fields['image_crc']:
        raise ValueError('Image CRC errato')
    descriptor = validate_image(image)
    if identity != (descriptor.product_id, descriptor.target_id, descriptor.firmware_version):
        raise ValueError('Container/descriptor identity incoerenti')
    _check_image_plan(image, descriptor, fields['plan'])
    catalog = bytes(data[fields['catalog_offset']:-4]) if fields['catalog_length'] else b''
    if catalog and crc32(catalog) != fields['catalog_crc32']:
        raise ValueError('Catalog CRC errato')
    if crc32c(memoryview(data)[:-4]) != struct.unpack_from('<I', data, len(data) - 4)[0]:
        raise ValueError('Container CRC errato')
    return Container(**fields, image=image, descriptor=descriptor, catalog=catalog)


def read_st2fw(path):
    with Path(path).open('rb') as source:
        header = source.read(MAX_HEADER_SIZE)
        _read_header(header, os.fstat(source.fileno()).st_size)
        return validate_st2fw(header + source.read(MAX_FILE_SIZE + 1 - len(header)))


def extract_image(container):
    """Solo BIN fisico: nessun byte JSON/header viene inviato al bootloader."""
    return container.image


def validate_catalog(data):
    """Controlli strutturali JSON selezionato dall'utente; nessun confronto BIN,
    versione FW o digest. Identita'/revisione sono responsabilita' dell'autore.
    Il Builder preserva i byte originali, inclusi whitespace ed etichette.
    """
    if not isinstance(data, bytes) or not 1 <= len(data) <= 65536:
        raise ValueError('Catalog size invalida')
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('Catalog: chiave duplicata')
            result[key] = value
        return result
    def integer(value, low, high):
        if type(value) is not int or not low <= value <= high:
            raise ValueError('Catalog: intero/range invalido')
        return value
    def label(value):
        if not isinstance(value, str) or not 1 <= len(value) <= 63 or any(not 32 <= ord(c) <= 126 for c in value):
            raise ValueError('Catalog: etichetta invalida')
    try:
        model = json.loads(data.decode('utf-8'), object_pairs_hook=pairs,
                           parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Catalog numero non valido')))
        if type(model) is dict and type(model.get('format')) is int and model['format'] == 2:
            validate_profiles(model, integer)
            return model
        if type(model) is not dict or set(model) != {'format','manufacturer','model','revision','category','name','parameter_count','parameters'}:
            raise ValueError('Catalog: campi root invalidi')
        integer(model['format'], 1, 1)
        manufacturer = integer(model['manufacturer'], 1, 65534)
        integer(model['model'], 0, 65535)
        integer(model['revision'], 1, UINT32_MAX)
        integer(model['category'], 0, 65535)
        label(model['name'])
        parameters = model['parameters']
        count = integer(model['parameter_count'], 1, 64)
        if type(parameters) is not list or len(parameters) != count:
            raise ValueError('Catalog: numero parametri invalido')
        keys, instances = set(), 0
        widths = {1:1,2:2,3:4,4:1,5:2,6:4,7:1,9:4,10:5,11:8}
        for p in parameters:
            if type(p) is not dict or set(p) - {'rdm_unit','rdm_prefix'} != {'manufacturer','pid','type','selector','access','unit','selectors','minimum','maximum','default','choices','semantic','binding','label'}:
                raise ValueError('Catalog: campi parametro invalidi')
            if ('rdm_unit' in p) != ('rdm_prefix' in p):
                raise ValueError('Catalog: metadati RDM incompleti')
            if 'rdm_unit' in p:
                integer(p['rdm_unit'], 0, 255)
                integer(p['rdm_prefix'], 0, 255)
            man = integer(p['manufacturer'], 0, 65534)
            pid = integer(p['pid'], 1, 0xFFDF)
            if man != (0 if pid < 0x8000 else manufacturer) or (man,pid) in keys:
                raise ValueError('Catalog: namespace/PID duplicato')
            keys.add((man,pid))
            typ = integer(p['type'], 1, 11)
            selector = integer(p['selector'], 0, 2)
            integer(p['access'], 0, 1)
            integer(p['unit'], 0, 4)
            sels = p['selectors']
            if type(sels) is not list or not 1 <= len(sels) <= 16:
                raise ValueError('Catalog: selettori invalidi')
            for value in sels:
                integer(value, 0, (0,255,UINT32_MAX)[selector])
            if len(set(sels)) != len(sels) or (not selector and sels != [0]):
                raise ValueError('Catalog: selettore duplicato')
            instances += len(sels)
            if instances > 64:
                raise ValueError('Catalog: troppe istanze')
            low = integer(p['minimum'], -(1<<63), (1<<63)-1)
            high = integer(p['maximum'], low, (1<<63)-1)
            for field in ('semantic','binding','label'):
                label(p[field])
            if not isinstance(p['default'], str):
                raise ValueError('Catalog: default invalido')
            default = bytes.fromhex(p['default'])
            if len(default) > 64 or (typ != 8 and len(default) != widths[typ]):
                raise ValueError('Catalog: lunghezza default invalida')
            choices = p['choices']
            if type(choices) is not list or len(choices) > 64 or (choices and typ > 7):
                raise ValueError('Catalog: enum invalida')
            seen_choices = set()
            for choice in choices:
                if type(choice) is not dict or set(choice) - {'footprint'} != {'value','label'}:
                    raise ValueError('Catalog: campi enum invalidi')
                if 'footprint' in choice:
                    integer(choice['footprint'], 0, 512)
                value = integer(choice['value'], low, high)
                label(choice['label'])
                if value in seen_choices:
                    raise ValueError('Catalog: enum duplicata')
                seen_choices.add(value)
            if typ <= 7:
                signed = typ in (4,5,6)
                bits = widths[typ] * 8
                type_low = -(1 << (bits-1)) if signed else 0
                type_high = (1 << (bits-int(signed))) - 1
                if typ == 7:
                    type_high = 1
                if low < type_low or high > type_high:
                    raise ValueError('Catalog: range non rappresentabile')
                value = int.from_bytes(default,'big',signed=signed)
                if not low <= value <= high or (choices and value not in seen_choices):
                    raise ValueError('Catalog: default fuori range/enum')
            elif typ == 8:
                if not 0 <= low <= len(default) <= high <= 64 or any(not 32 <= x <= 126 for x in default):
                    raise ValueError('Catalog: default ASCII invalido')
            else:
                ip = default[4:] if typ == 11 else default[:4]
                if ip != bytes(4) and (ip[0] == 0 or ip[0] == 127 or ip[0] >= 224):
                    raise ValueError('Catalog: default IPv4 invalido')
                if typ == 10 and not 0 <= low <= default[4] <= high <= 32:
                    raise ValueError('Catalog: default prefisso invalido')
                if typ == 11 and any(default[:4]):
                    raise ValueError('Catalog: route ID invalido')
            seen = set()
            for choice in choices:
                if type(choice) is not dict or set(choice) - {'footprint'} != {'value','label'}:
                    raise ValueError('Catalog: scelta invalida')
                if 'footprint' in choice:
                    integer(choice['footprint'], 0, 512)
                value = integer(choice['value'], low, high)
                if value in seen:
                    raise ValueError('Catalog: enum duplicata')
                seen.add(value)
                label(choice['label'])
                value.to_bytes(widths[typ], 'big', signed=typ in (4,5,6))
            if typ <= 7:
                value = int.from_bytes(default,'big',signed=typ in (4,5,6))
                if not low <= value <= high or (typ == 7 and value not in (0,1)) or (seen and value not in seen):
                    raise ValueError('Catalog: default fuori range')
            elif typ == 8 and (not low <= len(default) <= high <= 64 or any(not 32 <= c <= 126 for c in default)):
                raise ValueError('Catalog: ASCII invalido')
            elif typ == 10 and (not low <= default[4] <= high <= 32):
                raise ValueError('Catalog: prefisso invalido')
            elif typ == 11 and any(default[:4]):
                raise ValueError('Catalog: route ID invalido')
        return model
    except (KeyError, TypeError, UnicodeError, OverflowError) as error:
        raise ValueError('Catalog JSON strutturalmente invalido') from error



def validate_profiles(model, integer):
    root_keys = ('format', 'manufacturer', 'model', 'revision', 'category', 'name',
                 'profile_count', 'profiles', 'parameter_count', 'parameters')
    if tuple(model) != root_keys:
        raise ValueError('Catalog: ordine/campi format 2')
    profiles = model['profiles']
    if type(profiles) is not list or len(profiles) != integer(model['profile_count'], 1, 16):
        raise ValueError('Catalog: numero profili incoerente')
    assigned, effective = set(), {}
    last_id = 0
    for profile in profiles:
        if type(profile) is not dict or tuple(profile) != ('id', 'inits'):
            raise ValueError('Catalog: forma del profilo incompatibile')
        pid = integer(profile['id'], last_id + 1, 65535)
        effective[pid] = []
        last_id = pid
        inits = profile['inits']
        if type(inits) is not list or inits != sorted(set(inits)) or assigned.intersection(inits):
            raise ValueError('Catalog: associazioni Init incoerenti')
        assigned.update(integer(init, 0, 255) for init in inits)

    parameters = model['parameters']
    if type(parameters) is not list or len(parameters) != integer(model['parameter_count'], 1, 64):
        raise ValueError('Catalog: numero parametri incoerente')
    domain = ('access', 'minimum', 'maximum', 'default', 'choices')
    base = []
    last_pid = 0
    for parameter in parameters:
        if type(parameter) is not dict or 'overrides' not in parameter:
            raise ValueError('Catalog: override mancanti')
        last_pid = integer(parameter['pid'], last_pid + 1, 0xFFDF)
        common = {key: value for key, value in parameter.items() if key != 'overrides'}
        base.append(common)
        overrides = {}
        last_id = 0
        for override in parameter['overrides']:
            profile = integer(override['profile'], last_id + 1, 65535)
            enabled = integer(override['available'], 0, 1)
            if profile not in effective or tuple(override) != ('profile', 'available') + (domain if enabled else ()):
                raise ValueError('Catalog: dominio override incompatibile')
            last_id = profile
            overrides[profile] = override
        for profile in effective:
            override = overrides.get(profile)
            if override is not None and not override['available']:
                continue
            result = common | ({key: override[key] for key in domain} if override else {})
            if result['pid'] == 0x00E0:
                if not result['choices']:
                    raise ValueError('Catalog: personality senza footprint')
                for choice in result['choices']:
                    integer(choice['value'], 1, 255)
                    integer(choice['footprint'], 1, 512)
            effective[profile].append(result)

    identity = {key: value for key, value in model.items() if key in root_keys[1:6]}
    # Reuse the common field/domain checks on every resolved profile.
    for resolved in (base, *effective.values()):
        validate_catalog(json.dumps({'format': 1, **identity, 'parameter_count': len(resolved),
                                     'parameters': resolved}).encode())


def build_st2fw(image, profile, catalog=None):
    """Serializza il profilo selezionato e il BIN SDI1 canonico, poi rilegge l'output."""
    descriptor = validate_image(image)
    if (descriptor.product_id, descriptor.target_id) != (profile['product'], profile['target']):
        raise ValueError('Il BIN appartiene a un altro prodotto o target')
    catalog = b'' if catalog is None else bytes(catalog)
    manufacturer, model, revision = profile['manufacturer'], profile['model'], 0
    if catalog:
        metadata = validate_catalog(catalog)
        if (manufacturer, model) != (metadata['manufacturer'], metadata['model']):
            raise ValueError('Catalog/header identity incoerenti')
        revision = metadata['revision']
    regions = profile['regions']
    if not 2 <= len(regions) <= MAX_REGIONS:
        raise ValueError('Numero regioni Flash non valido')
    size = HEADER_SIZE + 16 * len(regions) + 4
    header = bytearray(size)
    struct.pack_into('<4sHH9IHHI', header, 0, MAGIC, CONTAINER_VERSION, size,
        descriptor.product_id, descriptor.target_id, descriptor.firmware_version,
        size, len(image), crc32(image), size + len(image) if catalog else 0,
        len(catalog), crc32(catalog) if catalog else 0, manufacturer, model, revision)
    header[52:84] = encode_firmware_model(profile['label'])
    struct.pack_into('<7I12H', header, 84,
        profile['flash_base'], profile['flash_bytes'], profile['app_start'], profile['app_limit'],
        descriptor.logical_size, profile['min_boot'], profile['capabilities'],
        profile['vendor'], profile['family'], profile['device'], profile['program_bytes'],
        profile['protocol'], profile['protocol_version'], profile['transports'],
        profile['block_bytes'], profile['gap_ms'], profile['wait_ms'], len(regions), 0)
    mask = 0
    for i, row in enumerate(regions):
        if row[4] == 2:
            mask |= 1 << (row[3] - 1)
        struct.pack_into('<IIIHH', header, HEADER_SIZE + i * 16, *row)
    struct.pack_into('<I', header, 136, mask)
    struct.pack_into('<I', header, size - 4, crc32(header[:-4]))
    body = bytes(header) + bytes(image) + catalog
    package = body + struct.pack('<I', crc32c(body))
    validate_st2fw(package)
    return package
