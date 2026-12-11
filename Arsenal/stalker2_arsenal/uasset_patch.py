"""Rewrite the asset references inside an editor-saved .uasset without loading it in the editor.

ZoneKit's Python cannot edit montage slot data, a rebuilt montage loses its slot name and notifies, and replacing
references on /Game assets (consolidate_assets) crashes ZoneKit. A montage refers to the animation sequences it plays
only through its import table, and every import is spelled by FNames in the name table. Swapping those name strings
for the names of the mod's renamed copies therefore re-points the montage while its slot, sections and notifies
(in the export data) are left untouched.

Reference renaming changes only the header size; absolute offsets shift by the name-table size difference.
MontageTiming separately edits verified tagged timing fields without resizing the package. It preserves
sequence references, slots, section links, notify payloads and positive native playback rates, reflowing
contiguous full-clip segments when selected sequence durations change.
Opt-in StageTimeMap ranges support nonuniform stage-aware timing; missing or ambiguous event ownership raises
PatchError. Length-only callers retain proportional retiming. Stage maps must refer to the original clip timeline.
Written for the package layout of this ZoneKit (UE 5.5, FileVersionUE5 1013, single-file editor saves, no
PKG_FilterEditorOnly). Anything else raises PatchError instead of guessing, and nothing is written unless
verification of the patched bytes succeeds. Pure Python: no unreal or bpy imports.
"""

import hashlib
import math
import os
import shutil
import stat
import struct

TAG = 0x9E2A83C1
SUPPORTED_UE5 = (1012, 1013, 1014, 1015)


class PatchError(Exception):
    pass


class Reader:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def i32(self):
        value = struct.unpack_from('<i', self.data, self.pos)[0]
        self.pos += 4
        return value

    def u32(self):
        value = struct.unpack_from('<I', self.data, self.pos)[0]
        self.pos += 4
        return value

    def i64(self):
        value = struct.unpack_from('<q', self.data, self.pos)[0]
        self.pos += 8
        return value

    def skip(self, count):
        self.pos += count

    def fstring(self):
        length = self.i32()
        if length == 0:
            return ''
        if length < 0:
            raw = self.data[self.pos:self.pos + (-length) * 2 - 2]
            self.pos += -length * 2
            return raw.decode('utf-16le')
        raw = self.data[self.pos:self.pos + length - 1]
        self.pos += length
        return raw.decode('latin-1')


