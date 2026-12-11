"""Plain-Python regressions for strict montage timing edits; no game assets required."""

import hashlib
import importlib.util
import math
from pathlib import Path
import struct
from types import SimpleNamespace
import unittest
from unittest.mock import patch


path = Path(__file__).parents[1] / 'stalker2_arsenal' / 'uasset_patch.py'
spec = importlib.util.spec_from_file_location('timing_patcher', path)
patcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(patcher)


class MontageTimingTests(unittest.TestCase):
    def test_import_tables_preserve_numbered_package_and_object_names(self):
        for number, suffix in ((0, ''), (1, '_0'), (10, '_9')):
            with self.subTest(number=number):
                package = patcher.Package.__new__(patcher.Package)
                package.names = ['/Script/CoreUObject', 'Package', '/TestMod/Materials/mat',
                                 '/Script/Engine', 'MaterialInstanceConstant', 'mat']
                package.data = (
                    struct.pack('<iiiiiii', 0, 0, 1, 0, 0, 2, number)
                    + struct.pack('<iiiiiii', 3, 0, 4, 0, -1, 5, number))
                end = len(package.data)
                package.fields = {
                    key: (0, 'i32', value) for key, value in {
                        'import_count': 2, 'import_offset': 0, 'export_offset': end,
                        'export_count': 0, 'depends_offset': end,
                    }.items()
                }
                package.parse_tables()
                self.assertEqual(package.referenced_packages(), [
                    ('/TestMod/Materials/mat' + suffix, ['mat' + suffix])])

    def fixture(self, *, count=1, start=0, rate=1, cross=False, link_method='Absolute', version=1013,
                event_start=1.5, event_end=2.5, sections=None, events=None):
        names = []

        def name(value):
            if value not in names:
                names.append(value)
            return struct.pack('<ii', names.index(value), 0)

        def typename(kind, *children):
            return name(kind) + struct.pack('<i', len(children)) + b''.join(children)

        def prop(key, kind, value, *children):
            return name(key) + typename(kind, *children) + struct.pack('<iB', len(value), 0) + value

        def scalar(key, value):
            return prop(key, 'FloatProperty', struct.pack('<f', value))

        def integer(key, value):
            return prop(key, 'IntProperty', struct.pack('<i', value))

        def enum(key):
            return prop(key, 'ByteProperty', name('EAnimLinkMethod::' + link_method),
                        typename('EAnimLinkMethod', typename('/Script/Engine')))

        def fields(*values):
            return b''.join(values) + name('None')

        def structure(key, kind, value):
            return prop(key, 'StructProperty', value, typename(kind, typename('/Script/Engine')))

        def array(key, kind, values):
            return prop(key, 'ArrayProperty', struct.pack('<i', len(values)) + b''.join(values),
                        typename('StructProperty', typename(kind, typename('/Script/Engine'))))

        def link(time, index=0):
            return (enum('LinkMethod') + enum('CachedLinkMethod') + integer('SegmentIndex', index) +
                    integer('SlotIndex', 0) + scalar('SegmentBeginTime', 4 * index / rate) +
                    scalar('SegmentLength', 4 / rate) + scalar('LinkValue', time / rate))

        segments = [fields(
            prop('AnimReference', 'ObjectProperty', struct.pack('<i', -2)),
            scalar('CachedPlayLength', 0), scalar('StartPos', 4 * index / rate),
            scalar('AnimStartTime', start), scalar('AnimEndTime', 4), scalar('AnimPlayRate', rate),
            integer('LoopingCount', 1)) for index in range(count)]
        track = fields(prop('SlotName', 'NameProperty', name('MainActionSlot')),
                       structure('AnimTrack', 'AnimTrack', fields(array('AnimSegments', 'AnimSegment', segments))))
        def notify(begin, end, guid=None):
            return fields(scalar('Duration', (1 if cross else end - begin) / rate),
                       scalar('TriggerTimeOffset', -0.0001),
                       scalar('EndTriggerTimeOffset', 0.0001),
                       prop('Notify', 'ObjectProperty', struct.pack('<i', 3)),
                       prop('NotifyName', 'NameProperty', name('WeaponAction')),
                       structure('EndLink', 'AnimLinkableElement',
                                 fields(link(4.5, 1) if cross else link(end))),
                       structure('Guid', 'Guid', struct.pack('<IIII', guid, 0, 0, 0)) if guid is not None else b'',
                       link(3.5 if cross else begin))
        notifies = ([notify(begin, end, guid) for guid, begin, end in events] if events is not None
                    else [notify(event_start, event_end)])
        stream = fields(
            scalar('SequenceLength', 4 * max(1, count) / rate), array('SlotAnimTracks', 'SlotAnimationTrack', [track]),
            array('CompositeSections', 'CompositeSection', [
                fields(link(time, index)) for time, index in (
                    sections if sections is not None else [(4 * index + 0.5, index) for index in range(count)])]),
            array('Notifies', 'AnimNotifyEvent', notifies))
        data = struct.pack('<i', -1) + b'\0' + stream

        def package(value):
            return SimpleNamespace(
                data=value, ue5=version, names=names, export_start=0, export_size=4,
                imports=[{'name': 'AnimMontage', 'outer': 0},
                         {'name': 'Sequence', 'outer': -3}, {'name': '/TestMod/Sequence', 'outer': 0}],
                exports=[{'offset': 4, 'size': len(value) - 4}])

        return data, package

    def test_native_notify_reordering_compares_times_by_stable_guid(self):
        values = [(2, 2, 3), (1, 0.5, 1.5)]
        data, package = self.fixture(events=values)
        reordered, _package = self.fixture(events=list(reversed(values)))
        with patch.object(patcher, 'Package', side_effect=package):
            before, after = patcher.MontageTiming(data), patcher.MontageTiming(reordered)
            self.assertNotEqual(before.time_values(), after.time_values())
            self.assertEqual(before.time_values(canonical_events=True),
                             after.time_values(canonical_events=True))
            self.assertEqual(before.timeline_snapshot()['events'][0]['guid'], struct.pack('<IIII', 2, 0, 0, 0).hex())

    def test_retime_changes_only_known_times_and_preserves_payload_and_source(self):
        data, package = self.fixture()
        original = bytes(data)
        with patch.object(patcher, 'Package', side_effect=package):
            before = patcher.MontageTiming(data)
            output = before.retime(1)
            after = patcher.MontageTiming(output)
            self.assertEqual(after.length, 1)
            self.assertEqual(after.reference_paths(), before.reference_paths())
            for actual, expected in zip(after.time_values(), before.time_values()):
                self.assertAlmostEqual(actual, expected / 4, places=6)
            allowed = {position for field in before.times
                       for position in range(field['offset'], field['offset'] + 4)}
            self.assertTrue(all(left == right or index in allowed
                                for index, (left, right) in enumerate(zip(data, output))))
            self.assertEqual(len(output), len(data))
            self.assertEqual(data, original)
            self.assertEqual(after.retime(1), output)
            doubled = patcher.MontageTiming(after.retime(2))
            self.assertEqual(doubled.length, 2)

    def test_unsupported_layouts_and_timing_contracts_fail_without_edits(self):
        for options, message in (
                ({'count': 0}, 'animation segments'),
                ({'start': 0.5}, 'cropped'),
                ({'link_method': 'Relative'}, 'absolute'),
                ({'version': 1014}, '1013')):
            with self.subTest(options=options):
                data, package = self.fixture(**options)
                original = bytes(data)
                with patch.object(patcher, 'Package', side_effect=package):
                    with self.assertRaisesRegex(patcher.PatchError, message):
                        patcher.MontageTiming(data).retime(1)
                self.assertEqual(data, original)

    def test_multiple_clips_reflow_independently_without_retiming_other_clip_motion(self):
        data, package = self.fixture(count=2)
        with patch.object(patcher, 'Package', side_effect=package):
            before = patcher.MontageTiming(data)
            after = patcher.MontageTiming(before.retime([2, 6]))
            self.assertEqual(after.length, 8)
            self.assertEqual(after.starts, [0, 2])
            self.assertEqual(after.lengths, [2, 6])
            sections = after.children(after.root, 'CompositeSections', 'ArrayProperty')
            self.assertEqual(after.scalar(sections[0], 'LinkValue', 'FloatProperty'), 0.25)
            self.assertEqual(after.scalar(sections[1], 'LinkValue', 'FloatProperty'), 2.75)
            event = after.children(after.root, 'Notifies', 'ArrayProperty')[0]
            self.assertEqual(after.scalar(event, 'Duration', 'FloatProperty'), 0.5)
            self.assertEqual(after.retime([2, 6]), after.data)

    def test_invalid_target_duration_and_truncated_stream_are_rejected(self):
        data, package = self.fixture()
        with patch.object(patcher, 'Package', side_effect=package):
            timing = patcher.MontageTiming(data)
            for duration in (0, -1, math.nan, math.inf):
                with self.subTest(duration=duration), self.assertRaises(patcher.PatchError):
                    timing.retime(duration)
            with self.assertRaises(patcher.PatchError):
                patcher.MontageTiming(data[:-5])

    def test_cross_clip_notify_duration_follows_both_endpoints(self):
        data, package = self.fixture(count=2, cross=True)
        with patch.object(patcher, 'Package', side_effect=package):
            after = patcher.MontageTiming(patcher.MontageTiming(data).retime([2, 4]))
            event = after.children(after.root, 'Notifies', 'ArrayProperty')[0]
            self.assertEqual(after.scalar(event, 'LinkValue', 'FloatProperty'), 1.75)
            self.assertEqual(after.scalar(event, 'Duration', 'FloatProperty'), 0.75)

    def test_native_playback_rate_is_retained_when_clips_change_length(self):
        data, package = self.fixture(count=2, rate=1.5)
        with patch.object(patcher, 'Package', side_effect=package):
            after = patcher.MontageTiming(patcher.MontageTiming(data).retime([2, 4]))
            self.assertAlmostEqual(after.length, 4)
            self.assertAlmostEqual(after.starts[1], 2 / 1.5)
            self.assertEqual(after.rates, [1.5, 1.5])

    def overlap_map(self, data=None):
        return patcher.StageTimeMap(4, 3.5, [
            {'stage': 'remove_mag', 'source': [0, 2], 'target': [0, 2]},
            {'stage': 'insert_mag', 'source': [2, 4], 'target': [1.5, 3.5]},
        ], source_package_digest=hashlib.sha256(data).hexdigest() if data is not None else None)

    def test_stage_map_preserves_source_stage_event_times_instead_of_scaling_the_whole_clip(self):
        data, package = self.fixture()
        with patch.object(patcher, 'Package', side_effect=package):
            before = patcher.MontageTiming(data)
            output = before.retime(3.5, stage_maps=[self.overlap_map(data)])
            after = patcher.MontageTiming(output)
            proportional = patcher.MontageTiming(before.retime(3.5))
            event = after.children(after.root, 'Notifies', 'ArrayProperty')[0]
            old_event = proportional.children(proportional.root, 'Notifies', 'ArrayProperty')[0]
            self.assertEqual(after.scalar(event, 'LinkValue', 'FloatProperty'), 1.5)
            self.assertEqual(after.scalar(event, 'Duration', 'FloatProperty'), 0.5)
            self.assertEqual(proportional.scalar(old_event, 'LinkValue', 'FloatProperty'), 1.3125)
            section = after.children(after.root, 'CompositeSections', 'ArrayProperty')[0]
            self.assertEqual(after.scalar(section, 'LinkValue', 'FloatProperty'), 0.5)
            self.assertEqual(after.reference_paths(), before.reference_paths())
            self.assertEqual(before.data, data)
            self.assertEqual(before.retime(3.5, stage_maps=[self.overlap_map(data)]), output)

    def test_stage_map_handles_native_rates_and_notify_states_crossing_native_clips(self):
        for rate in (1, 1.5):
            with self.subTest(rate=rate):
                data, package = self.fixture(count=2, rate=rate, cross=True)
                identity = patcher.StageTimeMap(4, 4, [
                    {'stage': 'renewal', 'source': [0, 4], 'target': [0, 4]}],
                    source_package_digest=hashlib.sha256(data).hexdigest())
                with patch.object(patcher, 'Package', side_effect=package):
                    after = patcher.MontageTiming(patcher.MontageTiming(data).retime(
                        [3.5, 4], stage_maps=[self.overlap_map(data), identity]))
                    event = after.children(after.root, 'Notifies', 'ArrayProperty')[0]
                    self.assertAlmostEqual(after.scalar(event, 'LinkValue', 'FloatProperty'), 3 / rate, places=6)
                    self.assertAlmostEqual(after.scalar(event, 'Duration', 'FloatProperty'), 1 / rate, places=6)
                    self.assertAlmostEqual(after.starts[1], 3.5 / rate, places=6)
                    self.assertEqual(after.rates, [rate, rate])

    def test_unmapped_ambiguous_and_reversed_notify_times_block_without_changing_bytes(self):
        gap = patcher.StageTimeMap(4, 3.5, [
            {'stage': 'remove_mag', 'source': [0, 1.4], 'target': [0, 1.4]},
            {'stage': 'insert_mag', 'source': [2, 4], 'target': [1.5, 3.5]},
        ])
        for options, mapping, message in (
                ({}, gap, 'unmapped'),
                ({'event_start': 2}, self.overlap_map(), 'ambiguous'),
                ({'event_start': 1.9, 'event_end': 2.1}, self.overlap_map(), 'reverses or collapses'),
                ({'event_start': 1.75, 'event_end': 2.25}, self.overlap_map(), 'reverses or collapses')):
            with self.subTest(options=options, message=message):
                data, package = self.fixture(**options)
                original = bytes(data)
                mapping.source_package_digest = hashlib.sha256(data).hexdigest()
                with patch.object(patcher, 'Package', side_effect=package):
                    with self.assertRaisesRegex(patcher.PatchError, message):
                        patcher.MontageTiming(data).retime(3.5, stage_maps=[mapping])
                self.assertEqual(data, original)

    def test_stage_mapping_requires_valid_ranges_and_matching_clip_durations(self):
        for stages in (
                [], [{'stage': 'missing', 'source': [0, 4]}],
                [{'stage': 'bad', 'source': [0, math.nan], 'target': [0, 3.5]}],
                [{'stage': 'bad', 'source': [0, 5], 'target': [0, 3.5]}],
                [{'stage': 'bad', 'source': [0, 4], 'target': [0, 4]}],
                [{'stage': 'bad', 'source': [2, 1], 'target': [0, 3.5]}],
                [{'stage': 'first', 'source': [0, 3], 'target': [0, 2]},
                 {'stage': 'second', 'source': [2, 4], 'target': [1.5, 3.5]}]):
            with self.subTest(stages=stages), self.assertRaises(patcher.PatchError):
                patcher.StageTimeMap(4, 3.5, stages)
        data, package = self.fixture()
        with patch.object(patcher, 'Package', side_effect=package):
            before = patcher.MontageTiming(data)
            for maps in ([], [None], [self.overlap_map(), self.overlap_map()]):
                with self.subTest(maps=maps), self.assertRaises(patcher.PatchError):
                    before.retime(3.5, stage_maps=maps)
            with self.assertRaisesRegex(patcher.PatchError, 'target duration'):
                before.retime(3, stage_maps=[self.overlap_map(data)])
            with self.assertRaisesRegex(patcher.PatchError, 'fingerprint'):
                before.retime(3.5, stage_maps=[self.overlap_map()])
            after = patcher.MontageTiming(before.retime(3.5, stage_maps=[self.overlap_map(data)]))
            with self.assertRaisesRegex(patcher.PatchError, 'source duration'):
                after.retime(3.5, stage_maps=[self.overlap_map(data)])

    def test_equal_duration_stage_mapping_still_retimes_internal_events(self):
        data, package = self.fixture()
        mapping = patcher.StageTimeMap(4, 4, [
            {'stage': 'remove_mag', 'source': [0, 2], 'target': [0, 1.5]},
            {'stage': 'insert_mag', 'source': [2, 4], 'target': [1, 4]},
        ], source_package_digest=hashlib.sha256(data).hexdigest())
        with patch.object(patcher, 'Package', side_effect=package):
            after = patcher.MontageTiming(patcher.MontageTiming(data).retime(4, stage_maps=[mapping]))
            event = after.children(after.root, 'Notifies', 'ArrayProperty')[0]
            self.assertEqual(after.length, 4)
            self.assertEqual(after.scalar(event, 'LinkValue', 'FloatProperty'), 1.125)
            self.assertEqual(after.scalar(event, 'Duration', 'FloatProperty'), 0.625)
            with self.assertRaisesRegex(patcher.PatchError, 'fingerprint'):
                after.retime(4, stage_maps=[mapping])

    def test_zero_overlap_shared_boundary_maps_without_changing_the_package(self):
        data, package = self.fixture(event_start=2)
        mapping = patcher.StageTimeMap(4, 4, [
            {'stage': 'remove_mag', 'source': [0, 2], 'target': [0, 2]},
            {'stage': 'insert_mag', 'source': [2, 4], 'target': [2, 4]},
        ], source_package_digest=hashlib.sha256(data).hexdigest())
        with patch.object(patcher, 'Package', side_effect=package):
            self.assertEqual(patcher.MontageTiming(data).retime(4, stage_maps=[mapping]), data)

    def test_stage_map_cannot_reverse_montage_section_order(self):
        data, package = self.fixture(sections=[(1.9, 0), (2.1, 0)])
        with patch.object(patcher, 'Package', side_effect=package):
            with self.assertRaisesRegex(patcher.PatchError, 'section order'):
                patcher.MontageTiming(data).retime(3.5, stage_maps=[self.overlap_map(data)])

    def test_explicit_notify_positions_move_state_across_clips_without_changing_payload(self):
        data, package = self.fixture(count=2, rate=1.5)
        digest = hashlib.sha256(data).hexdigest()
        with patch.object(patcher, 'Package', side_effect=package):
            before = patcher.MontageTiming(data)
            output = before.retime([4, 4], event_positions=[{'start': 2, 'end': 3}],
                                   source_package_digest=digest)
            after = patcher.MontageTiming(output)
            event, end = after.events[0]
            self.assertEqual(after.scalar(event, 'LinkValue', 'FloatProperty'), 2)
            self.assertEqual(after.scalar(end, 'LinkValue', 'FloatProperty'), 3)
            self.assertEqual(after.scalar(event, 'SegmentIndex', 'IntProperty'), 0)
            self.assertEqual(after.scalar(end, 'SegmentIndex', 'IntProperty'), 1)
            self.assertEqual(after.scalar(event, 'Duration', 'FloatProperty'), 1)
            self.assertEqual(after.scalar(event, 'NotifyName', 'NameProperty'), 'WeaponAction')
            self.assertEqual(after.scalar(event, 'Notify', 'ObjectProperty'), 3)
            self.assertEqual(after.reference_paths(), before.reference_paths())
            self.assertEqual(before.data, data)
            with self.assertRaisesRegex(patcher.PatchError, 'fingerprint'):
                after.retime([4, 4], event_positions=[{'start': 2, 'end': 3}],
                             source_package_digest=digest)

    def test_timeline_snapshot_records_original_montage_and_event_identity(self):
        data, package = self.fixture(count=2, rate=1.5, cross=True)
        with patch.object(patcher, 'Package', side_effect=package):
            snapshot = patcher.MontageTiming(data).timeline_snapshot()
        self.assertEqual(snapshot['source_package_digest'], hashlib.sha256(data).hexdigest())
        self.assertEqual(snapshot['unit'], 'seconds')
        self.assertEqual([segment['sequence'] for segment in snapshot['segments']],
                         ['/TestMod/Sequence', '/TestMod/Sequence'])
        self.assertAlmostEqual(snapshot['segments'][1]['start'], 4 / 1.5, places=6)
        self.assertEqual(snapshot['events'][0]['index'], 0)
        self.assertEqual(snapshot['events'][0]['name'], 'WeaponAction')
        self.assertAlmostEqual(snapshot['events'][0]['start'], 3.5 / 1.5, places=6)
        self.assertAlmostEqual(snapshot['events'][0]['end'], 4.5 / 1.5, places=6)

    def test_explicit_notify_positions_require_complete_valid_fingerprinted_edits(self):
        for options in ({}, {'event_start': 2, 'event_end': 2}):
            with self.subTest(options=options):
                data, package = self.fixture(**options)
                digest = hashlib.sha256(data).hexdigest()
                with patch.object(patcher, 'Package', side_effect=package):
                    timing = patcher.MontageTiming(data)
                    for positions in ([], [{}], [{'start': math.nan, 'end': None}],
                                      [{'start': 5, 'end': None}],
                                      [{'start': 1, 'end': 1}]):
                        with self.subTest(positions=positions), self.assertRaises(patcher.PatchError):
                            timing.retime(4, event_positions=positions, source_package_digest=digest)
                    valid = [{'start': 1, 'end': 2 if not options else None}]
                    with self.assertRaisesRegex(patcher.PatchError, 'fingerprint'):
                        timing.retime(4, event_positions=valid)
                    after = patcher.MontageTiming(timing.retime(
                        4, event_positions=valid, source_package_digest=digest))
                    self.assertEqual(after.scalar(after.events[0][0], 'LinkValue', 'FloatProperty'), 1)
                    self.assertEqual(timing.data, data)


if __name__ == '__main__':
    unittest.main()
