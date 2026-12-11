"""Blender --background --factory-startup --python-exit-code 1 --python this_file."""

import json
import math
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import uuid
from types import SimpleNamespace

import bpy
from mathutils import Matrix, Quaternion

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import stalker2_arsenal as addon
from stalker2_arsenal import animation_variants as av
from stalker2_arsenal import animation_families as families
from stalker2_arsenal import variant_editor as editor
from stalker2_arsenal import export_animation as export
from stalker2_arsenal.animation_cache import AnimationCache, action_data


class AnimationVariantsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registered_here = not hasattr(bpy.types.Scene, 'arsenal_variants')
        if cls.registered_here:
            addon.register()

    @classmethod
    def tearDownClass(cls):
        if cls.registered_here:
            addon.unregister()

    def setUp(self):
        bpy.ops.object.armature_add()
        self.rig = bpy.context.object
        bpy.ops.object.mode_set(mode='EDIT')
        root = self.rig.data.edit_bones[0]
        root.name = 'root'
        root.head, root.tail = (0, 0, 0), (1, 1, 0)
        child = self.rig.data.edit_bones.new('hand')
        child.head, child.tail, child.parent = (1, 1, 0), (2, 1, 1), root
        bpy.ops.object.mode_set(mode='OBJECT')
        for bone in self.rig.pose.bones:
            bone.rotation_mode = 'QUATERNION'
        self.state = bpy.context.scene.arsenal_variants
        self.state.enabled = False
        self.state.variants.clear()
        self.state.offsets.clear()
        self.state.rows.clear()
        self.initial_actions = set(bpy.data.actions)
        self.reference = self.action('idle', 0)
        self.alternate = self.action('idleaim', 2)
        self.source = self.action('shoot', 0, motion=10)
        self.offset = self.state.offsets.add()
        self.offset.name = 'Aim'
        self.offset.source, self.offset.target = self.reference, self.alternate
        av.compute_offset(self.rig, self.offset)
        self.variant = self.definition('shootaim')
        self.variant.offset_name = self.offset.name
        self.rig.animation_data.action = self.source
        self.rig.animation_data.action_slot = av.slot_for(self.source, self.rig)

    def tearDown(self):
        av.clear_previews(bpy.context.scene)
        self.state.variants.clear()
        self.state.offsets.clear()
        self.state.rows.clear()
        data = self.rig.data
        bpy.data.objects.remove(self.rig, do_unlink=True)
        bpy.data.armatures.remove(data)
        for action in set(bpy.data.actions) - self.initial_actions:
            bpy.data.actions.remove(action)

    def action(self, name, offset, motion=0):
        action = bpy.data.actions.new(name)
        self.rig.animation_data_create()
        self.rig.animation_data.action = action
        for frame, x in ((1, offset), (11, offset + motion)):
            for bone in self.rig.pose.bones:
                bone.matrix_basis = Matrix.Identity(4)
                bone.location.x = x
                bone['IK_FK'] = 1.0
                for prop in ('location', 'rotation_quaternion', 'scale', '["IK_FK"]'):
                    bone.keyframe_insert(prop, frame=frame)
        for curve in av.curves_for(action, self.rig).values():
            for key in curve.keyframe_points:
                key.interpolation = 'LINEAR'
        return action

    def definition(self, name):
        item = self.state.variants.add()
        item.uid, item.name, item.source = uuid.uuid4().hex, name, self.source
        return item

    def test_pose_transition_blends_shortest_rotation_and_preserves_authored_actions(self):
        bone = self.rig.pose.bones['hand']
        for action, angle in ((self.reference, 178), (self.alternate, -178)):
            self.rig.animation_data.action = action
            bone.rotation_quaternion = Quaternion((0, 0, 1), math.radians(angle))
            bone.keyframe_insert('rotation_quaternion', frame=1)
        before = [action_data(action, av.slot_for(action, self.rig))
                  for action in (self.reference, self.alternate)]
        result, slot = av.pose_transition(self.rig, 'idle_to_idle_aim',
                                          (self.reference, self.alternate), 10)
        try:
            self.assertEqual(tuple(result.frame_range), (1, 11))
            self.assertAlmostEqual(self.location(result, 1).x, 0)
            self.assertAlmostEqual(self.location(result, 6).x, 1)
            self.assertAlmostEqual(self.location(result, 11).x, 2)
            curves = {(curve.data_path, curve.array_index): curve
                      for curve in export.action_slot_curves(result, slot)}
            rotation = av.basis_at(bone, curves, 6).to_quaternion()
            self.assertAlmostEqual(abs(rotation.angle), math.pi, places=4)
            self.assertEqual([action_data(action, av.slot_for(action, self.rig))
                              for action in (self.reference, self.alternate)], before)
        finally:
            bpy.data.actions.remove(result)

    def test_transition_resolution_uses_native_timing_and_cleans_temporary_action(self):
        scene = bpy.context.scene
        recipe = families.PlannedTransition('idle_to_idle_aim', (self.reference, self.alternate))
        outputs = [('player', 'native_player.fbx', 'player.fbx'), ('weapon', 'native_weapon.fbx', 'weapon.fbx')]
        before = set(bpy.data.actions)
        fps = scene.render.fps / scene.render.fps_base
        with patch.object(export, 'fbx_take_duration', return_value=10 / fps):
            with av.resolved_plans(scene, self.rig, [(recipe, None, outputs)]) as resolved:
                self.assertEqual(tuple(resolved[0][0].frame_range), (1, 11))
                self.rig.animation_data.action = resolved[0][0]
        self.assertEqual(set(bpy.data.actions), before)
        self.assertEqual(self.rig.animation_data.action, self.source)
        with patch.object(export, 'fbx_take_duration', side_effect=[10 / fps, 11 / fps]):
            with self.assertRaisesRegex(export.RecipeSkipped, 'timing differs'):
                with av.resolved_plans(scene, self.rig, [(recipe, None, outputs)]):
                    self.fail('Mismatched native transition durations must not be generated')
        self.assertEqual(set(bpy.data.actions), before)

    def test_generated_pose_transition_fbx_round_trip(self):
        scene = bpy.context.scene
        scene.frame_start, scene.frame_end = 1, 11
        recipe = families.PlannedTransition('idle_to_idle_aim', (self.reference, self.alternate))
        mapping = [(bone.name, bone.name, 'rot_loc') for bone in self.rig.pose.bones]
        with tempfile.TemporaryDirectory() as output:
            donor = str(Path(output) / 'donor.fbx')
            player, weapon = str(Path(output) / 'player.fbx'), str(Path(output) / 'weapon.fbx')
            export.export_fbx(bpy.context, self.rig, donor)
            before = set(bpy.data.actions)
            with patch.object(export, 'resolve_animation_mapping', return_value=(mapping, [])):
                written, failures = export.run_exports(bpy.context, self.rig, self.rig, [
                    (recipe, None, [('player', donor, player), ('weapon', donor, weapon)])])
            self.assertEqual(failures, [])
            self.assertEqual(written, [player, weapon])
            self.assertEqual(set(bpy.data.actions), before)
            objects, actions, rig, action = export.importer._import_fbx(player)
            try:
                start = int(action.frame_range[0])
                points = []
                for frame in (start, start + 5, start + 10):
                    scene.frame_set(frame)
                    points.append((rig.matrix_world @ rig.pose.bones['hand'].matrix).translation.copy())
                length = (points[2] - points[0]).length
                self.assertGreater(length, 0)
                self.assertAlmostEqual((points[1] - points[0]).length / length, 0.5, places=4)
            finally:
                export.importer._remove_imported(objects, actions)
            self.assertEqual(set(bpy.data.actions), before)

    def location(self, action, frame, bone='hand'):
        # Generated actions are intentionally rejected as authored inputs.
        slot = export.rig_action_slot(action, self.rig)
        curves = {(curve.data_path, curve.array_index): curve for curve in export.action_slot_curves(action, slot)}
        return av.basis_at(self.rig.pose.bones[bone], curves, frame).translation

    def test_single_frame_pose_exports_an_animated_hold_without_changing_source(self):
        for curve in av.curves_for(self.alternate, self.rig).values():
            for key in list(curve.keyframe_points):
                if key.co.x != 1:
                    curve.keyframe_points.remove(key, fast=True)
            curve.update()
        self.assertEqual(tuple(self.alternate.frame_range), (1, 1))
        before = action_data(self.alternate, av.slot_for(self.alternate, self.rig))
        expected = (self.rig.data.bones['root'].matrix_local @ Matrix.Translation((2, 0, 0))).translation
        mapping = [(bone.name, bone.name, 'rot_loc') for bone in self.rig.pose.bones]
        with tempfile.TemporaryDirectory() as output:
            donor = str(Path(output) / 'donor.fbx')
            player, weapon = str(Path(output) / 'player.fbx'), str(Path(output) / 'weapon.fbx')
            bpy.context.scene.frame_start, bpy.context.scene.frame_end = 1, 11
            export.export_fbx(bpy.context, self.rig, donor)
            with patch.object(export, 'resolve_animation_mapping', return_value=(mapping, [])):
                written, failures = export.run_exports(bpy.context, self.rig, self.rig, [
                    (self.alternate, av.slot_for(self.alternate, self.rig),
                     [('player', donor, player), ('weapon', donor, weapon)])])
            self.assertEqual(failures, [])
            self.assertEqual(written, [player, weapon])
            for path in (player, weapon):
                objects, actions, rig, action = export.importer._import_fbx(path)
                try:
                    self.assertAlmostEqual(action.frame_range[1] - action.frame_range[0], 1)
                    for frame in action.frame_range:
                        bpy.context.scene.frame_set(int(frame))
                        actual = (rig.matrix_world @ rig.pose.bones['root'].matrix).translation
                        self.assertLess((actual - expected).length, 1e-4)
                finally:
                    export.importer._remove_imported(objects, actions)
        self.assertEqual(action_data(self.alternate, av.slot_for(self.alternate, self.rig)), before)

    def test_control_local_delta_and_source_immutability(self):
        before = action_data(self.source, av.slot_for(self.source, self.rig))
        pose = [bone.matrix_basis.copy() for bone in self.rig.pose.bones]
        generated, _slot = av.generate(self.state, self.variant, self.rig)
        self.assertAlmostEqual(self.location(generated, 4.25).x, 5.25)
        self.assertEqual(self.rig.animation_data.action, self.source)
        self.assertEqual(action_data(self.source, av.slot_for(self.source, self.rig)), before)
        for bone, matrix in zip(self.rig.pose.bones, pose):
            self.assertEqual(bone.matrix_basis, matrix)
        self.assertNotIn(generated, export.exportable_actions(self.rig))
        self.assertTrue(generated.get(av.SIGNATURE))
        self.assertFalse(self.source.get(av.GENERATED))

    def test_inert_weight_lock_metadata_does_not_block_recipes_or_change_source_keys(self):
        bone = self.rig.pose.bones['hand']
        self.rig.animation_data.action = self.reference
        bone['lockInfluenceWeights'] = False
        bone.keyframe_insert('["lockInfluenceWeights"]', frame=1)
        actions = (self.reference, self.alternate, self.source)
        before = [action_data(action, av.slot_for(action, self.rig)) for action in actions]
        generated = []
        try:
            av.compute_offset(self.rig, self.offset)
            generated.append(av.generate(self.state, self.variant, self.rig))
            self.assertAlmostEqual(self.location(generated[-1][0], 4.25).x, 5.25)
            generated.append(av.pose_transition(self.rig, 'idle_to_idleaim',
                                                (self.reference, self.alternate), 10))
            self.assertAlmostEqual(self.location(generated[-1][0], 11).x, 2)
            generated.append(av.compose_stages(self.rig, 'reload', (self.reference, self.alternate)))
            self.assertAlmostEqual(self.location(generated[-1][0], 21).x, 2)
            self.assertEqual([action_data(action, av.slot_for(action, self.rig))
                              for action in actions], before)
        finally:
            for action, _slot in generated:
                bpy.data.actions.remove(action)

    def test_driver_used_weight_lock_remains_a_mode_and_invalidates_offset(self):
        bone = self.rig.pose.bones['hand']
        self.rig.animation_data.action = self.reference
        bone['lockInfluenceWeights'] = False
        bone.keyframe_insert('["lockInfluenceWeights"]', frame=1)
        external = bpy.data.objects.new('Metadata driver user', None)
        bpy.context.scene.collection.objects.link(external)
        self.addCleanup(bpy.data.objects.remove, external, do_unlink=True)
        for owner in (self.rig, external):
            with self.subTest(owner=owner.name):
                av.compute_offset(self.rig, self.offset)
                curve = owner.driver_add('location', 0)
                variable = curve.driver.variables.new()
                variable.type = 'SINGLE_PROP'
                variable.targets[0].id = self.rig
                variable.targets[0].data_path = bone.path_from_id('["lockInfluenceWeights"]')
                curve.driver.expression = variable.name
                try:
                    with self.assertRaisesRegex(ValueError, 'Recompute Pose Offset'):
                        av.validate_variant(self.state, self.variant, self.rig)
                    with self.assertRaisesRegex(ValueError, 'lockInfluenceWeights'):
                        av.compute_offset(self.rig, self.offset)
                finally:
                    owner.driver_remove('location', 0)

    def test_other_custom_controls_still_require_matching_keys(self):
        bone = self.rig.pose.bones['hand']
        self.rig.animation_data.action = self.reference
        bone['grip_strength'] = 0.0
        bone.keyframe_insert('["grip_strength"]', frame=1)
        with self.assertRaisesRegex(ValueError, 'grip_strength'):
            av.compute_offset(self.rig, self.offset)

    def test_stage_composition_preserves_sources_and_joins(self):
        insert = self.action('insert_mag', 10, motion=4)
        rack = self.action('bolt_rack', 14, motion=4)
        stages = (self.source, insert, rack)
        before = [action_data(action, av.slot_for(action, self.rig)) for action in stages]
        existing = set(bpy.data.actions)
        generated, _slot = av.compose_stages(self.rig, 'reload', stages)
        try:
            self.assertEqual(tuple(generated.frame_range), (1, 31))
            for frame, expected in ((1, 0), (6, 5), (11, 10), (16, 12), (21, 14), (31, 18)):
                self.assertAlmostEqual(self.location(generated, frame).x, expected)
            self.assertEqual(set(bpy.data.actions), existing | {generated})
            self.assertEqual([action_data(action, av.slot_for(action, self.rig)) for action in stages], before)
            self.assertNotIn(generated, export.exportable_actions(self.rig))
        finally:
            bpy.data.actions.remove(generated)

    def test_stage_composition_blends_joins_without_changing_sources(self):
        insert = self.action('insert_mag', 9, motion=4)
        existing = set(bpy.data.actions)
        before = [action_data(action, av.slot_for(action, self.rig)) for action in (self.source, insert)]
        result, _slot = av.compose_stages(self.rig, 'reload', (self.source, insert))
        try:
            self.assertEqual(tuple(result.frame_range), (1, 21))
            for frame, expected in ((10, 9), (11, 9.5), (12, 9.4), (21, 13)):
                self.assertAlmostEqual(self.location(result, frame).x, expected, places=4)
            self.assertEqual([action_data(action, av.slot_for(action, self.rig))
                              for action in (self.source, insert)], before)
        finally:
            bpy.data.actions.remove(result)
        self.assertEqual(set(bpy.data.actions), existing)
        insert.use_frame_range = True
        insert.frame_end = 10.1
        with self.assertRaisesRegex(ValueError, 'quarter-frame'):
            av.compose_stages(self.rig, 'reload', (insert,))
        self.assertEqual(set(bpy.data.actions), existing)

    def test_stage_provenance_records_ranges_and_detects_changed_authored_channels(self):
        insert = self.action('insert_mag', 10, motion=4)
        stages = (self.source, insert)
        before = [action_data(action, av.slot_for(action, self.rig)) for action in stages]
        result, _slot = av.compose_stages(self.rig, 'reload', stages)
        try:
            timeline = json.loads(result[av.TIMELINE])
            self.assertEqual(timeline['unit'], 'frames')
            render = bpy.context.scene.render
            self.assertEqual(timeline['fps'], render.fps / render.fps_base)
            self.assertEqual([stage['source_frames'] for stage in timeline['stages']], [[1, 11], [1, 11]])
            self.assertEqual([stage['output_frames'] for stage in timeline['stages']], [[1, 11], [11, 21]])
            self.assertEqual(timeline['stages'][-1]['output_frames'][-1], result.frame_range[1])
            self.assertEqual([stage['action_signature'] for stage in timeline['stages']],
                             [av.digest(data) for data in before])
            self.assertEqual([action_data(action, av.slot_for(action, self.rig)) for action in stages], before)
            self.assertTrue(all(av.TIMELINE not in action for action in stages))
            curve = av.curves_for(insert, self.rig)[self.rig.pose.bones['hand'].path_from_id('location'), 0]
            curve.keyframe_points[-1].co.y += 1
            self.assertNotEqual(timeline['stages'][1]['action_signature'],
                                av.digest(action_data(insert, av.slot_for(insert, self.rig))))
        finally:
            bpy.data.actions.remove(result)

    def test_explicit_stage_timeline_stretches_motion_and_holds_gaps(self):
        insert = self.action('insert_mag', 10, motion=4)
        stages = (self.source, insert)
        before = [action_data(action, av.slot_for(action, self.rig)) for action in stages]
        result, _slot = av.compose_stages(
            self.rig, 'reload_tactical', stages, layout=[(0, 20), (24, 34)], end_frame=38)
        try:
            self.assertEqual(tuple(result.frame_range), (1, 39))
            for frame, expected in ((1, 0), (11, 5), (21, 10), (23, 10),
                                    (25, 10), (30, 12), (35, 14), (39, 14)):
                self.assertAlmostEqual(self.location(result, frame).x, expected, places=4)
            timeline = json.loads(result[av.TIMELINE])
            self.assertEqual([stage['output_frames'] for stage in timeline['stages']],
                             [[1, 21], [25, 35]])
            self.assertEqual([action_data(action, av.slot_for(action, self.rig)) for action in stages], before)
        finally:
            bpy.data.actions.remove(result)

    def test_gap_blends_by_default_and_outgoing_clip_can_hold_its_end_pose(self):
        insert = self.action('insert_mag', 20, motion=4)
        stages = (self.source, insert)
        before = [action_data(action, av.slot_for(action, self.rig)) for action in stages]
        signatures = []
        for holds in (None, [True, False], [False, True]):
            result, _slot = av.compose_stages(
                self.rig, 'gap', stages, layout=[(2, 12), (16, 26)], end_frame=28,
                hold_end_poses=holds)
            try:
                # Sources meet at 10 and 20; the gap is output frames 13 through 17.
                for frame, expected in ((1, 0), (3, 0), (13, 10), (14, 11.5625),
                                        (15, 15), (16, 18.4375), (17, 20), (27, 24), (29, 24)):
                    if holds == [True, False] and 13 < frame < 17:
                        expected = 10
                    self.assertAlmostEqual(self.location(result, frame).x, expected, places=4)
                signatures.append(result[av.SIGNATURE])
            finally:
                bpy.data.actions.remove(result)
        self.assertNotEqual(signatures[0], signatures[1])
        self.assertEqual([action_data(action, av.slot_for(action, self.rig)) for action in stages], before)

    def test_initial_timeline_fits_the_donor_duration_proportionally(self):
        layout = av.fit_stage_layout([10, 20], 42)
        self.assertEqual(layout, [(0, 14), (14, 42)])
        self.assertEqual(av.fit_stage_layout([3, 3, 3], 10),
                         [(0, 3.25), (3.25, 6.75), (6.75, 10)])
        for durations, end in (([], 42), ([0, 1], 42), ([1, math.nan], 42),
                               ([1, 1], 0), ([1, 1], 42.5), ([0.001, 1000], 1)):
            with self.subTest(durations=durations, end=end), self.assertRaises(ValueError):
                av.fit_stage_layout(durations, end)

    def test_explicit_stage_timeline_blends_full_overlaps_and_rejects_invalid_layouts(self):
        insert = self.action('insert_mag', 10, motion=4)
        stages = (self.source, insert)
        result, _slot = av.compose_stages(
            self.rig, 'reload_tactical', stages, layout=[(0, 10), (6, 16)], end_frame=16)
        try:
            for frame, expected in ((7, 6), (9, 9.4), (11, 11.6), (17, 14)):
                self.assertAlmostEqual(self.location(result, frame).x, expected, places=4)
        finally:
            bpy.data.actions.remove(result)
        for layout, end in (([(0, 10), (8, 17)], 16),
                            ([(0, 10), (8.1, 16)], 16), ([(0, 10)], 16)):
            with self.subTest(layout=layout), self.assertRaises(ValueError):
                av.compose_stages(self.rig, 'reload_tactical', stages, layout=layout, end_frame=end)
        for actions, layout, end, samples in (
                (stages, [(0, 10), (4, 8)], 16, ((1, 0), (5, 4), (7, 9), (9, 14), (17, 14))),
                ((self.source, insert, self.source), [(0, 10), (4, 14), (8, 18)], 18,
                 ((10, 10.979423868), (11, 9.703703704), (15, 6), (19, 10)))):
            result, _slot = av.compose_stages(self.rig, 'reload', actions, layout=layout, end_frame=end)
            try:
                for frame, expected in samples:
                    self.assertAlmostEqual(self.location(result, frame).x, expected, places=4)
            finally:
                bpy.data.actions.remove(result)
        path = self.rig.pose.bones['hand'].path_from_id('["IK_FK"]')
        curve = av.curves_for(insert, self.rig)[path, 0]
        for point in curve.keyframe_points:
            point.co.y = 0
        existing = set(bpy.data.actions)
        with self.assertRaisesRegex(ValueError, 'overlapping stages change a mode'):
            av.compose_stages(self.rig, 'reload', stages, layout=[(0, 10), (6, 16)], end_frame=16)
        self.assertEqual(set(bpy.data.actions), existing)

    def test_stage_composition_accepts_sparse_transform_channels(self):
        insert = self.action('insert_mag', 10, motion=4)
        slot = av.slot_for(insert, self.rig)
        bag = insert.layers[0].strips[0].channelbag(slot)
        path = self.rig.pose.bones['hand'].path_from_id('scale')
        bag.fcurves.remove(bag.fcurves.find(path, index=0))
        existing = set(bpy.data.actions)
        result, result_slot = av.compose_stages(self.rig, 'reload', (self.source, insert))
        try:
            curves = {(curve.data_path, curve.array_index): curve
                      for curve in export.action_slot_curves(result, result_slot)}
            self.assertEqual(curves[path, 0].evaluate(16), 1)
            self.assertAlmostEqual(self.location(result, 16).x, 12)
        finally:
            bpy.data.actions.remove(result)
        self.assertEqual(set(bpy.data.actions), existing)

    def test_stage_reference_preserves_body_calibration_in_sparse_magazine_clips(self):
        insert = self.action('insert_mag', 10, motion=4)
        reference = self.action('calibrated_idle', 4, motion=2)
        self.rig.animation_data.action = reference
        self.rig.pose.bones['root']['IK_FK'] = 0
        self.rig.pose.bones['root'].keyframe_insert('["IK_FK"]', frame=1)
        self.rig.pose.bones['hand'].location.y = 3
        self.rig.pose.bones['hand'].keyframe_insert('location', index=1, frame=1)
        for action in (self.source, insert):
            slot = av.slot_for(action, self.rig)
            bag = action.layers[0].strips[0].channelbag(slot)
            for curve in list(bag.fcurves):
                if curve.data_path.startswith('pose.bones["root"]'):
                    bag.fcurves.remove(curve)
                elif curve.data_path == self.rig.pose.bones['hand'].path_from_id('location') and curve.array_index == 1:
                    bag.fcurves.remove(curve)
        actions = (self.source, insert, reference)
        before = [action_data(action, av.slot_for(action, self.rig)) for action in actions]
        result, slot = av.compose_stages(self.rig, 'reload', actions[:2], reference=reference)
        try:
            curves = av.curves_for(result, self.rig, _source_slot=slot)
            path = self.rig.pose.bones['root'].path_from_id('location')
            for frame in (1, 6, 16, 21):
                self.assertAlmostEqual(curves[path, 0].evaluate(frame), 4)
            mode = self.rig.pose.bones['root'].path_from_id('["IK_FK"]')
            self.assertEqual(curves[mode, 0].evaluate(16), 0)
            self.assertAlmostEqual(self.location(result, 6).x, 5)
            self.assertAlmostEqual(self.location(result, 16).x, 12)
            hand_path = self.rig.pose.bones['hand'].path_from_id('location')
            self.assertAlmostEqual(curves[hand_path, 1].evaluate(16), 3)
            self.assertEqual([action_data(action, av.slot_for(action, self.rig)) for action in actions], before)
            self.assertEqual(json.loads(result[av.TIMELINE])['reference']['action'], reference.name)
            signature = result[av.SIGNATURE]
        finally:
            bpy.data.actions.remove(result)
        curve = av.curves_for(reference, self.rig)[path, 0]
        curve.keyframe_points[0].co.y += 1
        result, _slot = av.compose_stages(self.rig, 'reload', actions[:2], reference=reference)
        try:
            self.assertNotEqual(result[av.SIGNATURE], signature)
        finally:
            bpy.data.actions.remove(result)

    def test_stage_composition_rejects_incompatible_modes_and_fills_unkeyed_fk(self):
        insert = self.action('insert_mag', 10, motion=4)
        slot = av.slot_for(insert, self.rig)
        bag = insert.layers[0].strips[0].channelbag(slot)
        path = self.rig.pose.bones['hand'].path_from_id('["IK_FK"]')
        curve = bag.fcurves.find(path, index=0)
        for point in curve.keyframe_points:
            point.co.y = 0
        existing = set(bpy.data.actions)
        with self.assertRaisesRegex(ValueError, 'Key matching modes'):
            av.compose_stages(self.rig, 'reload', (self.source, insert))
        self.assertEqual(set(bpy.data.actions), existing)
        bag.fcurves.remove(curve)
        result, result_slot = av.compose_stages(self.rig, 'reload', (self.source, insert))
        try:
            curves = {(curve.data_path, curve.array_index): curve
                      for curve in export.action_slot_curves(result, result_slot)}
            self.assertEqual(curves[path, 0].evaluate(16), 1)
        finally:
            bpy.data.actions.remove(result)

    def test_stage_join_rejects_mode_changes_inside_the_blend_window(self):
        insert = self.action('insert_mag', 9, motion=4)
        path = self.rig.pose.bones['hand'].path_from_id('["IK_FK"]')
        curve = av.curves_for(insert, self.rig)[path, 0]
        curve.keyframe_points.insert(1.5, 0)
        existing = set(bpy.data.actions)
        with self.assertRaisesRegex(ValueError, 'blend window'):
            av.compose_stages(self.rig, 'reload', (self.source, insert))
        self.assertEqual(set(bpy.data.actions), existing)

    def test_stage_composition_handles_late_frame_ranges(self):
        source = self.source
        for curve in av.curves_for(source, self.rig).values():
            for key in curve.keyframe_points:
                key.co.x += 100
            curve.update()
        source.use_frame_range = True
        source.frame_end = 111
        source.frame_start = 101
        result, _slot = av.compose_stages(self.rig, 'reload', (source,))
        try:
            self.assertEqual(tuple(result.frame_range), (1, 11))
            self.assertAlmostEqual(self.location(result, 6).x, 5)
        finally:
            bpy.data.actions.remove(result)

    def test_stage_composition_unwraps_twist_without_changing_sources(self):
        bpy.ops.object.mode_set(mode='EDIT')
        bone = self.rig.data.edit_bones.new('upper_arm_ik.R')
        bone.tail = (0, 1, 0)
        bpy.ops.object.mode_set(mode='OBJECT')
        control = self.rig.pose.bones['upper_arm_ik.R']
        control.rotation_mode = 'XYZ'
        self.rig.animation_data.action = self.source
        for frame, angle in ((1, 0.1), (11, 0.1 + math.tau)):
            control.rotation_euler = (0, angle, 0)
            control.keyframe_insert('rotation_euler', frame=frame)
        before = action_data(self.source, av.slot_for(self.source, self.rig))
        generated, slot = av.compose_stages(self.rig, 'reload', (self.source,))
        try:
            curves = {(curve.data_path, curve.array_index): curve
                      for curve in export.action_slot_curves(generated, slot)}
            self.assertAlmostEqual(curves[control.path_from_id('rotation_euler'), 1].evaluate(6), 0.1, places=5)
            self.assertEqual(action_data(self.source, av.slot_for(self.source, self.rig)), before)
        finally:
            bpy.data.actions.remove(generated)

    def test_transition_ends_offset_and_middle_unchanged(self):
        self.variant.kind = 'TRANSITION'
        generated, _slot = av.generate(self.state, self.variant, self.rig)
        for frame, expected in ((1, 2), (1.5, 1.5), (2, 1), (6, 5), (10, 9), (11, 12)):
            self.assertAlmostEqual(self.location(generated, frame).x, expected, places=5)

    def test_internal_composed_source_slot_cannot_authorize_raw_actions_or_previews(self):
        slot = av.slot_for(self.source, self.rig)
        before = set(bpy.data.actions)
        for generated, recipe, raw in ((False, False, False), (True, False, False), (True, True, True)):
            with self.subTest(generated=generated, recipe=recipe, raw=raw):
                self.source[av.GENERATED] = generated
                self.source[av.RECIPE] = recipe
                self.source[export.importer.ACTION_MARKER] = raw
                with self.assertRaisesRegex(ValueError, 'validated generated recipe slot'):
                    av.generate(self.state, self.variant, self.rig, _source_slot=slot)
                self.assertEqual(set(bpy.data.actions), before)

    def test_fractional_clip_bounds_match_the_export_sample_grid(self):
        self.source.use_frame_range = True
        self.source.frame_start, self.source.frame_end = 1.5, 10.5
        generated, _slot = av.generate(self.state, self.variant, self.rig)
        self.assertEqual(tuple(generated.frame_range), (1.5, 10.5))
        for frame in (1, 1.25, 4.25, 10.75, 11):
            self.assertAlmostEqual(self.location(generated, frame).x, frame + 1, places=5)

    def test_stale_reference_or_rig_requires_recompute_without_leaks(self):
        before = set(bpy.data.actions)
        curve = next(iter(av.curves_for(self.alternate, self.rig).values()))
        curve.keyframe_points[0].co.y += 1
        with self.assertRaisesRegex(ValueError, 'Recompute'):
            av.generate(self.state, self.variant, self.rig)
        self.assertEqual(set(bpy.data.actions), before)
        av.compute_offset(self.rig, self.offset)
        self.rig.pose.bones['hand'].rotation_mode = 'XYZ'
        with self.assertRaisesRegex(ValueError, 'Recompute'):
            av.generate(self.state, self.variant, self.rig)

    def test_mid_action_mode_switch_rejected(self):
        curve = av.curves_for(self.source, self.rig)[self.rig.pose.bones['hand'].path_from_id('["IK_FK"]'), 0]
        curve.keyframe_points.insert(6, 0)
        with self.assertRaisesRegex(ValueError, 'Incompatible'):
            av.generate(self.state, self.variant, self.rig)

    def test_segment_preview_mapping_and_export_block(self):
        for name, frame in (('Rack:start', 4), ('Rack:end', 7)):
            self.source.pose_markers.new(name).frame = frame
        self.variant.kind, self.variant.segments = 'SEGMENT', 'Rack'
        generated, _slot = av.generate(self.state, self.variant, self.rig)
        self.assertEqual(tuple(generated.frame_range), (1, 8))
        self.assertAlmostEqual(self.location(generated, 3.75).x, 2.75)
        self.assertAlmostEqual(self.location(generated, 4).x, 6)
        self.assertAlmostEqual(self.location(generated, 8).x, 10)
        self.assertFalse(generated.pose_markers)
        self.state.enabled = self.variant.export_enabled = True
        with self.assertRaisesRegex(ValueError, 'preview-only'):
            av.enabled_variants(bpy.context.scene, self.rig)
        self.variant.segments = 'Rack,Rack'
        with self.assertRaisesRegex(ValueError, 'distinct'):
            av.generate(self.state, self.variant, self.rig)

    def test_explicit_replacement_and_opt_out(self):
        self.variant.name = self.source.name
        self.variant.export_enabled = True
        self.assertIn(self.source, av.planned_actions(bpy.context.scene, self.rig))
        self.state.enabled = True
        with self.assertRaisesRegex(ValueError, 'Explicitly'):
            av.planned_actions(bpy.context.scene, self.rig)
        self.variant.replace_authored = True
        plans = av.planned_actions(bpy.context.scene, self.rig)
        self.assertNotIn(self.source, plans)
        self.assertEqual(sum(isinstance(action, av.PlannedVariant) for action in plans), 1)
        duplicate = self.definition(self.variant.name)
        duplicate.offset_name, duplicate.export_enabled = self.offset.name, True
        with self.assertRaisesRegex(ValueError, 'Multiple'):
            av.enabled_variants(bpy.context.scene, self.rig)

    def test_generation_failure_and_consumer_failure_cleanup(self):
        before = set(bpy.data.actions)
        with patch.object(export, 'compose_transform', side_effect=RuntimeError('probe')):
            with self.assertRaisesRegex(RuntimeError, 'probe'):
                av.generate(self.state, self.variant, self.rig)
        self.assertEqual(set(bpy.data.actions), before)
        plans = [(av.PlannedVariant(self.variant), None, [])]
        with self.assertRaisesRegex(RuntimeError, 'consumer'):
            with av.resolved_plans(bpy.context.scene, self.rig, plans) as resolved:
                self.rig.animation_data.action = resolved[0][0]
                raise RuntimeError('consumer')
        self.assertEqual(set(bpy.data.actions), before)
        self.assertEqual(self.rig.animation_data.action, self.source)

    def test_interrupted_generation_cleans_temporary_actions(self):
        before = set(bpy.data.actions)
        with patch.object(export, 'compose_transform', side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                av.generate(self.state, self.variant, self.rig)
        self.assertEqual(set(bpy.data.actions), before)
        generated, slot = av.generate(self.state, self.variant, self.rig)
        self.definition('second')
        operator = SimpleNamespace(operation='ALL', recipe_name='')
        with patch.object(export, 'find_export_rig', return_value=(self.rig, None)), patch.object(
                av, 'generate', side_effect=[(generated, slot), KeyboardInterrupt]):
            with self.assertRaises(KeyboardInterrupt):
                editor.ARSENAL_OT_VariantPreview.execute(operator, bpy.context)
        self.assertEqual(set(bpy.data.actions), before)

    def test_deterministic_cache_data_and_rule_invalidation(self):
        first, first_slot = av.generate(self.state, self.variant, self.rig)
        second, second_slot = av.generate(self.state, self.variant, self.rig)
        self.assertNotEqual(first.name, second.name)
        self.assertEqual(action_data(first, first_slot), action_data(second, second_slot))
        self.variant.kind = 'TRANSITION'
        third, third_slot = av.generate(self.state, self.variant, self.rig)
        self.assertNotEqual(action_data(first, first_slot), action_data(third, third_slot))

    def test_reference_dependency_change_invalidates_even_if_first_pose_unchanged(self):
        first, _slot = av.generate(self.state, self.variant, self.rig)
        curve = av.curves_for(self.alternate, self.rig)[self.rig.pose.bones['root'].path_from_id('location'), 0]
        curve.keyframe_points[-1].co.y += 1
        av.compute_offset(self.rig, self.offset)
        second, _slot = av.generate(self.state, self.variant, self.rig)
        self.assertNotEqual(first[av.SIGNATURE], second[av.SIGNATURE])
        self.assertEqual(self.location(first, 4), self.location(second, 4))

    def test_pose_rotation_composition_with_quaternion_continuity(self):
        bone = self.rig.pose.bones['hand']
        curves = av.curves_for(self.alternate, self.rig)
        rotation = (math.cos(0.35), 0, 0, math.sin(0.35))
        for index, value in enumerate(rotation):
            curve = curves[bone.path_from_id('rotation_quaternion'), index]
            for key in curve.keyframe_points:
                key.co.y = value
        av.compute_offset(self.rig, self.offset)
        generated, _slot = av.generate(self.state, self.variant, self.rig)
        generated_curves = {(curve.data_path, curve.array_index): curve for curve in
                            export.action_slot_curves(generated, export.rig_action_slot(generated, self.rig))}
        source_curves = av.curves_for(self.source, self.rig)
        delta = Matrix(json.loads(self.offset.data)['deltas']['hand'])
        previous = None
        for frame in (1, 2.25, 4.5, 6, 9.75, 11):
            expected = delta @ av.basis_at(bone, source_curves, frame)
            actual = av.basis_at(bone, generated_curves, frame)
            self.assertLess(max(abs(actual[i][j] - expected[i][j]) for i in range(4) for j in range(4)), 1e-5)
            rotation = actual.to_quaternion()
            if previous:
                self.assertGreater(rotation.dot(previous), 0)
            previous = rotation

    def test_ik_snap_twist_is_unwrapped_before_variant_resampling(self):
        bpy.ops.object.mode_set(mode='EDIT')
        bone = self.rig.data.edit_bones.new('upper_arm_ik.R')
        bone.tail = (0, 1, 0)
        bpy.ops.object.mode_set(mode='OBJECT')
        control = self.rig.pose.bones['upper_arm_ik.R']
        control.rotation_mode = 'XYZ'
        for action, angles in ((self.reference, (0, 0)), (self.alternate, (0.2, 0.2)),
                               (self.source, (0.1, 0.1 + math.tau))):
            self.rig.animation_data.action = action
            for frame, angle in zip((1, 11), angles):
                control.rotation_euler = (0, angle, 0)
                control.keyframe_insert('rotation_euler', frame=frame)
        av.compute_offset(self.rig, self.offset)
        before = action_data(self.source, av.slot_for(self.source, self.rig))
        generated, slot = av.generate(self.state, self.variant, self.rig)
        curves = {(curve.data_path, curve.array_index): curve
                  for curve in export.action_slot_curves(generated, slot)}
        for frame in (1, 2.25, 6, 9.75, 11):
            self.assertAlmostEqual(curves[control.path_from_id('rotation_euler'), 1].evaluate(frame), 0.3, places=5)
        self.assertEqual(action_data(self.source, av.slot_for(self.source, self.rig)), before)

    def test_invalid_source_transform_blocks_preflight(self):
        self.state.enabled = self.variant.export_enabled = True
        curve = av.curves_for(self.source, self.rig)[self.rig.pose.bones['hand'].path_from_id('scale'), 0]
        curve.keyframe_points.insert(6, 0)
        with self.assertRaisesRegex(ValueError, 'positive, nonzero'):
            av.enabled_variants(bpy.context.scene, self.rig)

    def test_sampled_reference_edits_invalidate_offset(self):
        curve = av.curves_for(self.alternate, self.rig)[self.rig.pose.bones['root'].path_from_id('location'), 0]
        curve.convert_to_samples(1, 11)
        av.compute_offset(self.rig, self.offset)
        curve.sampled_points[-1].co.y += 1
        with self.assertRaisesRegex(ValueError, 'Recompute'):
            av.generate(self.state, self.variant, self.rig)

    def test_raw_importer_sources_and_generated_chains_are_rejected(self):
        generated, _slot = av.generate(self.state, self.variant, self.rig)
        self.variant.source = generated
        with self.assertRaisesRegex(ValueError, 'authored/retargeted'):
            av.generate(self.state, self.variant, self.rig)
        self.variant.source = self.source
        self.source[export.importer.ACTION_MARKER] = True
        with self.assertRaisesRegex(ValueError, 'raw importer source'):
            av.generate(self.state, self.variant, self.rig)

    def test_planner_exact_names_one_sided_pair_and_no_generation(self):
        self.state.enabled = self.variant.export_enabled = True
        settings = bpy.context.scene.arsenal_export
        self.variant.name = 'shoot_aim'
        with tempfile.TemporaryDirectory() as output:
            root = os.path.join(output, 'donor')
            player = os.path.join(root, '_STALKER2', 'Animations', 'Player', 'smg', 'viper',
                                  'Shoot', 'AS_fp_viper_shoot_aim.fbx')
            weapon = os.path.join(root, '_STALKER2', 'Animations', 'Weapons', 'smg', 'viper',
                                  'AnimSequences', 'fp', 'Idle', 'AS_viper_fp_idle.fbx')
            pair = ('shoot_aim', player, weapon)
            basics = (settings, SimpleNamespace(weapon_name='viper'), self.rig, self.rig, 'custom',
                      os.path.join(output, 'export'), root)
            before = set(bpy.data.actions)
            with patch.object(export, '_export_basics', return_value=basics), patch.object(
                    export.importer, '_scan_library', return_value=([pair], [], [], [])), patch.object(
                    export.importer, 'stand_in_half', return_value='weapon'):
                _rig, _backup, plans, problems = export._build_plans(bpy.context)
                self.assertEqual(problems, 0)
                self.assertEqual(len(plans), 1)
                self.assertIsInstance(plans[0][0], av.PlannedVariant)
                self.assertEqual(os.path.basename(plans[0][2][0][2]), 'AS_fp_custom_shoot_aim.fbx')
                self.assertIsNone(plans[0][2][1][2])
                self.variant.name = 'not_a_donor'
                _rig, _backup, plans, problems = export._build_plans(bpy.context)
                self.assertEqual(problems, 1)
                self.assertIn('no exact donor', settings.actions[-1].status)
            self.assertEqual(set(bpy.data.actions), before)

    def test_export_cache_and_one_generated_action_at_a_time(self):
        second = self.definition('shootalt')
        second.offset_name = self.offset.name
        mapping = [('root', 'root', 'rot_loc')]
        before = set(bpy.data.actions)
        with tempfile.TemporaryDirectory() as output:
            template = str(Path(output) / 'template.fbx')
            Path(template).write_bytes(b'donor')
            plans = [(av.PlannedVariant(item), None, [('player', template, str(Path(output) / (item.name + '.fbx')))])
                     for item in (self.variant, second)]

            def write(_context, _rig, _backup, _mapping, action, _slot, outputs):
                self.assertTrue(action.get(av.GENERATED))
                self.assertEqual(sum(bool(item.get(av.GENERATED)) for item in bpy.data.actions), 1)
                for _kind, _donor, target in outputs:
                    Path(target).write_bytes(b'generated')
                return [target for _kind, _donor, target in outputs]

            for expected in (2, 0):
                cache = AnimationCache(output, bpy.context, self.rig, self.rig, mapping, export.BAKE_SUBSTEPS)
                with patch.object(export, 'resolve_animation_mapping', return_value=(mapping, [])), \
                        patch.object(export, 'set_donor_frame_rate'), \
                        patch.object(export, 'export_action', side_effect=write) as writer:
                    written, failures = export.run_exports(bpy.context, self.rig, self.rig, plans, cache)
                self.assertFalse(failures)
                self.assertEqual(len(written), 2)
                self.assertEqual(writer.call_count, expected)
                self.assertEqual(cache.unchanged, 2 - expected)
                self.assertEqual(set(bpy.data.actions), before)
                self.assertEqual(self.rig.animation_data.action, self.source)
                cache.save()

    def test_reload_stage_cache_invalidates_when_a_source_changes(self):
        insert = self.action('insert_mag', 10, motion=10)
        self.rig.animation_data.action = self.source
        mapping = [('root', 'root', 'rot_loc')]
        before = set(bpy.data.actions)
        with tempfile.TemporaryDirectory() as output:
            template = str(Path(output) / 'template.fbx')
            Path(template).write_bytes(b'donor')
            recipe = families.PlannedStages('reload', (self.source, insert))
            plans = [(recipe, None, [('player', template, str(Path(output) / 'reload.fbx'))])]

            def write(_context, _rig, _backup, _mapping, action, _slot, outputs):
                self.assertTrue(action.get(av.RECIPE))
                Path(outputs[0][2]).write_bytes(b'generated')
                return [outputs[0][2]]

            for expected in (1, 0, 1):
                if expected and Path(output, 'arsenal_animation_cache.json').exists():
                    curve = av.curves_for(self.source, self.rig)[
                        self.rig.pose.bones['root'].path_from_id('location'), 0]
                    curve.keyframe_points.insert(6, 7)
                cache = AnimationCache(output, bpy.context, self.rig, self.rig, mapping, export.BAKE_SUBSTEPS)
                with patch.object(export, 'resolve_animation_mapping', return_value=(mapping, [])), \
                        patch.object(export, 'set_donor_frame_rate'), \
                        patch.object(export, 'export_action', side_effect=write) as writer:
                    written, failures = export.run_exports(bpy.context, self.rig, self.rig, plans, cache)
                self.assertFalse(failures)
                self.assertEqual(len(written), 1)
                self.assertEqual(writer.call_count, expected)
                self.assertEqual(set(bpy.data.actions), before)
                cache.save()

    def test_generated_pose_bakes_through_actual_fbx_exporter(self):
        scene = bpy.context.scene
        original_action = self.rig.animation_data.action
        with tempfile.TemporaryDirectory() as output:
            scene.frame_start, scene.frame_end = 1, 11
            template = str(Path(output) / 'donor.fbx')
            player = str(Path(output) / 'player.fbx')
            weapon = str(Path(output) / 'weapon.fbx')
            export.export_fbx(bpy.context, self.rig, template)
            plans = [(av.PlannedVariant(self.variant), None,
                      [('player', template, player), ('weapon', template, weapon)])]
            mapping = [('root', 'root', 'rot_loc'), ('hand', 'hand', 'rot_loc')]
            with patch.object(export, 'resolve_animation_mapping', return_value=(mapping, [])):
                written, failures = export.run_exports(bpy.context, self.rig, self.rig, plans)
            self.assertFalse(failures)
            self.assertEqual(written, [player, weapon])
            self.assertTrue(all(Path(path).stat().st_size > 1000 for path in written))
            objects, actions, armature, action = export.importer._import_fbx(player)
            try:
                scene.frame_set(int(action.frame_range[0]))
                first = (armature.matrix_world @ armature.pose.bones['root'].matrix).translation.copy()
                scene.frame_set(int(action.frame_range[1]))
                last = (armature.matrix_world @ armature.pose.bones['root'].matrix).translation.copy()
                self.assertAlmostEqual(first.length / (last - first).length, 0.2, places=4)
            finally:
                export.importer._remove_imported(objects, actions)
        self.assertEqual(self.rig.animation_data.action, original_action)
        self.assertFalse(any(action.get(av.GENERATED) for action in bpy.data.actions))

    def preview(self):
        editor.refresh(bpy.context.scene, self.rig)
        self.state.active_row = next(index for index, row in enumerate(self.state.rows)
                                     if row.uid == self.variant.uid)
        with patch.object(export, 'find_export_rig', return_value=(self.rig, None)):
            self.assertEqual(bpy.ops.anim.arsenal_variant_preview(), {'FINISHED'})

    def test_preview_clear_restores_pose_slot_range_and_frame(self):
        scene = bpy.context.scene
        scene.frame_set(5, subframe=0.5)
        scene.frame_start, scene.frame_end = 3, 80
        self.rig.pose.bones['root'].scale = (2, 3, 4)
        before = self.rig.pose.bones['root'].matrix_basis.copy()
        slot = self.rig.animation_data.action_slot
        self.preview()
        self.assertTrue(self.rig.animation_data.action.get(av.GENERATED))
        self.assertFalse(self.rig.animation_data.use_nla)
        av.clear_previews(scene)
        self.assertEqual(self.rig.animation_data.action, self.source)
        self.assertEqual(self.rig.animation_data.action_slot, slot)
        self.assertEqual(self.rig.pose.bones['root'].matrix_basis, before)
        self.assertEqual((scene.frame_start, scene.frame_end, scene.frame_current, scene.frame_subframe),
                         (3, 80, 5, 0.5))
        self.assertFalse(any(action.get(av.GENERATED) for action in bpy.data.actions))

    def test_preview_cleanup_preserves_user_chosen_action(self):
        self.preview()
        self.rig.animation_data.action = self.reference
        av.clear_previews(bpy.context.scene)
        self.assertEqual(self.rig.animation_data.action, self.reference)
        self.assertTrue(self.rig.animation_data.use_nla)

    def test_preview_cleanup_retains_externally_adopted_actions(self):
        self.preview()
        generated = self.rig.animation_data.action
        other = self.rig.copy()
        try:
            self.assertEqual(other.animation_data.action, generated)
            av.clear_previews(bpy.context.scene)
            self.assertEqual(other.animation_data.action, generated)
            self.assertIn(generated, bpy.data.actions[:])
            self.assertNotIn(generated, export.exportable_actions(self.rig))
        finally:
            bpy.data.objects.remove(other, do_unlink=True)

    def test_suggestion_creation_is_explicit_and_export_disabled(self):
        editor.refresh(bpy.context.scene, self.rig, analyze=True)
        self.state.active_row = next(index for index, row in enumerate(self.state.rows)
                                     if row.action == self.alternate)
        with patch.object(export, 'find_export_rig', return_value=(self.rig, None)):
            self.assertEqual(bpy.ops.anim.arsenal_variant_edit(operation='SUGGEST'), {'FINISHED'})
        created = editor.selected(self.state)
        self.assertEqual(created.source, self.reference)
        self.assertEqual(created.name, self.alternate.name)
        self.assertFalse(created.export_enabled)
        self.assertFalse(created.replace_authored)

    def test_detector_reports_observed_relationships_without_edits(self):
        before = set(bpy.data.actions)
        kind, metrics = av.compare_actions(self.rig, self.reference, self.alternate)
        self.assertEqual(kind, 'POSE')
        self.assertEqual(metrics['samples'], 17)
        self.assertLess(metrics['delta_residual'][0], 1e-5)
        self.assertEqual(set(bpy.data.actions), before)
        other = self.action('unrelated', 0, motion=20)
        kind, _metrics = av.compare_actions(self.rig, self.reference, other)
        self.assertEqual(kind, '')

    def test_save_clears_previews_and_retains_definitions(self):
        self.preview()
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / 'variants.blend')
            bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
            self.assertFalse(self.state.previews)
            self.assertEqual(self.rig.animation_data.action, self.source)
            # Inspect the saved data without replacing the test runner's scene.
            with bpy.data.libraries.load(path, link=False) as (available, loaded):
                loaded.scenes = available.scenes
            loaded_scene = loaded.scenes[0]
            try:
                saved = loaded_scene.arsenal_variants
                self.assertEqual(len(saved.variants), 1)
                self.assertEqual(saved.variants[0].name, self.variant.name)
                self.assertEqual(json.loads(saved.offsets[0].data), json.loads(self.offset.data))
                self.assertFalse(saved.previews)
            finally:
                objects = list(loaded_scene.objects)
                bpy.data.scenes.remove(loaded_scene)
                for obj in objects:
                    data = obj.data
                    bpy.data.objects.remove(obj, do_unlink=True)
                    if isinstance(data, bpy.types.Armature) and data.users == 0:
                        bpy.data.armatures.remove(data)


if __name__ == '__main__':
    unittest.main(argv=[__file__])