def encode_fstring(text):
    if text == '':
        return struct.pack('<i', 0)
    try:
        raw = text.encode('ascii')
        return struct.pack('<i', len(raw) + 1) + raw + b'\0'
    except UnicodeEncodeError:
        raw = text.encode('utf-16le')
        return struct.pack('<i', -(len(raw) // 2 + 1)) + raw + b'\0\0'


def _crc_table():
    table = []
    for index in range(256):
        value = index << 24
        for _ in range(8):
            value = ((value << 1) ^ 0x04C11DB7) & 0xFFFFFFFF if value & 0x80000000 else (value << 1) & 0xFFFFFFFF
        table.append(value)
    return table


_TABLE = _crc_table()


def name_hashes(text):
    """The two 16-bit hashes UE stores after each name. The first (case-insensitive) matches UE's own files; UE
    does not read either on load, so the second is a best effort."""
    non_case = 0
    case = 0
    for char in text:
        upper = ord(char.upper()) if len(char.upper()) == 1 else ord(char)
        non_case = ((non_case >> 8) & 0x00FFFFFF) ^ _TABLE[(non_case ^ (upper & 0xFF)) & 0xFF]
        case = ((case >> 8) & 0x00FFFFFF) ^ _TABLE[(case ^ (ord(char) & 0xFF)) & 0xFF]
    return non_case & 0xFFFF, case & 0xFFFF


class Package:
    """Parsed header: just enough to rename names and keep the offsets consistent."""

    OFFSET_FIELDS = ('total_header', 'soft_object_paths_offset', 'gatherable_offset', 'export_offset',
                     'import_offset', 'depends_offset', 'soft_package_offset', 'searchable_offset',
                     'thumbnail_offset', 'asset_registry_offset', 'bulk_data_offset', 'world_tile_offset',
                     'preload_offset', 'payload_toc_offset', 'data_resource_offset')

    def __init__(self, data):
        self.data = bytes(data)
        self.fields = {}
        self.parse()

    def field(self, name, reader, kind='i32'):
        position = reader.pos
        value = reader.i64() if kind == 'i64' else reader.i32()
        self.fields[name] = (position, kind, value)
        return value

    def parse(self):
        reader = Reader(self.data)
        if reader.u32() != TAG:
            raise PatchError('Not a package file (bad tag)')
        legacy = reader.i32()
        if legacy != -8:
            raise PatchError(f'Unsupported legacy file version {legacy}')
        reader.skip(4)
        self.ue4 = reader.i32()
        self.ue5 = reader.i32()
        reader.i32()
        if self.ue5 not in SUPPORTED_UE5:
            raise PatchError(f'Unsupported UE5 package version {self.ue5}')
        for _ in range(reader.i32()):
            reader.skip(20)
        self.field('total_header', reader)
        reader.fstring()
        self.package_flags = reader.u32()
        if self.package_flags & 0x80000000:
            raise PatchError('Package is filtered for editor-only data; not an editor-saved asset')
        self.name_count = self.field('name_count', reader)
        self.field('name_offset', reader)
        self.field('soft_object_paths_count', reader)
        self.field('soft_object_paths_offset', reader)
        reader.fstring()
        self.field('gatherable_count', reader)
        self.field('gatherable_offset', reader)
        self.field('export_count', reader)
        self.field('export_offset', reader)
        self.field('import_count', reader)
        self.field('import_offset', reader)
        if self.ue5 >= 1015:
            reader.skip(16)
        if self.ue5 >= 1014:
            self.field('metadata_offset', reader)
        self.field('depends_offset', reader)
        self.field('soft_package_count', reader)
        self.field('soft_package_offset', reader)
        self.field('searchable_offset', reader)
        self.field('thumbnail_offset', reader)
        reader.skip(16)
        reader.skip(16)
        for _ in range(reader.i32()):
            reader.skip(8)
        for _ in range(2):
            reader.skip(6)
            reader.skip(4)
            reader.fstring()
        reader.skip(4)
        if reader.i32() != 0:
            raise PatchError('Compressed chunks are not supported')
        reader.skip(4)
        for _ in range(reader.i32()):
            reader.fstring()
        self.field('asset_registry_offset', reader)
        self.field('bulk_data_offset', reader, 'i64')
        self.field('world_tile_offset', reader)
        for _ in range(reader.i32()):
            reader.skip(4)
        self.field('preload_count', reader)
        self.field('preload_offset', reader)
        reader.skip(4)
        self.field('payload_toc_offset', reader, 'i64')
        self.field('data_resource_offset', reader)
        self.summary_end = reader.pos
        if self.summary_end != self.value('name_offset'):
            raise PatchError(f'Summary layout mismatch: parsed to {self.summary_end}, '
                             f'name table at {self.value("name_offset")}')
        self.parse_names()
        self.parse_tables()
        self.parse_inner_offsets()

    def parse_inner_offsets(self):
        """Absolute file offsets stored inside header sections: the thumbnail table entries and the asset
        registry section's DependencyDataOffset."""
        reader = Reader(self.data)
        self.inner_offsets = []
        if self.value('thumbnail_offset'):
            reader.pos = self.value('thumbnail_offset')
            for _ in range(reader.i32()):
                reader.fstring()
                reader.fstring()
                self.inner_offsets.append((reader.pos, 'i32', reader.i32()))
            if reader.pos != self.value('asset_registry_offset'):
                raise PatchError('Thumbnail table does not end where the asset registry data starts')
        reader.pos = self.value('asset_registry_offset')
        self.inner_offsets.append((reader.pos, 'i64', reader.i64()))

    def value(self, name):
        return self.fields[name][2]

    def parse_names(self):
        reader = Reader(self.data)
        reader.pos = self.value('name_offset')
        self.names = []
        for _ in range(self.value('name_count')):
            text = reader.fstring()
            reader.skip(4)
            self.names.append(text)
        self.names_end = reader.pos

    def parse_tables(self):
        count = self.value('import_count')
        start = self.value('import_offset')
        size = (self.value('export_offset') - start) // count if count else 0
        if count and (self.value('export_offset') - start) % count:
            raise PatchError('Import table size is not a whole number of entries')
        self.imports = []
        reader = Reader(self.data)
        for index in range(count):
            reader.pos = start + index * size
            class_package, _n1 = reader.i32(), reader.i32()
            class_name, _n2 = reader.i32(), reader.i32()
            outer = reader.i32()
            object_name, number = reader.i32(), reader.i32()
            # FName stores its numeric suffix separately, with zero meaning no suffix.
            name = self.names[object_name] + (f'_{number - 1}' if number else '')
            self.imports.append({'class': self.names[class_name], 'outer': outer,
                                 'name': name, 'name_index': object_name})
        count = self.value('export_count')
        start = self.value('export_offset')
        end = self.value('depends_offset')
        size = (end - start) // count if count else 0
        if count and (end - start) % count:
            raise PatchError('Export table size is not a whole number of entries')
        self.export_size = size
        self.export_start = start
        self.exports = []
        for index in range(count):
            reader.pos = start + index * size + 28
            serial_size = reader.i64()
            serial_offset = reader.i64()
            self.exports.append({'size': serial_size, 'offset': serial_offset, 'at': reader.pos - 8})

    def used_name_indexes(self):
        return {entry['name_index'] for entry in self.imports}

    def referenced_packages(self):
        """(package path, [object names]) for every import that is a package, with its children."""
        found = []
        for index, entry in enumerate(self.imports):
            if entry['outer'] == 0 and entry['class'] == 'Package':
                children = [other['name'] for other in self.imports if other['outer'] == -(index + 1)]
                found.append((entry['name'], children))
        return found

    def rename(self, mapping):
        """Return new bytes with every name string in mapping replaced. Raises when nothing would change."""
        changed = {index: mapping[text] for index, text in enumerate(self.names) if text in mapping}
        if not changed:
            return self.data, 0
        rebuilt = bytearray()
        new_names = list(self.names)
        for index, text in enumerate(self.names):
            if index in changed:
                text = changed[index]
                new_names[index] = text
            rebuilt += encode_fstring(text) + struct.pack('<HH', *name_hashes(text))
        old_start = self.value('name_offset')
        old_end = self.names_end
        delta = len(rebuilt) - (old_end - old_start)
        out = bytearray(self.data[:old_start] + rebuilt + self.data[old_end:])
        if delta:
            self.shift_offsets(out, old_end, delta)
        return bytes(out), len(changed)

    def shift_offsets(self, out, cut, delta):
        for name, (position, kind, value) in self.fields.items():
            if name not in self.OFFSET_FIELDS or value < cut:
                continue
            if kind == 'i64':
                struct.pack_into('<q', out, position, value + delta)
            else:
                struct.pack_into('<i', out, position, value + delta)
        for entry in self.exports:
            if entry['offset'] >= cut:
                struct.pack_into('<q', out, entry['at'] + delta, entry['offset'] + delta)
        for position, kind, value in self.inner_offsets:
            if value >= cut:
                struct.pack_into('<q' if kind == 'i64' else '<i', out, position + delta, value + delta)


def verify(original, patched, mapping):
    """Re-parse the patched bytes and check that it is the same package with only the intended names changed."""
    before = Package(original)
    after = Package(patched)
    if len(patched) != len(original) + (after.names_end - before.names_end):
        raise PatchError('File size does not match the name table size change')
    if after.value('total_header') != before.value('total_header') + (after.names_end - before.names_end):
        raise PatchError('Header size was not updated')
    for old, new in zip(before.names, after.names):
        if old != new and mapping.get(old) != new:
            raise PatchError(f'Unexpected name change {old!r} -> {new!r}')
    delta = after.names_end - before.names_end
    for a, b in zip(before.inner_offsets, after.inner_offsets):
        if b[2] != a[2] + (delta if a[2] >= before.names_end else 0):
            raise PatchError('Thumbnail / asset registry offsets are inconsistent')
    for name in Package.OFFSET_FIELDS:
        if name in before.fields:
            old, new = before.value(name), after.value(name)
            if new != old + (delta if old >= before.names_end else 0):
                raise PatchError(f'Offset {name} is inconsistent')
    for a, b in zip(before.exports, after.exports):
        if a['size'] != b['size'] or b['offset'] != a['offset'] + (delta if a['offset'] >= before.names_end else 0):
            raise PatchError('Export offsets are inconsistent')
        if patched[b['offset']:b['offset'] + b['size']] != original[a['offset']:a['offset'] + a['size']]:
            raise PatchError('Export data changed')
    return after


def patch_file(path, mapping, backup_dir=None, write=True):
    """Apply a {old name: new name} mapping to one .uasset. Returns the number of names changed.

    backup_dir: where to keep a one-time copy of the original (never inside the mod's Content, which is packaged)."""
    with open(path, 'rb') as handle:
        original = handle.read()
    package = Package(original)
    patched, changed = package.rename(mapping)
    if not changed:
        return 0
    verify(original, patched, mapping)
    if write:
        if backup_dir:
            os.makedirs(backup_dir, exist_ok=True)
            target = os.path.join(backup_dir, os.path.basename(path) + '.bak')
            if not os.path.exists(target):
                shutil.copy2(path, target)
        if not os.access(path, os.W_OK):
            os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
        with open(path, 'wb') as handle:
            handle.write(patched)
    return changed


class StageTimeMap:
    """Explicit sequence-local second ranges; package edits also require the original bytes' SHA-256."""

    TOLERANCE = 0.0001

    def __init__(self, source_length, target_length, stages, *, source_package_digest=None):
        if any(not self.finite(value) or value <= 0 for value in (source_length, target_length)):
            raise PatchError('Stage timing requires finite positive source and target durations')
        if not isinstance(stages, (list, tuple)) or not stages:
            raise PatchError('Stage timing requires explicit source-stage ranges')
        self.source_length, self.target_length = source_length, target_length
        self.source_package_digest = source_package_digest
        ranges, names = [], set()
        for stage in stages:
            if not isinstance(stage, dict) or set(stage) != {'stage', 'source', 'target'}:
                raise PatchError('Each stage timing range requires stage, source and target fields')
            name = stage['stage']
            if not isinstance(name, str) or not name.strip() or name in names:
                raise PatchError('Stage timing requires distinct nonempty stage identifiers')
            source = self.range(stage['source'], source_length)
            target = self.range(stage['target'], target_length)
            if ranges:
                _previous_name, previous_source, previous_target = ranges[-1]
                if source[0] < previous_source[1] - self.TOLERANCE:
                    raise PatchError('Source stage ranges overlap or are out of order')
                if (target[0] < previous_target[0] - self.TOLERANCE
                        or target[1] < previous_target[1] - self.TOLERANCE):
                    raise PatchError('Target stage ranges are out of order')
            ranges.append((name, source, target))
            names.add(name)
        self.stages = tuple(ranges)

    @staticmethod
    def finite(value):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return False
        try:
            return math.isfinite(value)
        except OverflowError:
            return False

    @classmethod
    def range(cls, value, length):
        if (not isinstance(value, (list, tuple)) or len(value) != 2
                or not all(cls.finite(point) for point in value)
                or not 0 <= value[0] < value[1] <= length + cls.TOLERANCE):
            raise PatchError('Stage timing range must be finite, increasing and inside its sequence')
        return tuple(value)

    def map_time(self, time):
        if not self.finite(time):
            raise PatchError('Source event time must be finite')
        matches = []
        for name, source, target in self.stages:
            if source[0] - self.TOLERANCE <= time <= source[1] + self.TOLERANCE:
                fraction = min(1.0, max(0.0, (time - source[0]) / (source[1] - source[0])))
                matches.append((name, target[0] + fraction * (target[1] - target[0])))
        if not matches:
            raise PatchError(f'Source event time {time:g}s is unmapped; source-stage provenance is required')
        if any(not math.isclose(value, matches[0][1], rel_tol=0, abs_tol=self.TOLERANCE)
               for _name, value in matches[1:]):
            raise PatchError(f'Source event time {time:g}s has ambiguous stage ownership: ' +
                             ', '.join(name for name, _value in matches))
        return matches[0][1]


class MontageTiming:
    """Timing-only edits for contiguous, full-clip, single-slot montages with absolute links."""

    STRUCTS = {'AnimTrack', 'AnimLinkableElement'}
    ARRAYS = {'CompositeSection', 'SlotAnimationTrack', 'AnimSegment', 'AnimNotifyEvent'}

    def __init__(self, data):
        self.package = Package(data)
        if self.package.ue5 != 1013:
            raise PatchError('Montage timing requires the verified UE5 1013 tagged-property layout')
        self.data = self.package.data
        exports = []
        for index, entry in enumerate(self.package.exports):
            reference = struct.unpack_from('<i', self.data,
                                         self.package.export_start + index * self.package.export_size)[0]
            if reference < -len(self.package.imports):
                raise PatchError('Invalid montage class reference')
            if reference < 0 and self.package.imports[-reference - 1]['name'] == 'AnimMontage':
                exports.append(entry)
        if len(exports) != 1:
            raise PatchError('Expected exactly one AnimMontage export')
        entry = exports[0]
        start, end = entry['offset'], entry['offset'] + entry['size']
        if not 0 <= start < end <= len(self.data) or self.data[start] != 0:
            raise PatchError('Unsupported montage export prefix or bounds')
        self.root, _end = self.properties(start + 1, end)
        self.length = self.scalar(self.root, 'SequenceLength', 'FloatProperty')
        if not math.isfinite(self.length) or self.length <= 0:
            raise PatchError('Montage must have a finite positive length')
        tracks = self.children(self.root, 'SlotAnimTracks', 'ArrayProperty')
        if len(tracks) != 1:
            raise PatchError('Montage retiming requires exactly one slot')
        self.segments = self.children(self.children(tracks[0], 'AnimTrack', 'StructProperty'),
                                      'AnimSegments', 'ArrayProperty')
        if not self.segments:
            raise PatchError('Montage retiming requires animation segments')
        self.starts, self.lengths, self.rates, self.durations = [], [], [], []
        elapsed = 0
        for segment in self.segments:
            length = self.scalar(segment, 'AnimEndTime', 'FloatProperty')
            if length <= 0:
                raise PatchError('Montage segment must have positive duration')
            rate = self.scalar(segment, 'AnimPlayRate', 'FloatProperty')
            if rate <= 0:
                raise PatchError('Montage segment requires a positive playback rate')
            for name, expected, kind in (
                    ('StartPos', elapsed, 'FloatProperty'), ('AnimStartTime', 0, 'FloatProperty'),
                    ('LoopingCount', 1, 'IntProperty')):
                if not math.isclose(self.scalar(segment, name, kind), expected, rel_tol=0, abs_tol=0.0001):
                    raise PatchError(f'Unsupported cropped, gapped, looping or rate-scaled montage segment: {name}')
            cached = self.scalar(segment, 'CachedPlayLength', 'FloatProperty')
            if not any(math.isclose(cached, value, rel_tol=0, abs_tol=0.0001) for value in (0, length)):
                raise PatchError('Unsupported cached montage segment length')
            self.starts.append(self.scalar(segment, 'StartPos', 'FloatProperty'))
            self.lengths.append(length)
            self.rates.append(rate)
            self.durations.append(length / rate)
            elapsed += length / rate
        if not math.isclose(elapsed, self.length, rel_tol=0, abs_tol=0.0001):
            raise PatchError('Montage length differs from its contiguous segments')
        if 'RateScale' in self.root and not math.isclose(
                self.scalar(self.root, 'RateScale', 'FloatProperty'), 1, rel_tol=0, abs_tol=0.0001):
            raise PatchError('Montage retiming requires a unit playback rate')
        if any(name in self.root for name in ('TimeStretchCurve', 'BranchingPointMarkers')):
            raise PatchError('Time-stretched or branching-point montages are not supported')
        self.times = [self.field(self.root, 'SequenceLength', 'FloatProperty')]
        for segment in self.segments:
            self.times.extend(self.field(segment, name, 'FloatProperty')
                              for name in ('StartPos', 'AnimEndTime', 'CachedPlayLength'))
        self.links, self.events, self.event_times = [], [], []
        for section in self.children(self.root, 'CompositeSections', 'ArrayProperty'):
            self.link_times(section)
        events = self.children(self.root, 'Notifies', 'ArrayProperty') if 'Notifies' in self.root else []
        for event in events:
            first_time = len(self.times)
            if 'MontageTickType' in event and self.scalar(event, 'MontageTickType', 'ByteProperty') != \
                    'EMontageNotifyTickType::Queued':
                raise PatchError('Branching-point notify retiming is not supported')
            self.link_times(event)
            end = self.children(event, 'EndLink', 'StructProperty')
            duration = self.scalar(event, 'Duration', 'FloatProperty')
            if duration < 0:
                raise PatchError('Negative notify duration')
            if duration:
                self.link_times(end)
                if not math.isclose(
                        self.scalar(end, 'LinkValue', 'FloatProperty') -
                        self.scalar(event, 'LinkValue', 'FloatProperty'), duration, rel_tol=0, abs_tol=0.0001):
                    raise PatchError('Notify duration differs from its linked endpoints')
            # Instant notifies can retain stale, unlinked EndLink caches; they are not an event endpoint.
            self.events.append((event, end))
            self.times.append(self.field(event, 'Duration', 'FloatProperty'))
            self.event_times.append(self.times[first_time:])

    def fname(self, position):
        if position < 0 or position + 8 > len(self.data):
            raise PatchError('Truncated property name')
        index, number = struct.unpack_from('<ii', self.data, position)
        if not 0 <= index < len(self.package.names) or number:
            raise PatchError('Unsupported property name')
        return self.package.names[index]

    def type_name(self, position, depth=0):
        if depth > 8 or position + 12 > len(self.data):
            raise PatchError('Invalid property type tree')
        name = self.fname(position)
        count = struct.unpack_from('<i', self.data, position + 8)[0]
        if not 0 <= count <= 8:
            raise PatchError('Invalid property type parameters')
        position += 12
        parameters = []
        for _index in range(count):
            parameter, position = self.type_name(position, depth + 1)
            parameters.append(parameter)
        return (name, parameters), position

    def properties(self, start, end):
        result, position = {}, start
        while position + 8 <= end:
            name = self.fname(position)
            if name == 'None':
                return result, position + 8
            kind, cursor = self.type_name(position + 8)
            if cursor + 5 > end:
                raise PatchError('Truncated property tag')
            size, flags = struct.unpack_from('<iB', self.data, cursor)
            value = cursor + 5 + (4 if flags & 1 else 0) + (16 if flags & 2 else 0)
            if flags & ~27 or size < 0 or value + size > end or name in result:
                raise PatchError(f'Unsupported property tag: {name}')
            field = {'kind': kind[0], 'offset': value, 'size': size}
            result[name] = field
            parameters = kind[1]
            if kind[0] == 'StructProperty' and parameters and parameters[0][0] in self.STRUCTS:
                field['children'], stop = self.properties(value, value + size)
                if stop != value + size:
                    raise PatchError(f'Unexpected trailing struct data: {name}')
            elif (kind[0] == 'ArrayProperty' and parameters and parameters[0][0] == 'StructProperty'
                  and parameters[0][1] and parameters[0][1][0][0] in self.ARRAYS):
                if size < 4:
                    raise PatchError('Truncated timing array')
                count = struct.unpack_from('<i', self.data, value)[0]
                if not 0 <= count <= size // 8:
                    raise PatchError('Invalid timing array count')
                children, cursor = [], value + 4
                for _index in range(count):
                    child, cursor = self.properties(cursor, value + size)
                    children.append(child)
                if cursor != value + size:
                    raise PatchError(f'Unexpected trailing array data: {name}')
                field['children'] = children
            position = value + size
        raise PatchError('Unterminated property stream')

    @staticmethod
    def field(properties, name, kind):
        field = properties.get(name)
        if field is None or field['kind'] != kind:
            raise PatchError(f'Missing or unsupported montage timing property: {name}')
        return field

    def children(self, properties, name, kind):
        field = self.field(properties, name, kind)
        if 'children' not in field:
            raise PatchError(f'Unsupported montage timing container: {name}')
        return field['children']

    def scalar(self, properties, name, kind):
        field = self.field(properties, name, kind)
        expected = 8 if kind in ('NameProperty', 'ByteProperty') else 4
        if field['size'] != expected:
            raise PatchError(f'Unsupported montage timing scalar size: {name}')
        if kind in ('NameProperty', 'ByteProperty'):
            return self.fname(field['offset'])
        value = struct.unpack_from('<f' if kind == 'FloatProperty' else '<i', self.data, field['offset'])[0]
        if not math.isfinite(value):
            raise PatchError(f'Non-finite montage timing value: {name}')
        return value

    def link_times(self, properties):
        for name in ('LinkMethod', 'CachedLinkMethod'):
            if self.scalar(properties, name, 'ByteProperty') != 'EAnimLinkMethod::Absolute':
                raise PatchError('Only absolute montage timing links are supported')
        index = self.scalar(properties, 'SegmentIndex', 'IntProperty')
        if not 0 <= index < len(self.segments) or self.scalar(properties, 'SlotIndex', 'IntProperty') != 0:
            raise PatchError('Unsupported montage timing segment/slot link')
        for name, expected in (('SegmentBeginTime', self.starts[index]), ('SegmentLength', self.durations[index])):
            if not math.isclose(self.scalar(properties, name, 'FloatProperty'), expected,
                                rel_tol=0, abs_tol=0.0001):
                raise PatchError(f'Unsupported montage timing link: {name}')
        time = self.scalar(properties, 'LinkValue', 'FloatProperty')
        if not self.starts[index] - 0.0001 <= time <= self.starts[index] + self.durations[index] + 0.0001:
            raise PatchError('Montage timing link is outside the clip')
        self.links.append((properties, index))
        for name in ('SegmentBeginTime', 'SegmentLength', 'LinkValue'):
            self.times.append(self.field(properties, name, 'FloatProperty'))

    def reference_paths(self):
        paths = []
        for segment in self.segments:
            reference = self.scalar(segment, 'AnimReference', 'ObjectProperty')
            if not -len(self.package.imports) <= reference < 0:
                raise PatchError('Unsupported montage sequence reference')
            entry = self.package.imports[-reference - 1]
            if not -len(self.package.imports) <= entry['outer'] < 0:
                raise PatchError('Unsupported montage sequence package')
            paths.append(self.package.imports[-entry['outer'] - 1]['name'])
        return paths

    def timeline_snapshot(self):
        """Describe existing montage links in seconds, bound to these exact package bytes."""
        events = []
        for index, (event, end) in enumerate(self.events):
            duration = self.scalar(event, 'Duration', 'FloatProperty')
            events.append({
                'index': index,
                'guid': self.event_guid(event),
                'name': self.scalar(event, 'NotifyName', 'NameProperty'),
                'track': self.scalar(event, 'TrackIndex', 'IntProperty') if 'TrackIndex' in event else None,
                'start': self.scalar(event, 'LinkValue', 'FloatProperty'),
                'end': self.scalar(end, 'LinkValue', 'FloatProperty') if duration else None,
            })
        sections = self.children(self.root, 'CompositeSections', 'ArrayProperty')
        return {
            'version': 1,
            'source_package_digest': hashlib.sha256(self.data).hexdigest(),
            'unit': 'seconds',
            'length': self.length,
            'segments': [{'sequence': sequence, 'start': start, 'length': length, 'rate': rate}
                         for sequence, start, length, rate in
                         zip(self.reference_paths(), self.starts, self.lengths, self.rates)],
            'sections': [self.scalar(section, 'LinkValue', 'FloatProperty') for section in sections],
            'events': events,
        }

    def retime(self, lengths, *, stage_maps=None, event_positions=None, source_package_digest=None):
        """Retime supported clips, optionally placing every notify in montage-local seconds."""
        if isinstance(lengths, (int, float)):
            lengths = [lengths]
        if len(lengths) != len(self.segments) or any(not math.isfinite(value) or value <= 0 for value in lengths):
            raise PatchError('Every new segment length must be finite and positive')
        if stage_maps is not None:
            if (not isinstance(stage_maps, (list, tuple)) or len(stage_maps) != len(self.segments)
                    or any(not isinstance(mapping, StageTimeMap) for mapping in stage_maps)):
                raise PatchError('Stage-aware retiming requires an explicit map for every native clip')
            actual_digest = hashlib.sha256(self.data).hexdigest()
            for index, mapping in enumerate(stage_maps):
                if not math.isclose(mapping.source_length, self.lengths[index], rel_tol=0, abs_tol=0.0001):
                    raise PatchError('Stage timing source duration differs from the original native clip')
                if not math.isclose(mapping.target_length, lengths[index], rel_tol=0, abs_tol=0.0001):
                    raise PatchError('Stage timing target duration differs from the generated clip')
                if mapping.source_package_digest != actual_digest:
                    raise PatchError('Stage timing requires the verified original source package fingerprint')
        starts, elapsed = [], 0
        for length, rate in zip(lengths, self.rates):
            starts.append(elapsed)
            elapsed += length / rate
        overrides = {}
        if event_positions is not None:
            if source_package_digest != hashlib.sha256(self.data).hexdigest():
                raise PatchError('Notify timing requires the verified original source package fingerprint')
            if not isinstance(event_positions, (tuple, list)) or len(event_positions) != len(self.events):
                raise PatchError('Explicit notify timing requires a position for every notify')
            for position, (event, end) in zip(event_positions, self.events):
                if not isinstance(position, dict) or set(position) != {'start', 'end'}:
                    raise PatchError('Each notify position requires start and end fields')
                start, finish = position['start'], position['end']
                is_state = self.scalar(event, 'Duration', 'FloatProperty') > 0
                if (not StageTimeMap.finite(start) or not 0 <= start <= elapsed or
                        is_state and (not StageTimeMap.finite(finish) or not start < finish <= elapsed) or
                        not is_state and finish is not None):
                    raise PatchError('Invalid notify position or state duration')
                overrides[id(event)] = start
                if is_state:
                    overrides[id(end)] = finish
        output = bytearray(self.data)

        def write(properties, name, value):
            field = self.field(properties, name, 'FloatProperty')
            if field['size'] != 4 or not math.isfinite(value):
                raise PatchError('Non-finite retimed montage value')
            struct.pack_into('<f', output, field['offset'], value)

        def mapped(properties):
            if id(properties) in overrides:
                return overrides[id(properties)]
            index = self.scalar(properties, 'SegmentIndex', 'IntProperty')
            if stage_maps is not None:
                source_time = (self.scalar(properties, 'LinkValue', 'FloatProperty') -
                               self.starts[index]) * self.rates[index]
                return starts[index] + stage_maps[index].map_time(source_time) / self.rates[index]
            return (starts[index] + (self.scalar(properties, 'LinkValue', 'FloatProperty') - self.starts[index]) *
                    lengths[index] / self.lengths[index])

        if stage_maps is not None:
            sections = self.children(self.root, 'CompositeSections', 'ArrayProperty')
            section_times = [mapped(section) for section in sections]
            if any(right < left - StageTimeMap.TOLERANCE
                   for left, right in zip(section_times, section_times[1:])):
                raise PatchError('Stage mapping reverses montage section order; resolve its event timing')
        write(self.root, 'SequenceLength', elapsed)
        for index, segment in enumerate(self.segments):
            write(segment, 'StartPos', starts[index])
            write(segment, 'AnimEndTime', lengths[index])
            if self.scalar(segment, 'CachedPlayLength', 'FloatProperty'):
                write(segment, 'CachedPlayLength', lengths[index])
        for properties, index in self.links:
            time = mapped(properties)
            if id(properties) in overrides:
                if not starts[index] <= time <= starts[index] + lengths[index] / self.rates[index]:
                    index = next(i for i, start in enumerate(starts)
                                 if start <= time <= start + lengths[i] / self.rates[i])
                field = self.field(properties, 'SegmentIndex', 'IntProperty')
                if field['size'] != 4:
                    raise PatchError('Unsupported montage timing segment index')
                struct.pack_into('<i', output, field['offset'], index)
            write(properties, 'SegmentBeginTime', starts[index])
            write(properties, 'SegmentLength', lengths[index] / self.rates[index])
            write(properties, 'LinkValue', time)
        for event, end in self.events:
            if self.scalar(event, 'Duration', 'FloatProperty'):
                duration = mapped(end) - mapped(event)
                if duration <= 0:
                    raise PatchError('Stage mapping reverses or collapses a notify state; resolve its event timing')
                write(event, 'Duration', duration)
        result = bytes(output)
        after = MontageTiming(result)
        if not math.isclose(after.length, elapsed, rel_tol=0, abs_tol=0.0001):
            raise PatchError('Retimed montage length did not read back')
        if event_positions is not None:
            for position, (event, end) in zip(event_positions, after.events):
                actual_start = after.scalar(event, 'LinkValue', 'FloatProperty')
                if not math.isclose(actual_start, position['start'], rel_tol=0, abs_tol=0.0001):
                    raise PatchError('Notify start did not read back')
                if position['end'] is not None:
                    actual_end = after.scalar(end, 'LinkValue', 'FloatProperty')
                    if (actual_end <= actual_start or
                            not math.isclose(actual_end, position['end'], rel_tol=0, abs_tol=0.0001)):
                        raise PatchError('Notify state end did not read back')
        return result

    def event_guid(self, event):
        field = event.get('Guid')
        if field is None:
            return None
        if field['kind'] != 'StructProperty' or field['size'] != 16:
            raise PatchError('Unsupported notify event GUID')
        return self.data[field['offset']:field['offset'] + 16].hex()

    def time_values(self, *, canonical_events=False):
        caches = {self.field(segment, 'CachedPlayLength', 'FloatProperty')['offset'] for segment in self.segments}
        fields = self.times
        if canonical_events:
            guids = [self.event_guid(event) for event, _end in self.events]
            if all(guid is not None for guid in guids) and len(set(guids)) == len(guids):
                event_offsets = {field['offset'] for times in self.event_times for field in times}
                fields = [field for field in fields if field['offset'] not in event_offsets]
                fields += [field for _guid, times in sorted(zip(guids, self.event_times)) for field in times]
        return tuple(struct.unpack_from('<f', self.data, field['offset'])[0]
                     for field in fields if field['offset'] not in caches)


def describe(path):
    package = Package(open(path, 'rb').read())
    lines = [f'{path}', f'  UE5 version {package.ue5}, {len(package.names)} names, {len(package.imports)} imports, '
                        f'{len(package.exports)} exports, header {package.value("total_header")} bytes']
    for name, children in package.referenced_packages():
        lines.append(f'  imports {name}: {", ".join(children)}')
    return '\n'.join(lines)


if __name__ == '__main__':
    import sys
    for argument in sys.argv[1:]:
        print(describe(argument))
