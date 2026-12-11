"""Blender --background --factory-startup --python-exit-code 1 --python this_file."""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import stalker2_arsenal as addon
from stalker2_arsenal import animation_families as families, animation_variants as variants, export_animation as export


class AnimationFamiliesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registered_here = not hasattr(bpy.types.Scene, 'arsenal_families')
        if cls.registered_here:
            addon.register()

    @classmethod
    def tearDownClass(cls):
        if cls.registered_here:
            addon.unregister()

    def setUp(self):
        bpy.ops.object.armature_add()
        self.rig = bpy.context.object
        self.scene = bpy.context.scene
        self.state = self.scene.arsenal_families
        self.state.slots.clear()
        self.state.timelines.clear()
        self.state.sections.clear()
        self.state.initialized = False
        if families.ENABLED_KEY in self.state:
            del self.state[families.ENABLED_KEY]
        self.state.include_inspect = False
        self.state.generate_recipes = False
        self.state.edit_event_timing = False
        self.cfg = self.scene.arsenal_cfg
        self.cfg.attachments.clear()
        self.cfg.magazines.clear()
        self.cfg.upgrades.clear()
        default_magazine = self.cfg.magazines.add()
        default_magazine.name, default_magazine.preinstalled = 'Default', True
        self.cfg.fire_modes = {'SemiAutomatic'}
        self.before = set(bpy.data.actions)
        self.idle = self.action('Idle_01')
        self.shoot = self.action('Shoot_01')
        self.custom = self.action('my_shoot')

    def tearDown(self):
        self.state.slots.clear()
        self.state.timelines.clear()
        self.state.sections.clear()
        self.state.initialized = False
        self.state.generate_recipes = False
        self.cfg.attachments.clear()
        self.cfg.magazines.clear()
        armature = self.rig.data
        bpy.data.objects.remove(self.rig, do_unlink=True)
        bpy.data.armatures.remove(armature)
        for action in set(bpy.data.actions) - self.before:
            bpy.data.actions.remove(action)

    def action(self, name):
        action = bpy.data.actions.new(name)
        self.rig.animation_data_create()
        self.rig.animation_data.action = action
        self.rig.pose.bones[0].keyframe_insert('location', frame=1)
        self.rig.pose.bones[0].keyframe_insert('location', frame=5)
        return action

    @staticmethod
    def pairs(*names):
        return [(name, f'player_{name}', f'weapon_{name}') for name in names]

    def test_normalization_family_grouping_and_missing_slots(self):
        self.action('unqeuip')
        self.action('EmptyClick_01')
        families.refresh(self.scene, self.rig, self.pairs(
            'Idle_01', 'Shoot_01', 'Unequip', 'EmptyClick_01', 'Melee-Action_02',
            'Reload-MagDefault_Tactical_01'))
        self.assertEqual(self.state.slots['core:idle'].action, self.idle)
        self.assertEqual(self.state.slots['core:idle'].target, 'Idle_01')
        self.assertEqual(self.state.slots['core:unequip'].action.name, 'unqeuip')
        self.assertEqual(self.state.slots['core:empty_click'].action.name, 'EmptyClick_01')
        self.assertIsNone(self.state.slots['core:idle_aim'].action)
        self.assertEqual(self.state.slots['core:melee_action_02'].family, 'Melee')
        self.assertNotIn('donor:reload-magdefault_tactical_01', self.state.slots)
        self.assertFalse(any(slot.active and slot.family == 'Fire Mode' for slot in self.state.slots))
        self.assertTrue(self.state.slots['core:inspect'].active)

    def test_ambiguous_normalized_names_not_auto_selected(self):
        self.action('idle')
        families.refresh(self.scene, self.rig, [])
        self.assertIsNone(self.state.slots['core:idle'].action)
        families.refresh(self.scene, self.rig, self.pairs('Idle_01'))
        self.assertEqual(self.state.slots['core:idle'].action, self.idle)

    def test_numbered_generic_donor_matches_unambiguous_name_without_number(self):
        clip = self.action('Melee_Action')
        families.refresh(self.scene, self.rig, self.pairs('Melee-Action_01'))
        self.assertEqual(self.state.slots['core:melee_action_01'].action, clip)
        _plans, _replaced, warnings = families.overrides(self.scene, self.rig)
        self.assertTrue(any('confirm' in warning for warning in warnings))

    def test_case_insensitive_donor_match_does_not_choose_ambiguous_action(self):
        self.action('idle_01')
        families.refresh(self.scene, self.rig, self.pairs('IDLE_01'))
        self.assertIsNone(self.state.slots['core:idle'].action)
        families.refresh(self.scene, self.rig, self.pairs('Idle_01'))
        self.assertEqual(self.state.slots['core:idle'].action, self.idle)

    def test_sidebar_refresh_coalesces_changes_and_preserves_assignments(self):
        pairs = self.pairs('Shoot_01', 'grip_idle')
        families.refresh(self.scene, self.rig, pairs)
        self.state.slots['core:shoot'].action = self.custom
        scope = self.cfg.attachments.add()
        scope.name, scope.kind = 'Foregrip', 'grip'
        self.action('grip_idle')
        with patch.object(families.bpy.app.timers, 'register') as register, patch.object(
                families, 'scan_and_refresh', side_effect=lambda scene, rig: families.refresh(scene, rig, pairs)):
            families.request_refresh(self.scene, self.rig)
            families.request_refresh(self.scene, self.rig)
            self.assertEqual(register.call_count, 1)
            self.assertNotIn('configured:grip:foregrip:idle', self.state.slots)
            register.call_args.args[0]()
            slot = self.state.slots['configured:grip:foregrip:idle']
            self.assertEqual(slot.action.name, 'grip_idle')
            self.assertTrue(self.state.slots['core:inspect'].active)
            self.assertEqual(self.state.slots['core:shoot'].action, self.custom)
            families.request_refresh(self.scene, self.rig)
            self.assertEqual(register.call_count, 1)

    def test_sidebar_refresh_failure_is_visible_and_retryable(self):
        families.refresh(self.scene, self.rig, [])
        self.cfg.fire_modes = {'SemiAutomatic', 'Automatic'}
        with patch.object(families.bpy.app.timers, 'register') as register, patch.object(
                families, 'scan_and_refresh', side_effect=OSError('donor folder unavailable')):
            families.request_refresh(self.scene, self.rig)
            register.call_args.args[0]()
            self.assertIn('donor folder unavailable', self.state.summary)
            families.request_refresh(self.scene, self.rig)
            self.assertEqual(register.call_count, 1)
            self.cfg.fire_modes = {'SemiAutomatic'}
            families.request_refresh(self.scene, self.rig)
            self.assertEqual(register.call_count, 2)
            register.call_args.args[0]()

    def test_sidebar_refresh_detects_new_channels_on_an_existing_action(self):
        clip = bpy.data.actions.new('unequip')
        self.rig.animation_data.action = clip
        families.refresh(self.scene, self.rig, self.pairs('unequip'))
        self.assertIsNone(self.state.slots['core:unequip'].action)
        self.rig.pose.bones[0].keyframe_insert('location', frame=1)
        with patch.object(families.bpy.app.timers, 'register') as register, patch.object(
                families, 'scan_and_refresh',
                side_effect=lambda scene, rig: families.refresh(scene, rig, self.pairs('unequip'))):
            families.request_refresh(self.scene, self.rig)
            register.call_args.args[0]()
        self.assertEqual(self.state.slots['core:unequip'].action, clip)

    def test_loading_or_unloading_cancels_pending_refresh(self):
        families.refresh(self.scene, self.rig, [])
        self.cfg.fire_modes = {'SemiAutomatic', 'Automatic'}
        families.request_refresh(self.scene, self.rig)
        timer = families._pending[self.scene.as_pointer()]
        self.assertTrue(bpy.app.timers.is_registered(timer))
        families._reset_refresh_state(None)
        self.assertFalse(bpy.app.timers.is_registered(timer))

    def test_refresh_preserves_manual_assignments_and_explicit_missing(self):
        pairs = self.pairs('Idle_01', 'Shoot_01')
        families.refresh(self.scene, self.rig, pairs)
        slot = self.state.slots['core:shoot']
        slot.action = self.custom
        self.state.slots['core:idle'].action = None
        families.refresh(self.scene, self.rig, pairs)
        self.assertEqual(slot.action, self.custom)
        self.assertTrue(slot.overridden)
        self.assertIsNone(self.state.slots['core:idle'].action)
        planned, replaced, warnings = families.overrides(self.scene, self.rig)
        self.assertEqual([(item.name, item.source) for item in planned], [('Shoot_01', self.custom)])
        self.assertEqual(replaced, {'shoot_01', 'idle_01'})
        self.assertTrue(any('Missing' in warning for warning in warnings))

    def test_derived_outputs_are_not_action_selectors_and_preserve_saved_actions(self):
        names = ('idle_aim_to_idle', 'idle_to_idle_aim', 'idle_to_offset_aim_01',
                 'shoot_aim', 'shoot_aim_end', 'shoot_aim_scope_holographic', 'empty_click_aim',
                 'reload', 'reload_increased', 'reload_increased_tactical', 'reload_renewal',
                 'reload_renewal_increased', 'reload_tactical', 'mag_base_attach', 'mag_base_detach')
        actions = [self.action(name) for name in names]
        families.refresh(self.scene, self.rig, self.pairs(*names))
        self.assertFalse(any(slot.active and slot.target in names for slot in self.state.slots))
        self.assertTrue(all(action in bpy.data.actions[:] for action in actions))

    def test_fire_modes_use_configured_cycle_and_derive_aimed_switches(self):
        aim = self.action('Idle_Aim_01')
        single = self.action('change_level_single_to_semi')
        auto = self.action('change_level_auto_to_single')
        pairs = self.pairs('Idle_01', 'Idle_Aim_01', 'change_level_single_to_semi',
                           'change_level_semi_to_auto', 'change_level_auto_to_single',
                           'change_level_aim_single_to_semi', 'change_level_aim_semi_to_auto',
                           'change_level_aim_auto_to_single')
        self.cfg.fire_modes = {'Automatic', 'SemiAutomatic'}
        families.refresh(self.scene, self.rig, pairs)
        slots = [slot for slot in self.state.slots if slot.active and slot.family == 'Fire Mode']
        self.assertEqual([slot.key for slot in slots],
                         ['fire_mode:SemiAutomatic:Automatic', 'fire_mode:Automatic:SemiAutomatic'])
        planned, _consumed = families.pose_recipes(self.scene, pairs, set())
        self.assertEqual([(plan.name, plan.sources) for plan in planned], [
            ('change_level_aim_single_to_semi', (single, self.idle, aim)),
            ('change_level_aim_auto_to_single', (auto, self.idle, aim))])
        self.cfg.fire_modes = {'Automatic', 'Queue', 'SemiAutomatic'}
        families.refresh(self.scene, self.rig, pairs)
        self.assertEqual([slot.key for slot in self.state.slots if slot.active and slot.family == 'Fire Mode'],
                         ['fire_mode:SemiAutomatic:Queue', 'fire_mode:Queue:Automatic',
                          'fire_mode:Automatic:SemiAutomatic'])
        self.cfg.fire_modes = {'Automatic'}
        families.refresh(self.scene, self.rig, pairs)
        self.assertFalse(any(slot.active and slot.family == 'Fire Mode' for slot in self.state.slots))

    def test_integral_silencer_removes_attach_slot_and_triggers_refresh(self):
        item = self.cfg.attachments.add()
        item.name, item.kind, item.preinstalled = 'SDBarrel', 'silencer', False
        upgrade = self.cfg.upgrades.add()
        upgrade.attachments = item.name
        pairs = self.pairs('silencer_attach')
        families.refresh(self.scene, self.rig, pairs)
        self.assertTrue(self.state.slots['configured:silencer:sdbarrel:attach'].active)
        before = families._refresh_signature(self.scene, self.rig)
        upgrade.integral_silencer = True
        self.assertNotEqual(families._refresh_signature(self.scene, self.rig), before)
        families.refresh(self.scene, self.rig, pairs)
        self.assertFalse(any(slot.active and slot.family == 'Attach' for slot in self.state.slots))

    def test_attach_rows_follow_configured_items_without_native_duplicates(self):
        silencer = self.cfg.attachments.add()
        silencer.name, silencer.kind = 'EN_Silen_2', 'silencer'
        scope = self.cfg.attachments.add()
        scope.name, scope.kind = 'EN_GoloScope_1', 'scope'
        barrel = self.cfg.attachments.add()
        barrel.name, barrel.kind = 'SDBarrel', 'silencer'
        upgrade = self.cfg.upgrades.add()
        upgrade.attachments, upgrade.integral_silencer = barrel.name, True
        pairs = self.pairs('sight_holographic_attach', 'silencer_attach')
        families.refresh(self.scene, self.rig, pairs)
        slots = [slot for slot in self.state.slots if slot.active and slot.family == 'Attach']
        self.assertEqual([(slot.label, slot.target) for slot in slots], [
            ('EN_Silen_2 attach', 'silencer_attach'),
            ('EN_GoloScope_1 attach', 'sight_holographic_attach')])
        self.cfg.attachments.clear()
        families.refresh(self.scene, self.rig, pairs)
        self.assertFalse(any(slot.active and slot.family == 'Attach' for slot in self.state.slots))

    def test_new_grip_exports_player_and_weapon_poses(self):
        from stalker2_arsenal import export_unreal
        item = self.cfg.attachments.add()
        item.name, item.kind = 'ShortBarrel', 'grip'
        with tempfile.TemporaryDirectory() as output:
            root = os.path.join(output, 'donor')
            player = os.path.join(root, '_STALKER2', 'Animations', 'Player', 'AnimSequences',
                                  'smg', 'viper', 'Idle', 'AS_fp_viper_idle.fbx')
            weapon = os.path.join(root, '_STALKER2', 'Animations', 'Weapons', 'smg', 'viper',
                                  'AnimSequences', 'fp', 'Idle', 'AS_viper_fp_idle.fbx')
            pairs = [('idle', player, weapon)]
            families.refresh(self.scene, self.rig, pairs)
            self.state.slots['configured:grip:shortbarrel:idle'].action = self.custom
            settings = self.scene.arsenal_export
            basics = (settings, SimpleNamespace(weapon_name='viper'), self.rig, self.rig,
                      'custom', os.path.join(output, 'export'), root)
            with patch.object(export, '_export_basics', return_value=basics), patch.object(
                    export.importer, '_scan_library', return_value=(pairs, [], [], [])):
                _rig, _backup, plans, problems = export._build_plans(bpy.context)
                self.assertEqual(problems, 0)
                grip = next(plan for plan in plans if plan[0].name == 'idle_grip')
                self.assertEqual(grip[0].source, self.custom)
                self.assertIsNotNone(grip[2][0][2])
                self.assertIsNotNone(grip[2][1][2])
                relative = os.path.relpath(grip[2][0][2], basics[-2]).replace(os.sep, '/')
                weapon_relative = os.path.relpath(grip[2][1][2], basics[-2]).replace(os.sep, '/')
                info = {'mount': '/TestMod'}
                files = {'player': [relative], 'weapon': [weapon_relative]}
                self.assertEqual(export_unreal.grip_animation(bpy.context, info, files),
                                 ('/TestMod/' + os.path.splitext(relative)[0],
                                  '/TestMod/' + os.path.splitext(weapon_relative)[0]))
                with self.assertRaisesRegex(RuntimeError, 'grip pose.*not exported'):
                    export_unreal.grip_animation(bpy.context, info, {'player': [], 'weapon': []})
                with self.assertRaisesRegex(RuntimeError, 'weapon grip pose.*not exported'):
                    export_unreal.grip_animation(bpy.context, info, {'player': [relative], 'weapon': []})

    def test_native_grip_retains_existing_weapon_playback_settings(self):
        from stalker2_arsenal import export_unreal
        item = self.cfg.attachments.add()
        item.name, item.kind = 'Foregrip', 'grip'
        with tempfile.TemporaryDirectory() as output:
            root = os.path.join(output, 'donor')
            player = os.path.join(root, '_STALKER2', 'Animations', 'Player', 'AnimSequences',
                                  'smg', 'viper', 'Idle', 'AS_fp_viper_grip_idle.fbx')
            weapon = os.path.join(root, '_STALKER2', 'Animations', 'Weapons', 'smg', 'viper',
                                  'AnimSequences', 'fp', 'Idle', 'AS_viper_fp_grip_idle.fbx')
            pairs = [('grip_idle', player, weapon)]
            families.refresh(self.scene, self.rig, pairs)
            self.state.slots['configured:grip:foregrip:idle'].action = self.custom
            export_root = os.path.join(output, 'export')
            basics = (self.scene.arsenal_export, SimpleNamespace(weapon_name='viper'),
                      self.rig, self.rig, 'custom', export_root, root)
            with patch.object(export, '_export_basics', return_value=basics), patch.object(
                    export.importer, '_scan_library', return_value=(pairs, [], [], [])):
                outputs, _status = export.plan_grip_export(
                    self.scene, pairs, 'viper', 'custom', export_root, root)
                relative = os.path.relpath(outputs[0][2], export_root).replace(os.sep, '/')
                self.assertEqual(export_unreal.grip_animation(
                    bpy.context, {'mount': '/TestMod'}, {'player': [relative], 'weapon': []}),
                    ('/TestMod/' + os.path.splitext(relative)[0], None))

    def test_native_grip_uses_one_shared_pose_without_guessing_between_configured_grips(self):
        for name in ('FirstGrip', 'SecondGrip'):
            item = self.cfg.attachments.add()
            item.name, item.kind = name, 'grip'
        families.refresh(self.scene, self.rig, [])
        first = self.state.slots['configured:grip:firstgrip:idle']
        second = self.state.slots['configured:grip:secondgrip:idle']
        first.action, second.action = self.custom, self.shoot
        with self.assertRaisesRegex(ValueError, 'one shared grip pose'):
            families.overrides(self.scene, self.rig)
        second.action = self.custom
        planned, _replaced, warnings = families.overrides(self.scene, self.rig)
        self.assertEqual([(plan.name, plan.source) for plan in planned], [('idle_grip', self.custom)])
        self.assertFalse(any('grip idle: no donor' in warning for warning in warnings))
        first.action = second.action = None
        planned, _replaced, warnings = families.overrides(self.scene, self.rig)
        self.assertFalse(planned)
        self.assertTrue(any('Missing; native grip pose' in warning for warning in warnings))

    def test_legacy_donor_attach_assignment_moves_to_configured_row_without_losing_source(self):
        item = self.cfg.attachments.add()
        item.name, item.kind = 'EN_GoloScope_1', 'scope'
        native = self.action('sight_holographic_attach')
        legacy = self.state.slots.add()
        legacy.name = legacy.key = 'donor:sight_holographic_attach'
        legacy.family, legacy.target = 'Attach', 'sight_holographic_attach'
        legacy.action = self.custom
        families.refresh(self.scene, self.rig, self.pairs(legacy.target))
        slot = self.state.slots['configured:scope:en_goloscope_1:attach']
        self.assertEqual(slot.action, self.custom)
        self.assertTrue(slot.overridden)
        self.assertFalse(legacy.active)
        plans, _replaced, warnings = families.overrides(self.scene, self.rig)
        self.assertEqual([(plan.name, plan.source) for plan in plans],
                         [('sight_holographic_attach', self.custom)])
        self.assertFalse(any('inactive' in warning for warning in warnings))
        slot.overridden = False
        families.refresh(self.scene, self.rig, self.pairs(legacy.target))
        self.assertEqual(slot.action, native)
        self.assertFalse(slot.overridden)
        self.assertEqual(legacy.action, self.custom)

    def test_multiple_attachable_scopes_do_not_guess_a_shared_native_action(self):
        for name in ('FirstScope', 'SecondScope'):
            item = self.cfg.attachments.add()
            item.name, item.kind = name, 'scope'
        families.refresh(self.scene, self.rig, self.pairs('sight_holographic_attach'))
        slots = [slot for slot in self.state.slots if slot.active and slot.family == 'Attach']
        self.assertEqual(len(slots), 2)
        self.assertTrue(all(slot.target == '' for slot in slots))

    def test_melee_attack_inputs_match_authored_actions_even_before_donor_scan(self):
        attacks = [self.action(f'melee_action_{index:02d}') for index in (1, 2, 3)]
        families.refresh(self.scene, self.rig, [])
        slots = [slot for slot in self.state.slots if slot.active and slot.family == 'Melee']
        self.assertEqual(len(slots), 5)
        self.assertEqual([self.state.slots[f'core:melee_action_{index:02d}'].action
                          for index in (1, 2, 3)], attacks)

    def test_fitted_by_default_hides_gameplay_and_requirements_without_clearing_settings(self):
        from stalker2_arsenal import upgrade_editor
        item = self.cfg.attachments.add()
        item.name, item.preinstalled = 'DefaultBarrel', True
        self.cfg.active_attachment = 0
        upgrade = self.cfg.upgrades.add()
        upgrade.attachments, upgrade.integral_silencer = item.name, True
        with patch.object(upgrade_editor, 'section', return_value=None) as section:
            upgrade_editor.draw_attachment(SimpleNamespace(), bpy.context)
        keys = [call.args[2] for call in section.call_args_list]
        self.assertNotIn('gameplay', keys)
        self.assertNotIn('requirements', keys)
        self.assertEqual(upgrade.attachments, item.name)
        self.assertTrue(upgrade.integral_silencer)
        item.preinstalled = False
        with patch.object(upgrade_editor, 'section', return_value=None) as section:
            upgrade_editor.draw_attachment(SimpleNamespace(), bpy.context)
        keys = [call.args[2] for call in section.call_args_list]
        self.assertIn('gameplay', keys)
        self.assertIn('requirements', keys)

    def test_configured_extended_magazine_requires_its_own_stages(self):
        self.action('remove_mag')
        self.action('insert_mag')
        self.action('bolt_rack')
        magazine = self.cfg.magazines.add()
        magazine.name, magazine.preinstalled = 'Increased', False
        pairs = self.pairs('reload_increased', 'reload_renewal_increased')
        families.refresh(self.scene, self.rig, pairs)
        self.assertFalse(families.stage_recipes(self.scene, pairs, set())[0])
        self.assertTrue(any('Remove Increased magazine' in warning
                            for warning in families.recipe_warnings(self.scene, pairs, set())))
        remove = self.action('remove_extended_magazine')
        insert = self.action('insert_extended_magazine')
        families.refresh(self.scene, self.rig, pairs)
        planned, _consumed = families.stage_recipes(self.scene, pairs, set())
        self.assertEqual(planned[0].sources[:2], (remove, insert))
        self.assertEqual(planned[1].sources, (insert,))
        self.assertFalse(any(plan.fallback for plan in planned))
        magazine.name = 'CustomTall'
        families.refresh(self.scene, self.rig, pairs)
        planned, _consumed = families.stage_recipes(self.scene, pairs, set())
        self.assertEqual(planned[0].sources[:2], (remove, insert))
        self.assertEqual(planned[1].sources, (insert,))

    def test_attachment_slots_and_fire_modes_follow_configuration(self):
        scope = self.cfg.attachments.add()
        scope.name, scope.kind = 'holographic', 'scope'
        mag = self.cfg.magazines.add()
        mag.name, mag.preinstalled = 'Increased', False
        launcher = self.cfg.attachments.add()
        launcher.name, launcher.kind = 'Launcher', 'grenade_launcher'
        self.cfg.fire_modes = {'SemiAutomatic', 'Automatic'}
        pairs = self.pairs('shoot_aim_scope_holographic', 'mag_increased_attach', 'change_level_auto_to_single')
        families.refresh(self.scene, self.rig, pairs)
        self.assertFalse(any(slot.active and slot.target == 'shoot_aim_scope_holographic'
                             for slot in self.state.slots))
        self.assertTrue(self.state.slots['configured:mag:increased:remove_mag'].active)
        self.assertTrue(self.state.slots['configured:grenade_launcher:launcher:reload'].active)
        self.assertEqual(self.state.slots['fire_mode:Automatic:SemiAutomatic'].target,
                         'change_level_auto_to_single')
        self.cfg.attachments.remove(1)
        self.cfg.fire_modes = {'SemiAutomatic'}
        families.refresh(self.scene, self.rig, pairs)
        self.assertFalse(self.state.slots['configured:grenade_launcher:launcher:reload'].active)
        self.assertFalse(self.state.slots['fire_mode:Automatic:SemiAutomatic'].active)

    def test_underbarrel_slots_match_real_donor_names_without_guessing_between_items(self):
        launcher = self.cfg.attachments.add()
        launcher.name, launcher.kind = 'Launcher', 'grenade_launcher'
        shotgun = self.cfg.attachments.add()
        shotgun.name, shotgun.kind = 'Shotgun', 'shotgun'
        pairs = self.pairs('Idle_EnGL01_01', 'Attach-EnGL01_01', 'Idle_BL01_01',
                           'Reload-MagDefault_BL01_01', 'BreakBullet_EnGL01_01')
        families.refresh(self.scene, self.rig, pairs)
        self.assertEqual(self.state.slots['configured:grenade_launcher:launcher:idle'].target, 'Idle_EnGL01_01')
        self.assertEqual(self.state.slots['configured:grenade_launcher:launcher:attach'].target, 'Attach-EnGL01_01')
        self.assertEqual(self.state.slots['configured:grenade_launcher:launcher:jam'].target, 'BreakBullet_EnGL01_01')
        self.assertEqual(self.state.slots['configured:shotgun:shotgun:reload'].target,
                         'Reload-MagDefault_BL01_01')
        other = self.cfg.attachments.add()
        other.name, other.kind = 'AnotherLauncher', 'grenade_launcher'
        families.refresh(self.scene, self.rig, pairs)
        self.assertEqual(self.state.slots['configured:grenade_launcher:launcher:idle'].target, '')
        self.assertEqual(self.state.slots['configured:grenade_launcher:anotherlauncher:idle'].target, '')
        self.assertTrue(self.state.slots['donor:idle_engl01_01'].active)

    def test_underbarrel_active_inputs_and_switches_follow_real_module_names(self):
        launcher = self.cfg.attachments.add()
        launcher.name, launcher.kind = 'Launcher', 'grenade_launcher'
        inactive = self.action('Idle_EnGL01_01')
        active = self.action('IdleActive-EnGL01_01')
        module_reload = self.action('Reload-EnGL01_01')
        shoot = self.action('Shoot-EnGL01_01')
        pairs = self.pairs('Idle_EnGL01_01', 'IdleActive-EnGL01_01', 'Reload-EnGL01_01',
                           'Shoot-EnGL01_01', 'SwitchOn-EnGL01_01', 'SwitchOff-EnGL01_01')
        families.refresh(self.scene, self.rig, pairs)
        self.assertEqual(self.state.slots['configured:grenade_launcher:launcher:module_reload'].action,
                         module_reload)
        self.assertEqual(self.state.slots['configured:grenade_launcher:launcher:shoot'].action, shoot)
        planned, consumed = families.transition_recipes(self.scene, pairs, set())
        self.assertEqual([(plan.name, plan.sources) for plan in planned], [
            ('SwitchOn-EnGL01_01', (inactive, active)), ('SwitchOff-EnGL01_01', (active, inactive))])
        self.assertIn('configured:grenade_launcher:launcher:active_idle', consumed)
        self.assertFalse(any(slot.active and slot.target.startswith('Switch') for slot in self.state.slots))

    def test_underbarrel_magazine_and_reload_outputs_wrap_their_authored_stages(self):
        launcher = self.cfg.attachments.add()
        launcher.name, launcher.kind = 'Launcher', 'grenade_launcher'
        idle = self.action('Idle_EnGL01_01')
        remove, insert, rack = (self.action(name) for name in ('remove_mag', 'insert_mag', 'bolt_rack'))
        pairs = self.pairs('Idle_01', 'Idle_EnGL01_01', 'Reload-MagDefault_EnGL01_01',
                           'Attach-MagBase_EnGL01_01', 'Detach-MagBase_EnGL01_01')
        families.refresh(self.scene, self.rig, pairs)
        planned, consumed = families.stage_recipes(self.scene, pairs, set())
        self.assertEqual([(plan.name, plan.sources, plan.stage_count) for plan in planned], [
            ('Reload-MagDefault_EnGL01_01', (remove, insert, rack, self.idle, idle), 3),
            ('Attach-MagBase_EnGL01_01', (insert, self.idle, idle), 1),
            ('Detach-MagBase_EnGL01_01', (remove, self.idle, idle), 1)])
        self.assertIn('configured:grenade_launcher:launcher:idle', consumed)
        self.state.slots['configured:grenade_launcher:launcher:idle'].action = None
        self.assertFalse(families.stage_recipes(self.scene, pairs, set())[0])
        self.assertTrue(any('Launcher idle' in warning for warning in families.recipe_warnings(
            self.scene, pairs, set())))

    def test_underbarrel_state_motion_keeps_independent_module_firing_and_reload_inputs(self):
        launcher = self.cfg.attachments.add()
        launcher.name, launcher.kind = 'Launcher', 'grenade_launcher'
        state_idle = self.action('Idle_EnGL01_01')
        jam, equip, unequip = (self.action(name) for name in ('break_bullet', 'equip', 'unequip'))
        pairs = self.pairs('Idle_01', 'Idle_EnGL01_01', 'break_bullet', 'equip', 'unequip',
                           'BreakBullet_EnGL01_01', 'Equip_EnGL01_01', 'Unequip_EnGL01_01',
                           'Shoot-EnGL01_01', 'Reload-EnGL01_01', 'Attach-EnGL01_01', 'Detach-EnGL01_01')
        families.refresh(self.scene, self.rig, pairs)
        planned, _consumed = families.pose_recipes(self.scene, pairs, set())
        self.assertEqual([(plan.name, plan.sources[0], plan.blend_in, plan.blend_out) for plan in planned], [
            ('BreakBullet_EnGL01_01', jam, 10, 10),
            ('Equip_EnGL01_01', equip, 0, 10), ('Unequip_EnGL01_01', unequip, 10, 0)])
        self.assertTrue(all(plan.sources[-2:] == (self.idle, state_idle) for plan in planned))
        self.assertFalse(families.derived_name('Shoot-EnGL01_01', self.scene))
        self.assertFalse(families.derived_name('Reload-EnGL01_01', self.scene))
        self.assertFalse(families.derived_name('Attach-EnGL01_01', self.scene))
        self.assertFalse(families.derived_name('Detach-EnGL01_01', self.scene))

    def test_unconfigured_native_underbarrel_state_keeps_normal_export_and_legacy_fallback(self):
        for name in ('remove_mag', 'insert_mag', 'bolt_rack'):
            self.action(name)
        pairs = self.pairs('Reload-MagDefault_EnGL01_01', 'Attach-MagBase_EnGL01_01',
                           'reload_gl_tactical_extended')
        families.refresh(self.scene, self.rig, pairs)
        planned, _consumed = families.stage_recipes(self.scene, pairs, set())
        self.assertEqual([plan.name for plan in planned], ['reload_gl_tactical_extended'])
        self.assertTrue(planned[0].fallback)
        self.assertFalse(families.derived_name('Reload-MagDefault_EnGL01_01', self.scene))
        self.assertFalse(any('EnGL01' in warning for warning in families.recipe_warnings(self.scene, pairs, set())))

    def test_underbarrel_recipes_do_not_guess_between_configured_modules(self):
        for name in ('Launcher', 'OtherLauncher'):
            launcher = self.cfg.attachments.add()
            launcher.name, launcher.kind = name, 'grenade_launcher'
        self.action('remove_mag')
        self.action('insert_mag')
        self.action('bolt_rack')
        pairs = self.pairs('Reload-MagDefault_EnGL01_01', 'SwitchOn-EnGL01_01')
        families.refresh(self.scene, self.rig, pairs)
        self.assertFalse(families.stage_recipes(self.scene, pairs, set())[0])
        self.assertFalse(families.transition_recipes(self.scene, pairs, set())[0])
        self.assertTrue(any('missing-or-ambiguous' in warning for warning in families.recipe_warnings(
            self.scene, pairs, set())))

    def test_underbarrel_scope_attachment_uses_its_configured_base_motion(self):
        launcher = self.cfg.attachments.add()
        launcher.name, launcher.kind = 'Launcher', 'grenade_launcher'
        scope = self.cfg.attachments.add()
        scope.name, scope.kind, scope.template_sid = 'CustomDot', 'scope', 'EN_X2Scope_1'
        attach = self.action('Attach-EnX2Scope01_01')
        idle = self.action('Idle_EnGL01_01')
        name = 'Attach-EnX2Scope01_EnGL01_01'
        pairs = self.pairs('Idle_01', 'Idle_EnGL01_01', 'Attach-EnX2Scope01_01', name)
        families.refresh(self.scene, self.rig, pairs)
        planned, consumed = families.pose_recipes(self.scene, pairs, set())
        self.assertEqual(planned[0].sources, (attach, self.idle, idle))
        self.assertIn('configured:scope:customdot:attach', consumed)

    @patch.object(export, 'fbx_frame_rate', return_value=30)
    @patch.object(export, 'fbx_take_duration', return_value=1)
    def test_authored_underbarrel_reload_override_prevents_a_competing_stage_recipe(self, _duration, _fps):
        launcher = self.cfg.attachments.add()
        launcher.name, launcher.kind = 'Launcher', 'grenade_launcher'
        for name in ('remove_mag', 'insert_mag', 'bolt_rack', 'Idle_EnGL01_01'):
            self.action(name)
        name = 'Reload-MagDefault_EnGL01_01'
        with tempfile.TemporaryDirectory() as folder:
            root = os.path.join(folder, 'donor')
            player = os.path.join(root, '_STALKER2', 'Animations', 'Player', 'smg', 'viper',
                                  'Reload', f'AS_fp_viper_{name}.fbx')
            weapon = os.path.join(root, '_STALKER2', 'Animations', 'Weapons', 'smg', 'viper',
                                  'AnimSequences', 'fp', 'Reload', f'AS_viper_fp_{name}.fbx')
            pairs = [(name, player, weapon)]
            families.refresh(self.scene, self.rig, pairs)
            self.state.slots['configured:grenade_launcher:launcher:reload'].action = self.custom
            basics = (self.scene.arsenal_export, SimpleNamespace(weapon_name='viper'),
                      self.rig, self.rig, 'custom', os.path.join(folder, 'export'), root)
            with patch.object(export, '_export_basics', return_value=basics), patch.object(
                    export.importer, '_scan_library', return_value=(pairs, [], [], [])):
                _rig, _backup, plans, errors = export._build_plans(bpy.context)
            self.assertEqual(errors, 0)
            self.assertEqual(len(plans), 1)
            self.assertIsInstance(plans[0][0], families.PlannedAssignment)
            self.assertEqual(plans[0][0].source, self.custom)
            self.state.slots['configured:grenade_launcher:launcher:reload'].action = None
            with patch.object(export, '_export_basics', return_value=basics), patch.object(
                    export.importer, '_scan_library', return_value=(pairs, [], [], [])):
                _rig, _backup, plans, errors = export._build_plans(bpy.context)
            self.assertEqual(errors, 0)
            self.assertEqual(len(plans), 1)
            self.assertIsInstance(plans[0][0], families.PlannedPose)
            self.assertEqual(plans[0][0].stage_count, 3)

    def test_canted_fire_uses_canted_pose_instead_of_generic_aim(self):
        aim = self.action('Idle_Aim_01')
        canted = self.action('OffsetAim-Idle_01')
        pairs = self.pairs('Idle_01', 'Idle_Aim_01', 'OffsetAim-Idle_01', 'Shoot_01',
                           'Shoot_OffsetAim01_01', 'Shoot_Aim_01')
        families.refresh(self.scene, self.rig, pairs)
        planned, _consumed = families.pose_recipes(self.scene, pairs, set())
        self.assertEqual([(plan.name, plan.sources[-1]) for plan in planned], [
            ('Shoot_OffsetAim01_01', canted), ('Shoot_Aim_01', aim)])

    def test_native_scope_donor_routes_custom_named_scope_fire_and_transitions(self):
        scope = self.cfg.attachments.add()
        scope.name, scope.kind, scope.template_sid = 'CustomDot', 'scope', 'EN_X2Scope_1'
        attach = self.action('Attach-EnX2Scope01_01')
        pose = self.action('Idle_Aim_Scope_X2')
        pairs = self.pairs('Idle_01', 'Shoot_01', 'Attach-EnX2Scope01_01',
                           'Shoot_Aim_EnX2Scope01_01', 'IdleToAimScopeX2_01', 'AimScopeX2ToIdle_01')
        families.refresh(self.scene, self.rig, pairs)
        self.assertEqual(self.state.slots['configured:scope:customdot:attach'].action, attach)
        self.assertEqual(self.state.slots['configured:scope:customdot:aim'].action, pose)
        planned, _consumed = families.pose_recipes(self.scene, pairs, set())
        self.assertEqual(planned[0].sources, (self.shoot, self.idle, pose))
        transitions, _consumed = families.transition_recipes(self.scene, pairs, set())
        self.assertEqual([plan.sources for plan in transitions], [(self.idle, pose), (pose, self.idle)])
        before = families._refresh_signature(self.scene, self.rig)
        scope.template_sid = 'EN_X4Scope_1'
        self.assertNotEqual(before, families._refresh_signature(self.scene, self.rig))

    def test_missing_scoped_transition_pose_keeps_generic_aim_without_guessing(self):
        aim = self.action('Idle_Aim_01')
        pairs = self.pairs('Idle_01', 'Idle_Aim_01', 'IdleToAimScopeX2_01')
        families.refresh(self.scene, self.rig, pairs)
        planned, _consumed = families.transition_recipes(self.scene, pairs, set())
        self.assertEqual(planned[0].sources, (self.idle, aim))

    def test_shotgun_active_inputs_do_not_reuse_main_weapon_reload(self):
        shotgun = self.cfg.attachments.add()
        shotgun.name, shotgun.kind = 'Shotgun', 'shotgun'
        module = self.action('Reload-BL01_01')
        tactical = self.action('Reload-BL01_Tactical_01')
        weapon = self.action('Reload-MagDefault_BL01_01')
        pairs = self.pairs('Reload-BL01_01', 'Reload-BL01_Tactical_01', 'Reload-MagDefault_BL01_01')
        families.refresh(self.scene, self.rig, pairs)
        self.assertEqual(self.state.slots['configured:shotgun:shotgun:module_reload'].action, module)
        self.assertEqual(self.state.slots['configured:shotgun:shotgun:module_tactical_reload'].action, tactical)
        self.assertEqual(self.state.slots['configured:shotgun:shotgun:reload'].action, weapon)
        self.assertTrue(self.state.slots['configured:shotgun:shotgun:reload'].optional)

    def test_changing_default_magazine_invalidates_mapping_and_moves_conditional_inputs(self):
        magazine = self.cfg.magazines.add()
        magazine.name, magazine.preinstalled = 'Increased', False
        families.refresh(self.scene, self.rig, [])
        before = families._refresh_signature(self.scene, self.rig)
        self.cfg.magazines[0].preinstalled = False
        magazine.preinstalled = True
        self.assertNotEqual(before, families._refresh_signature(self.scene, self.rig))
        families.refresh(self.scene, self.rig, [])
        self.assertFalse(self.state.slots['configured:mag:increased:remove_mag'].active)
        self.assertTrue(self.state.slots['configured:mag:default:remove_mag'].active)

    def test_scope_and_grip_slots_match_donor_names_without_guessing_between_grips(self):
        scope = self.cfg.attachments.add()
        scope.name, scope.kind = 'x4', 'scope'
        grip = self.cfg.attachments.add()
        grip.name, grip.kind = 'Foregrip', 'grip'
        pairs = self.pairs('shoot_aim_x4_scope', 'shoot_aim_x4_scope_end', 'grip_idle')
        families.refresh(self.scene, self.rig, pairs)
        self.assertFalse(any(slot.active and slot.target.startswith('shoot_aim') for slot in self.state.slots))
        self.assertEqual(self.state.slots['configured:grip:foregrip:idle'].target, 'grip_idle')
        other = self.cfg.attachments.add()
        other.name, other.kind = 'OtherGrip', 'grip'
        families.refresh(self.scene, self.rig, pairs)
        self.assertEqual(self.state.slots['configured:grip:foregrip:idle'].target, '')
        self.assertEqual(self.state.slots['configured:grip:othergrip:idle'].target, '')
        self.assertTrue(self.state.slots['donor:grip_idle'].active)
        self.cfg.attachments.remove(2)
        families.refresh(self.scene, self.rig, self.pairs('Idle_EnGrip01_01'))
        self.assertEqual(self.state.slots['configured:grip:foregrip:idle'].target, 'Idle_EnGrip01_01')
        families.refresh(self.scene, self.rig, self.pairs('grip_idle', 'Idle_EnGrip01_01'))
        self.assertEqual(self.state.slots['configured:grip:foregrip:idle'].target, '')
        self.assertTrue(self.state.slots['donor:grip_idle'].active)
        self.assertTrue(self.state.slots['donor:idle_engrip01_01'].active)

    def test_optional_inspect_slot_is_available_without_a_toggle_or_existing_action(self):
        families.refresh(self.scene, self.rig, [])
        self.assertTrue(self.state.slots['core:inspect'].active)
        self.assertEqual(self.state.slots['core:inspect'].target, 'inspect')
        self.assertIsNone(self.state.slots['core:inspect'].action)
        self.assertFalse(self.state.include_inspect)
        self.state.slots['core:inspect'].action = self.custom
        self.assertTrue(self.state.include_inspect)
        self.state.slots['core:inspect'].action = None
        self.assertFalse(self.state.include_inspect)

    def test_existing_inspect_donor_has_one_slot_and_preserves_its_name(self):
        clip = self.action('Inspect_01')
        families.refresh(self.scene, self.rig, self.pairs('Inspect_01'))
        slots = [slot for slot in self.state.slots if slot.active and slot.family == 'Inspect']
        self.assertEqual(len(slots), 1)
        self.assertEqual(slots[0].target, 'Inspect_01')
        self.assertEqual(slots[0].action, clip)

    def test_unknown_recipe_assignment_warns_instead_of_silent_export(self):
        families.refresh(self.scene, self.rig, [])
        self.state.slots['core:remove_mag'].action = self.custom
        plans, replaced, warnings = families.overrides(self.scene, self.rig)
        self.assertFalse(plans)
        self.assertFalse(replaced)
        self.assertTrue(any('Remove magazine' in warning and 'not exported' in warning for warning in warnings))

    def test_auto_matched_segment_and_normalized_alias_warn_until_confirmed(self):
        self.action('Remove magazine')
        self.action('unqeuip')
        families.refresh(self.scene, self.rig, self.pairs('unequip'))
        _plans, _replaced, warnings = families.overrides(self.scene, self.rig)
        self.assertTrue(any('Remove magazine' in warning and 'not exported' in warning for warning in warnings))
        self.assertTrue(any('unequip' in warning and 'confirm' in warning for warning in warnings))
        self.state.slots['core:unequip'].overridden = True
        plans, _replaced, warnings = families.overrides(self.scene, self.rig)
        self.assertEqual([(plan.name, plan.source.name) for plan in plans], [('unequip', 'unqeuip')])
        self.assertFalse(any('confirm' in warning for warning in warnings))

    def test_reload_recipes_use_stages_only_for_missing_donor_outputs(self):
        self.state.generate_recipes = True
        remove = self.action('remove_mag')
        insert = self.action('insert_mag')
        rack = self.action('bolt_rack')
        pairs = self.pairs('reload', 'reload_tactical', 'Reload-MagDefault_Renewal_01')
        families.refresh(self.scene, self.rig, pairs)
        planned, consumed = families.stage_recipes(self.scene, pairs, set())
        self.assertEqual([(plan.name, plan.sources) for plan in planned], [
            ('reload', (remove, insert, rack)),
            ('reload_tactical', (remove, insert)),
            ('Reload-MagDefault_Renewal_01', (insert,)),
        ])
        self.assertEqual(consumed, {'core:remove_mag', 'core:insert_mag', 'core:bolt_rack'})
        self.assertTrue(all(plan.reference == self.state.slots['core:idle'].action for plan in planned))
        idle = self.action('calibrated_idle')
        self.state.slots['core:idle'].action = idle
        self.state.slots['core:idle'].overridden = True
        planned, _consumed = families.stage_recipes(self.scene, pairs, set())
        self.assertTrue(all(plan.reference == idle for plan in planned))
        planned, _consumed = families.stage_recipes(self.scene, pairs, {'reload'})
        self.assertNotIn('reload', [plan.name for plan in planned])
        self.state.slots['core:insert_mag'].action = None
        planned, _consumed = families.stage_recipes(self.scene, pairs, set())
        self.assertFalse(planned)

    def test_pistol_special_reload_donors_remain_distinct_authored_inputs(self):
        names = ('reload_one_hand', 'reload_increased_one_hand', 'reload_tactical_one_hand',
                 'reload_increased_tactical_one_hand', 'reload_deadeye')
        authored = {name: self.action(name) for name in names}
        for name in ('remove_mag', 'insert_mag', 'bolt_rack'):
            self.action(name)
        pairs = self.pairs('reload_tactical', *names)
        families.refresh(self.scene, self.rig, pairs)
        recipes, _consumed = families.stage_recipes(self.scene, pairs, set())
        self.assertEqual([recipe.name for recipe in recipes], ['reload_tactical'])
        for name in names:
            self.assertIsNone(families.magazine_recipe(name))
            slot = self.state.slots['donor:' + name]
            self.assertTrue(slot.active)
            self.assertEqual(slot.action, authored[name])
        self.assertEqual(families.magazine_recipe('mag_base_attach'), ('default', ('insert_mag',)))
        self.assertEqual(families.magazine_recipe('mag_base_detach'), ('default', ('remove_mag',)))

    def test_optional_reload_start_precedes_only_empty_reload_stages(self):
        start = self.action('reload_start')
        remove = self.action('remove_mag')
        insert = self.action('insert_mag')
        rack = self.action('bolt_rack')
        pairs = self.pairs('reload', 'reload_increased', 'reload_tactical', 'reload_increased_tactical',
                           'reload_renewal', 'reload_renewal_increased', 'mag_base_attach', 'mag_base_detach')
        families.refresh(self.scene, self.rig, pairs)
        planned, consumed = families.stage_recipes(self.scene, pairs, set())
        by_name = {plan.name: plan.sources for plan in planned}
        self.assertEqual(by_name['reload'], (start, remove, insert, rack))
        self.assertEqual(by_name['reload_increased'], (start, remove, insert, rack))
        self.assertEqual(by_name['reload_tactical'], (remove, insert))
        self.assertEqual(by_name['reload_increased_tactical'], (remove, insert))
        self.assertEqual(by_name['reload_renewal'], (insert,))
        self.assertEqual(by_name['reload_renewal_increased'], (insert,))
        self.assertEqual(by_name['mag_base_attach'], (insert,))
        self.assertEqual(by_name['mag_base_detach'], (remove,))
        self.assertIn('core:reload_start', consumed)
        self.state.slots['core:reload_start'].action = None
        families.refresh(self.scene, self.rig, pairs)
        planned, consumed = families.stage_recipes(self.scene, pairs, set())
        self.assertEqual(next(plan.sources for plan in planned if plan.name == 'reload'), (remove, insert, rack))
        self.assertNotIn('core:reload_start', consumed)
        self.assertEqual(families.recipe_warnings(self.scene, pairs, {plan.name.casefold() for plan in planned}), [])
        _plans, _replaced, warnings = families.overrides(self.scene, self.rig, consumed)
        self.assertFalse(any('Start (Optional)' in warning for warning in warnings))

    def test_recipe_timelines_fit_donors_independently_preserve_edits_and_guard_export(self):
        for name in ('remove_mag', 'insert_mag', 'bolt_rack'):
            self.action(name)
        pairs = self.pairs('reload', 'reload_tactical')
        families.refresh(self.scene, self.rig, pairs)
        saved_fps = self.scene.render.fps, self.scene.render.fps_base
        self.scene.render.fps, self.scene.render.fps_base = 30, 1
        try:
            with patch.object(export, 'fbx_frame_rate', return_value=30), patch.object(
                    export, 'fbx_take_duration', side_effect=lambda path: 1.4 if 'tactical' in path else 1.9):
                families.refresh_timelines(self.scene, pairs)
                full, tactical = self.state.timelines['reload'], self.state.timelines['reload_tactical']
                self.assertEqual(full.end_frame, 57)
                self.assertEqual(tactical.end_frame, 42)
                self.assertEqual([(stage.start, stage.end) for stage in tactical.stages], [(0, 21), (21, 42)])
                plans, _consumed = families.stage_recipes(self.scene, pairs, set())
                recipe = next(plan for plan in plans if plan.name == 'reload_tactical')
                with variants.resolved_plans(self.scene, self.rig, [(recipe, None, [])]) as resolved:
                    self.assertEqual(tuple(resolved[0][0].frame_range), (1, 43))
                tactical.stages[0].end = 18
                families.refresh_timelines(self.scene, pairs)
                self.assertEqual(tactical.stages[0].end, 18)
                self.assertEqual(full.end_frame, 57)
                with variants.resolved_plans(self.scene, self.rig, [(recipe, None, [])]) as resolved:
                    self.assertEqual(tuple(resolved[0][0].frame_range), (1, 43))
                self.state.edit_event_timing = True
                with self.assertRaisesRegex(export.RecipeSkipped, 'notify placement'):
                    with variants.resolved_plans(self.scene, self.rig, [(recipe, None, [])]):
                        self.fail('Custom timing must not export without verified events.')
                with variants.resolved_plans(self.scene, self.rig, [(recipe, None, [])], exporting=False) as resolved:
                    self.assertEqual(tuple(resolved[0][0].frame_range), (1, 43))
                families.refresh_timelines(self.scene, pairs, reset='reload_tactical')
                self.assertEqual(tactical.stages[0].end, 21)
                self.assertEqual(bpy.ops.anim.arsenal_reorder_recipe(
                    recipe_name='reload_tactical', index=0, direction=1), {'FINISHED'})
                reordered = next(plan for plan in families.stage_recipes(self.scene, pairs, set())[0]
                                 if plan.name == 'reload_tactical')
                self.assertEqual(reordered.sources, tuple(reversed(recipe.sources)))
                self.assertEqual(families.recipe_timing(self.scene, reordered, exporting=False)['layout'],
                                 [(0, 21), (21, 42)])
                tactical.binding = 'changed donor'
                with self.assertRaisesRegex(ValueError, 'reset its recipe'):
                    families.refresh_timelines(self.scene, pairs)
                self.assertTrue(tactical.active, 'Stale timelines must remain visible so the user can reset them.')
                families.refresh_timelines(self.scene, pairs, reset='reload_tactical')
        finally:
            self.state.edit_event_timing = False
            self.scene.render.fps, self.scene.render.fps_base = saved_fps

    def test_recipe_preview_uses_layout_and_restores_action_frame_rate_and_range(self):
        for name in ('remove_mag', 'insert_mag', 'bolt_rack'):
            self.action(name)
        pairs = self.pairs('reload_tactical')
        families.refresh(self.scene, self.rig, pairs)
        with patch.object(export, 'fbx_frame_rate', return_value=30), patch.object(
                export, 'fbx_take_duration', return_value=1.4):
            families.refresh_timelines(self.scene, pairs)
        original = self.rig.animation_data.action
        before = set(bpy.data.actions)
        saved = self.scene.render.fps, self.scene.render.fps_base, self.scene.frame_start, self.scene.frame_end
        try:
            with patch.object(export, 'find_export_rig', return_value=(self.rig, None)), patch.object(
                    export.importer, '_scan_library', return_value=(pairs, [], [], [])):
                self.assertEqual(bpy.ops.anim.arsenal_variant_preview(recipe_name='reload_tactical'), {'FINISHED'})
            self.assertEqual(self.scene.render.fps / self.scene.render.fps_base, 30)
            self.assertEqual(tuple(self.rig.animation_data.action.frame_range), (1, 43))
            variants.clear_previews(self.scene)
            self.assertEqual(self.rig.animation_data.action, original)
            self.assertEqual((self.scene.render.fps, self.scene.render.fps_base,
                              self.scene.frame_start, self.scene.frame_end), saved)
            self.assertEqual(set(bpy.data.actions), before)
        finally:
            variants.clear_previews(self.scene)

    def test_donor_fitted_recipe_exports_exact_original_duration(self):
        for name in ('remove_mag', 'insert_mag'):
            self.action(name)
        saved = (self.scene.render.fps, self.scene.render.fps_base,
                 self.scene.frame_start, self.scene.frame_end)
        self.scene.render.fps, self.scene.render.fps_base = 30, 1
        self.scene.frame_start, self.scene.frame_end = 1, 43
        try:
            with tempfile.TemporaryDirectory() as folder:
                donor, player, weapon = [str(Path(folder) / filename)
                                         for filename in ('donor.fbx', 'player.fbx', 'weapon.fbx')]
                export.export_fbx(bpy.context, self.rig, donor)
                pairs = [('reload_tactical', donor, donor)]
                families.refresh(self.scene, self.rig, pairs)
                families.refresh_timelines(self.scene, pairs)
                recipe = families.stage_recipes(self.scene, pairs, set())[0][0]
                self.assertEqual(recipe.timeline.end_frame, 42)
                bone = self.rig.pose.bones[0]
                with patch.object(export, 'resolve_animation_mapping',
                                  return_value=([(bone.name, bone.name, 'rot_loc')], [])):
                    written, failures = export.run_exports(bpy.context, self.rig, self.rig, [
                        (recipe, None, [('player', donor, player), ('weapon', donor, weapon)])])
                self.assertEqual(failures, [])
                self.assertEqual(written, [player, weapon])
                for path in written:
                    self.assertAlmostEqual(export.fbx_take_duration(path), 1.4, places=6)
                self.assertEqual([tuple(action.frame_range) for action in recipe.sources], [(1, 5), (1, 5)])
        finally:
            (self.scene.render.fps, self.scene.render.fps_base,
             self.scene.frame_start, self.scene.frame_end) = saved

    def test_optional_reload_start_is_first_after_refreshing_an_existing_mapping(self):
        families.refresh(self.scene, self.rig, [])
        index = self.state.slots.find('core:reload_start')
        if index >= 0:
            self.state.slots.remove(index)
        families.refresh(self.scene, self.rig, [])
        reloads = [slot for slot in self.state.slots if slot.active and slot.family == 'Reload']
        self.assertEqual(reloads[0].label, 'Start (Optional)')
        self.assertTrue(reloads[0].optional)
        self.assertIsNone(reloads[0].action)
        _plans, _replaced, warnings = families.overrides(self.scene, self.rig)
        self.assertFalse(any('Start (Optional)' in warning for warning in warnings))
        from stalker2_arsenal import variant_editor
        texts = []

        class Layout:
            def row(self, **kwargs):
                return self

            box = row

            def label(self, **kwargs):
                texts.append(kwargs.get('text', ''))

            def prop(self, owner, prop, **kwargs):
                texts.append(kwargs.get('text', ''))

            def operator(self, *args, **kwargs):
                return SimpleNamespace()

        self.state.sections['Reload'].expanded = True
        with patch.object(families, 'request_refresh'), \
                patch.object(export, 'find_export_rig', return_value=(self.rig, self.rig)):
            variant_editor.ARSENAL_PT_AnimationFamilies.draw(
                SimpleNamespace(layout=Layout()), SimpleNamespace(scene=self.scene))
        self.assertIn('Reload (0/3)', texts)
        self.assertIn('Optional', texts)
        self.assertEqual(texts.count('Missing'), 3)
        self.assertLess(texts.index('Start (Optional)'), texts.index('Remove magazine'))

    def test_optional_reload_start_is_shared_with_configured_extended_magazine_stages(self):
        start = self.action('reload_start')
        remove = self.action('remove_increased_magazine')
        insert = self.action('insert_increased_magazine')
        rack = self.action('bolt_rack')
        magazine = self.cfg.magazines.add()
        magazine.name = 'Increased'
        pairs = self.pairs('reload_increased', 'reload_increased_tactical')
        families.refresh(self.scene, self.rig, pairs)
        planned, consumed = families.stage_recipes(self.scene, pairs, set())
        self.assertEqual([plan.sources for plan in planned], [(start, remove, insert, rack), (remove, insert)])
        self.assertEqual(consumed, {'core:reload_start', 'core:bolt_rack',
                                   'configured:mag:increased:remove_mag', 'configured:mag:increased:insert_mag'})

    def test_initialized_families_generate_despite_legacy_toggle_being_off(self):
        self.action('remove_mag')
        self.action('insert_mag')
        self.action('bolt_rack')
        self.action('idle_aim')
        pairs = self.pairs('reload', 'reload_increased', 'shoot_aim')
        self.assertFalse(families.stage_recipes(self.scene, pairs, set())[0])
        self.assertFalse(families.pose_recipes(self.scene, pairs, set())[0])
        families.refresh(self.scene, self.rig, pairs)
        self.assertTrue(self.state.generate_recipes)
        self.state.generate_recipes = False
        self.assertTrue(families.stage_recipes(self.scene, pairs, set())[0])
        self.assertTrue(families.pose_recipes(self.scene, pairs, set())[0])

    @patch.object(export, 'fbx_frame_rate', return_value=30)
    @patch.object(export, 'fbx_take_duration', return_value=1)
    def test_disabled_action_mapping_exports_template_named_actions_only(self, _duration, _fps):
        for name in ('remove_mag', 'insert_mag', 'bolt_rack'):
            self.action(name)
        authored = self.action('reload')
        with tempfile.TemporaryDirectory() as output:
            root = os.path.join(output, 'donor')
            pair = ('reload',
                    os.path.join(root, '_STALKER2', 'Animations', 'Player', 'smg', 'viper',
                                 'Reload', 'AS_fp_viper_reload.fbx'),
                    os.path.join(root, '_STALKER2', 'Animations', 'Weapons', 'smg', 'viper',
                                 'AnimSequences', 'fp', 'Reload', 'AS_viper_fp_reload.fbx'))
            families.refresh(self.scene, self.rig, [pair])
            settings = self.scene.arsenal_export
            basics = (settings, SimpleNamespace(weapon_name='viper'), self.rig, self.rig,
                      'custom', os.path.join(output, 'export'), root)

            def plan():
                with patch.object(export, '_export_basics', return_value=basics), patch.object(
                        export.importer, '_scan_library', return_value=([pair], [], [], [])):
                    _rig, _backup, plans, errors = export._build_plans(bpy.context)
                self.assertEqual(errors, 0)
                return [action for action, _slot, _outputs in plans]

            # Files refreshed before the switch existed keep their mapping.
            self.assertTrue(self.state.enabled)
            self.assertIsInstance(plan()[0], families.PlannedStages)
            self.state.enabled = False
            self.assertEqual(plan(), [authored])
            self.assertNotIn('Action Mapping', [item.name for item in settings.actions])
            self.assertIsNone(families.grip_slot(self.scene))
            self.assertTrue(self.state.initialized)
            self.state.enabled = True
            self.assertIsInstance(plan()[0], families.PlannedStages)

    def test_derived_authored_reload_is_retained_but_not_a_selectable_input(self):
        self.state.generate_recipes = True
        self.action('remove_mag')
        self.action('insert_mag')
        self.action('bolt_rack')
        authored = self.action('Reload_MagDefault_Tactical')
        pairs = self.pairs('Reload-MagDefault_Tactical_01')
        families.refresh(self.scene, self.rig, pairs)
        self.assertNotIn('donor:reload-magdefault_tactical_01', self.state.slots)
        planned, _consumed = families.stage_recipes(self.scene, pairs, set())
        self.assertEqual([plan.name for plan in planned], ['Reload-MagDefault_Tactical_01'])
        self.assertIn(authored, bpy.data.actions[:])

    def test_configured_magazine_recipes_reuse_insert_and_remove_stages(self):
        self.state.generate_recipes = True
        remove = self.action('remove_increased_magazine')
        insert = self.action('insert_increased_magazine')
        magazine = self.cfg.magazines.add()
        magazine.name, magazine.preinstalled = 'Increased', False
        pairs = self.pairs('mag_increased_attach', 'Detach-MagIncreased_01')
        families.refresh(self.scene, self.rig, pairs)
        planned, consumed = families.stage_recipes(self.scene, pairs, set())
        self.assertEqual([(plan.name, plan.sources) for plan in planned], [
            ('mag_increased_attach', (insert,)), ('Detach-MagIncreased_01', (remove,))])
        self.assertEqual(consumed, {'configured:mag:increased:remove_mag',
                                    'configured:mag:increased:insert_mag'})

    def test_reload_fallback_uses_standard_stages_and_respects_existing_outputs(self):
        self.state.generate_recipes = True
        remove = self.action('remove_mag')
        insert = self.action('insert_mag')
        rack = self.action('bolt_rack')
        pairs = self.pairs('reload', 'reload_increased', 'reload_tactical', 'reload_increased_tactical',
                           'reload_gl_tactical_extended')
        families.refresh(self.scene, self.rig, pairs)
        planned, _consumed = families.stage_recipes(self.scene, pairs, set())
        by_name = {plan.name: plan for plan in planned}
        self.assertEqual(by_name['reload_increased'].sources, (remove, insert, rack))
        self.assertTrue(by_name['reload_increased'].fallback)
        self.assertEqual(by_name['reload_increased_tactical'].sources, (remove, insert))
        self.assertTrue(by_name['reload_increased_tactical'].fallback)
        self.assertEqual(by_name['reload_gl_tactical_extended'].sources, (remove, insert))
        planned, _consumed = families.stage_recipes(self.scene, pairs, {'reload_increased'})
        self.assertNotIn('reload_increased', [plan.name for plan in planned])

    def test_complete_authored_reload_is_not_used_instead_of_missing_stages(self):
        self.state.generate_recipes = True
        original = self.action('reload')
        pairs = self.pairs('reload', 'reload_increased')
        families.refresh(self.scene, self.rig, pairs)
        planned, _consumed = families.stage_recipes(self.scene, pairs, {'reload', self.custom.name},
                                                     [original, self.custom])
        self.assertFalse(planned)

    def test_aim_recipe_uses_confirmed_core_actions_only(self):
        self.state.generate_recipes = True
        aim = self.action('Idle_Aim_01')
        pairs = self.pairs('Idle_01', 'Idle_Aim_01', 'Shoot_01', 'Shoot_Aim_01')
        families.refresh(self.scene, self.rig, pairs)
        planned, consumed = families.pose_recipes(self.scene, pairs, set())
        self.assertEqual([(plan.name, plan.sources) for plan in planned],
                         [('Shoot_Aim_01', (self.shoot, self.idle, aim))])
        self.assertEqual(consumed, {'core:shoot', 'core:idle', 'core:idle_aim'})
        planned, _consumed = families.pose_recipes(self.scene, pairs, {'shoot_aim_01'})
        self.assertFalse(planned)
        self.state.slots['core:idle_aim'].action = None
        planned, _consumed = families.pose_recipes(self.scene, pairs, set())
        self.assertFalse(planned)

    def test_scoped_fire_uses_configured_scope_pose_without_changing_other_aim_outputs(self):
        aim = self.action('idle_aim')
        scoped = self.action('custom_scope_pose')
        scope = self.cfg.attachments.add()
        scope.name, scope.kind = 'EN_GoloScope_1', 'scope'
        pairs = self.pairs('Idle_01', 'Shoot_01', 'sight_holographic_attach',
                           'shoot_aim', 'shoot_aim_scope_holographic', 'shoot_aim_scope_holographic_end',
                           'empty_click_aim_scope_holographic')
        end = self.action('shoot_end')
        click = self.action('empty_click')
        families.refresh(self.scene, self.rig, pairs)
        key = 'configured:scope:en_goloscope_1:aim'
        slot = self.state.slots[key]
        self.assertTrue(slot.optional)
        self.assertIsNone(slot.action)
        self.state.slots[key].action = scoped
        planned, consumed = families.pose_recipes(self.scene, pairs, set())
        self.assertEqual([(plan.name, plan.sources) for plan in planned], [
            ('shoot_aim', (self.shoot, self.idle, aim)),
            ('shoot_aim_scope_holographic', (self.shoot, self.idle, scoped)),
            ('shoot_aim_scope_holographic_end', (end, self.idle, scoped)),
            ('empty_click_aim_scope_holographic', (click, self.idle, scoped))])
        self.assertIn(key, consumed)
        self.state.slots['core:idle_aim'].action = None
        planned, _consumed = families.pose_recipes(self.scene, pairs, set())
        self.assertEqual([plan.name for plan in planned],
                         ['shoot_aim_scope_holographic', 'shoot_aim_scope_holographic_end',
                          'empty_click_aim_scope_holographic'])
        warnings = families.recipe_warnings(self.scene, pairs, {plan.name.casefold() for plan in planned})
        self.assertEqual(len(warnings), 1)
        self.assertIn('shoot_aim: not generated', warnings[0])
        self.assertIn('Aim pose', warnings[0])
        self.state.slots['core:idle_aim'].action = aim
        self.state.slots[key].action = None
        families.refresh(self.scene, self.rig, pairs)
        planned, _consumed = families.pose_recipes(self.scene, pairs, set())
        self.assertTrue(all(plan.sources[-1] == aim for plan in planned))
        self.assertEqual(families.recipe_warnings(self.scene, pairs, {plan.name.casefold() for plan in planned}), [])

    def test_scope_pose_routes_by_native_tag_and_never_uses_another_scopes_pose(self):
        aim = self.action('idle_aim')
        first = self.action('idle_aim_scope_holographic')
        second = self.action('idle_aim_x4_scope')
        for name in ('holographic', 'x4'):
            scope = self.cfg.attachments.add()
            scope.name, scope.kind = name, 'scope'
        pairs = self.pairs('Idle_01', 'Shoot_01', 'shoot_aim_scope_holographic',
                           'shoot_aim_x4_scope', 'shoot_aim_x8_scope')
        families.refresh(self.scene, self.rig, pairs)
        planned, consumed = families.pose_recipes(self.scene, pairs, set())
        self.assertEqual([plan.sources[-1] for plan in planned], [first, second, aim])
        self.assertIn('configured:scope:holographic:aim', consumed)
        self.assertIn('configured:scope:x4:aim', consumed)
        self.cfg.attachments.clear()
        families.refresh(self.scene, self.rig, pairs)
        planned, _consumed = families.pose_recipes(self.scene, pairs, set())
        self.assertTrue(all(plan.sources[-1] == aim for plan in planned))

    def test_multiple_scopes_for_one_native_tag_reject_selected_pose_instead_of_guessing(self):
        self.action('idle_aim')
        for name in ('holographic', 'scope_holographic'):
            scope = self.cfg.attachments.add()
            scope.name, scope.kind = name, 'scope'
        pairs = self.pairs('Idle_01', 'Shoot_01', 'shoot_aim_scope_holographic')
        families.refresh(self.scene, self.rig, pairs)
        self.state.slots['configured:scope:holographic:aim'].action = self.custom
        with self.assertRaisesRegex(ValueError, 'multiple configured scopes'):
            families.pose_recipes(self.scene, pairs, set())
        self.assertEqual(families.pose_recipes(self.scene, pairs, {'shoot_aim_scope_holographic'}), ([], set()))
        self.assertEqual(families.recipe_warnings(self.scene, pairs, {'shoot_aim_scope_holographic'}), [])

    def test_aim_recipe_does_not_use_unconfirmed_alias(self):
        self.state.generate_recipes = True
        self.action('idle_aim')
        pairs = self.pairs('idle', 'idle_aim', 'shoot', 'shoot_aim')
        families.refresh(self.scene, self.rig, pairs)
        self.assertEqual(self.state.slots['core:shoot'].action, self.shoot)
        planned, _consumed = families.pose_recipes(self.scene, pairs, set())
        self.assertFalse(planned)
        self.state.slots['core:idle'].overridden = True
        self.state.slots['core:shoot'].overridden = True
        planned, _consumed = families.pose_recipes(self.scene, pairs, set())
        self.assertEqual([plan.name for plan in planned], ['shoot_aim'])

    @patch.object(export, 'fbx_frame_rate', return_value=30)
    @patch.object(export, 'fbx_take_duration', return_value=1)
    def test_reload_recipe_planning_keeps_authored_actions_and_warns(self, _duration, _fps):
        self.state.generate_recipes = True
        remove = self.action('remove_mag')
        insert = self.action('insert_mag')
        rack = self.action('bolt_rack')
        authored_reload = self.action('reload')
        with tempfile.TemporaryDirectory() as output:
            root = os.path.join(output, 'donor')
            player = os.path.join(root, '_STALKER2', 'Animations', 'Player', 'smg', 'viper',
                                  'Reload', 'AS_fp_viper_reload.fbx')
            weapon = os.path.join(root, '_STALKER2', 'Animations', 'Weapons', 'smg', 'viper',
                                  'AnimSequences', 'fp', 'Reload', 'AS_viper_fp_reload.fbx')
            pair = ('reload', player, weapon)
            extended = ('reload_increased', player.replace('reload.fbx', 'reload_increased.fbx'),
                        weapon.replace('reload.fbx', 'reload_increased.fbx'))
            families.refresh(self.scene, self.rig, [pair, extended])
            settings = self.scene.arsenal_export
            basics = (settings, SimpleNamespace(weapon_name='viper'), self.rig, self.rig,
                      'custom', os.path.join(output, 'export'), root)
            with patch.object(export, '_export_basics', return_value=basics), patch.object(
                    export.importer, '_scan_library', return_value=([pair, extended], [], [], [])):
                _rig, _backup, plans, errors = export._build_plans(bpy.context)
            self.assertEqual(errors, 0)
            self.assertEqual(len(plans), 2)
            recipe = plans[0][0]
            self.assertIsInstance(recipe, families.PlannedStages)
            self.assertEqual(recipe.sources, (remove, insert, rack))
            self.assertIn(authored_reload, bpy.data.actions[:])
            self.assertTrue(any(item.name == 'reload' and 'gameplay-event' in item.status
                                for item in export.warning_actions(settings)))
            self.assertTrue(any(item.name == 'reload' and 'generated motion' in item.status
                                for item in export.warning_actions(settings)))
            self.assertTrue(any(item.name == 'reload_increased' and 'fallback' in item.status
                                for item in export.warning_actions(settings)))
            self.assertFalse(any(item.name in {'remove_mag', 'insert_mag', 'bolt_rack'}
                                 for item in export.skipped_actions(settings)))
            self.assertFalse(any('verified recipe' in item.status and
                                 any(label in item.status for label in ('Remove magazine', 'Insert magazine',
                                                                        'Bolt rack'))
                                 for item in settings.actions))

    def test_saved_slots_retain_manual_assignment_and_inactive_entries(self):
        families.refresh(self.scene, self.rig, self.pairs('Shoot_01'))
        self.state.slots['core:shoot'].action = self.custom
        self.state.generate_recipes = True
        timeline = self.state.timelines.add()
        timeline.name, timeline.end_frame, timeline.fps = 'reload_tactical', 42, 30
        stage = timeline.stages.add()
        stage.slot_key, stage.start, stage.end = 'core:remove_mag', 0, 18
        with tempfile.TemporaryDirectory() as output:
            path = str(Path(output) / 'families.blend')
            bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
            with bpy.data.libraries.load(path, link=False) as (available, loaded):
                loaded.scenes = available.scenes
            scene = loaded.scenes[0]
            try:
                slot = scene.arsenal_families.slots['core:shoot']
                loaded_rig = next(obj for obj in scene.objects if obj.type == 'ARMATURE')
                self.assertEqual(slot.action, loaded_rig.animation_data.action)
                self.assertTrue(slot.action.name.startswith(self.custom.name))
                self.assertTrue(slot.overridden)
                self.assertEqual(slot.target, 'Shoot_01')
                self.assertTrue(scene.arsenal_families.generate_recipes)
                loaded_timeline = scene.arsenal_families.timelines['reload_tactical']
                self.assertEqual(loaded_timeline.end_frame, 42)
                self.assertEqual(loaded_timeline.stages[0].slot_key, 'core:remove_mag')
                self.assertEqual(loaded_timeline.stages[0].end, 18)
            finally:
                objects = list(scene.objects)
                bpy.data.scenes.remove(scene)
                for obj in objects:
                    data = obj.data
                    bpy.data.objects.remove(obj, do_unlink=True)
                    if isinstance(data, bpy.types.Armature) and data.users == 0:
                        bpy.data.armatures.remove(data)

    def test_explicit_donor_override_plans_exact_target_and_keeps_actions(self):
        with tempfile.TemporaryDirectory() as output:
            root = os.path.join(output, 'donor')
            player = os.path.join(root, '_STALKER2', 'Animations', 'Player', 'smg', 'viper',
                                  'Shoot', 'AS_fp_viper_Shoot_01.fbx')
            weapon = os.path.join(root, '_STALKER2', 'Animations', 'Weapons', 'smg', 'viper',
                                  'AnimSequences', 'fp', 'Shoot', 'AS_viper_fp_Shoot_01.fbx')
            pair = ('Shoot_01', player, weapon)
            families.refresh(self.scene, self.rig, [pair])
            self.state.slots['core:shoot'].action = self.custom
            settings = self.scene.arsenal_export
            basics = (settings, SimpleNamespace(weapon_name='viper'), self.rig, self.rig,
                      'custom', os.path.join(output, 'export'), root)
            with patch.object(export, '_export_basics', return_value=basics), patch.object(
                    export.importer, '_scan_library', return_value=([pair], [], [], [])):
                _rig, _backup, plans, errors = export._build_plans(bpy.context)
            self.assertEqual(errors, 0)
            self.assertEqual(len(plans), 1)
            action, slot, outputs = plans[0]
            self.assertIsInstance(action, families.PlannedAssignment)
            self.assertEqual(action.source, self.custom)
            self.assertEqual(os.path.basename(outputs[0][2]), 'AS_fp_custom_Shoot_01.fbx')
            from stalker2_arsenal import animation_variants
            with animation_variants.resolved_plans(self.scene, self.rig, plans) as resolved:
                self.assertEqual(resolved[0][0], self.custom)
                self.assertEqual(resolved[0][1], slot)
            self.assertIn(self.shoot, bpy.data.actions[:])
            self.assertIn(self.custom, bpy.data.actions[:])

    def test_assigned_action_is_exported_without_mutating_authored_actions(self):
        bone = self.rig.pose.bones[0]
        self.rig.animation_data.action = self.custom
        bone.location.x = 2
        bone.keyframe_insert('location', frame=1)
        bone.location.x = 6
        bone.keyframe_insert('location', frame=5)
        with tempfile.TemporaryDirectory() as output:
            donor = str(Path(output) / 'donor.fbx')
            player = str(Path(output) / 'player.fbx')
            weapon = str(Path(output) / 'weapon.fbx')
            self.scene.frame_start, self.scene.frame_end = 1, 5
            export.export_fbx(bpy.context, self.rig, donor)
            slot = export.rig_action_slot(self.custom, self.rig)
            before = set(bpy.data.actions)
            plan = [(families.PlannedAssignment('Shoot_01', self.custom), slot,
                     [('player', donor, player), ('weapon', donor, weapon)])]
            mapping = [(bone.name, bone.name, 'rot_loc')]
            with patch.object(export, 'resolve_animation_mapping', return_value=(mapping, [])):
                written, failures = export.run_exports(bpy.context, self.rig, self.rig, plan)
            self.assertEqual(failures, [])
            self.assertEqual(written, [player, weapon])
            self.assertEqual(set(bpy.data.actions), before)
            objects, actions, armature, action = export.importer._import_fbx(player)
            try:
                self.scene.frame_set(int(action.frame_range[0]))
                first = (armature.matrix_world @ armature.pose.bones[bone.name].matrix).translation.copy()
                self.scene.frame_set(int(action.frame_range[1]))
                last = (armature.matrix_world @ armature.pose.bones[bone.name].matrix).translation.copy()
                self.assertAlmostEqual(first.length / (last - first).length, 0.5, places=4)
            finally:
                export.importer._remove_imported(objects, actions)
            self.assertEqual(self.rig.animation_data.action, self.custom)

    def test_reload_recipe_fbx_round_trip_preserves_authored_duration_and_blends_joins(self):
        bone = self.rig.pose.bones[0]

        def stage(name, start, end):
            action = bpy.data.actions.new(name)
            self.rig.animation_data.action = action
            for frame, value in ((1, start), (5, end)):
                bone.location.x = value
                bone.keyframe_insert('location', frame=frame)
            return action

        stages = (stage('reload_start', 0, 4), stage('remove_mag', 4, 8),
                  stage('insert_mag', 8, 12), stage('bolt_rack', 12, 16))
        donor_action = self.action('donor_motion')
        self.rig.animation_data.action = donor_action
        bone.keyframe_insert('location', frame=17)
        settings = self.scene.arsenal_export
        settings.actions.clear()
        item = settings.actions.add()
        item.name, item.status = 'reload', 'Warning: composed from reload stages'
        with tempfile.TemporaryDirectory() as output:
            donor, short_donor = str(Path(output) / 'donor.fbx'), str(Path(output) / 'short.fbx')
            player, weapon = str(Path(output) / 'player.fbx'), str(Path(output) / 'weapon.fbx')
            self.scene.frame_start, self.scene.frame_end = 1, 17
            export.export_fbx(bpy.context, self.rig, donor)
            self.scene.frame_end = 5
            export.export_fbx(bpy.context, self.rig, short_donor)
            before = set(bpy.data.actions)
            families.refresh(self.scene, self.rig, [('reload', donor, donor)])
            recipes, _consumed = families.stage_recipes(self.scene, [('reload', donor, donor)], set())
            recipe = recipes[0]
            self.assertEqual(recipe.sources, stages)
            mapping = [(bone.name, bone.name, 'rot_loc')]
            with patch.object(export, 'resolve_animation_mapping', return_value=(mapping, [])):
                written, failures = export.run_exports(bpy.context, self.rig, self.rig, [
                    (recipe, None, [('player', donor, player), ('weapon', donor, weapon)])])
            self.assertEqual(failures, [])
            self.assertEqual(written, [player, weapon])
            self.assertEqual(set(bpy.data.actions), before)
            objects, actions, armature, action = export.importer._import_fbx(player)
            try:
                start = int(action.frame_range[0])
                positions = []
                for frame in (start, start + 4, start + 8, start + 12, start + 16):
                    self.scene.frame_set(frame)
                    positions.append((armature.matrix_world @ armature.pose.bones[bone.name].matrix).translation.copy())
                distances = [(positions[index + 1] - positions[index]).length for index in range(4)]
                self.assertGreater(distances[0], 0)
                self.assertAlmostEqual(distances[1] / distances[0], 1, places=4)
                self.assertAlmostEqual(distances[2] / distances[0], 1, places=4)
                self.assertAlmostEqual(distances[3] / distances[0], 1, places=4)
            finally:
                export.importer._remove_imported(objects, actions)
            short_player, short_weapon = str(Path(output) / 'short_player.fbx'), str(Path(output) / 'short_weapon.fbx')
            Path(short_player).write_bytes(b'old player')
            Path(short_weapon).write_bytes(b'old weapon')
            with patch.object(export, 'resolve_animation_mapping', return_value=(mapping, [])):
                written, failures = export.run_exports(bpy.context, self.rig, self.rig, [
                    (recipe, None, [('player', short_donor, short_player), ('weapon', donor, short_weapon)])])
            self.assertEqual(written, [short_player, short_weapon])
            self.assertEqual(failures, [])
            self.assertAlmostEqual(export.fbx_take_duration(short_player),
                                   export.fbx_take_duration(donor), places=6)
            self.assertNotEqual(Path(short_player).read_bytes(), b'old player')
            self.assertNotEqual(Path(short_weapon).read_bytes(), b'old weapon')
            self.assertEqual(set(bpy.data.actions), before)
            self.assertEqual(self.rig.animation_data.action, donor_action)
            source_slot = export.rig_action_slot(stages[0], self.rig)
            curve = next(curve for curve in export.action_slot_curves(stages[0], source_slot)
                         if curve.data_path == bone.path_from_id('location') and curve.array_index == 0)
            curve.keyframe_points[-1].co.y += 1
            curve.update()
            bad_player, bad_weapon = str(Path(output) / 'bad_player.fbx'), str(Path(output) / 'bad_weapon.fbx')
            with patch.object(export, 'resolve_animation_mapping', return_value=(mapping, [])):
                written, failures = export.run_exports(bpy.context, self.rig, self.rig, [
                    (recipe, None, [('player', donor, bad_player), ('weapon', donor, bad_weapon)])])
            self.assertEqual(written, [bad_player, bad_weapon])
            self.assertEqual(failures, [])
            self.assertTrue(Path(bad_player).exists())
            self.assertTrue(Path(bad_weapon).exists())
            self.assertEqual(set(bpy.data.actions), before)

    def test_authored_duration_manifest_excludes_stale_and_unexported_recipe_paths(self):
        from stalker2_arsenal import export_unreal

        with tempfile.TemporaryDirectory() as folder:
            player = os.path.join(folder, 'Player', 'reload.fbx')
            stale = os.path.join(folder, 'Weapon', 'stale.fbx')
            settings = SimpleNamespace(actions=[
                SimpleNamespace(recipe_files=json.dumps([player, stale])),
                SimpleNamespace(recipe_files='')])
            self.assertEqual(export_unreal.recipe_animations(
                settings, folder, '/TestMod', {'player': ['Player/reload.fbx'], 'weapon': []}),
                ['/TestMod/Player/reload'])
            self.assertEqual(export_unreal.recipe_animations(
                SimpleNamespace(), folder, '/TestMod', {'player': ['Player/reload.fbx']}), [])

    def test_underbarrel_composed_reload_fbx_keeps_endpoints_middle_timing_and_sources(self):
        from stalker2_arsenal.animation_cache import action_data
        bone = self.rig.pose.bones[0]

        def stage(name, first, last):
            action = self.action(name)
            self.rig.animation_data.action = action
            for frame, value in ((1, first), (5, last)):
                bone.location.x = value
                bone.keyframe_insert('location', frame=frame)
            return action

        remove, insert = stage('remove_mag', 0, 4), stage('insert_mag', 4, 0)
        state_idle = stage('Idle_EnGL01_01', 2, 2)
        launcher = self.cfg.attachments.add()
        launcher.name, launcher.kind = 'Launcher', 'grenade_launcher'
        donor_action = stage('donor_motion', 0, 0)
        donor_action.use_frame_range = True
        donor_action.frame_start, donor_action.frame_end = 1, 9
        name = 'Reload-MagDefault_Tactical_EnGL01_01'
        self.scene.arsenal_export.actions.clear()
        item = self.scene.arsenal_export.actions.add()
        item.name = name
        with tempfile.TemporaryDirectory() as folder:
            donor, player, weapon = [str(Path(folder) / filename) for filename in
                                     ('donor.fbx', 'player.fbx', 'weapon.fbx')]
            self.scene.frame_start, self.scene.frame_end = 1, 9
            export.export_fbx(bpy.context, self.rig, donor)
            pairs = [('Idle_01', donor, donor), ('Idle_EnGL01_01', donor, donor), (name, donor, donor)]
            families.refresh(self.scene, self.rig, pairs)
            recipe = families.stage_recipes(self.scene, pairs, set())[0][0]
            self.assertEqual(recipe.sources, (remove, insert, self.idle, state_idle))
            snapshots = {action: action_data(action, export.rig_action_slot(action, self.rig))
                         for action in recipe.sources}
            before = set(bpy.data.actions)
            mapping = [(bone.name, bone.name, 'rot_loc')]
            with patch.object(export, 'resolve_animation_mapping', return_value=(mapping, [])):
                written, failures = export.run_exports(bpy.context, self.rig, self.rig, [
                    (recipe, None, [('player', donor, player), ('weapon', donor, weapon)])])
            self.assertEqual(failures, [])
            self.assertEqual(written, [player, weapon], item.status)
            self.assertEqual(set(bpy.data.actions), before)
            self.assertEqual(self.rig.animation_data.action, donor_action)
            for action, snapshot in snapshots.items():
                self.assertEqual(action_data(action, export.rig_action_slot(action, self.rig)), snapshot)
            self.assertAlmostEqual(export.fbx_take_duration(player), export.fbx_take_duration(donor), places=6)
            objects, actions, armature, action = export.importer._import_fbx(player)
            try:
                values = []
                start = int(action.frame_range[0])
                for frame in (start, start + 4, start + 8):
                    self.scene.frame_set(frame)
                    values.append((armature.matrix_world @ armature.pose.bones[bone.name].matrix).translation.copy())
                self.assertAlmostEqual((values[0] - values[2]).length, 0, places=5)
                self.assertGreater(values[0].length, 0)
                self.assertAlmostEqual(values[1].length / values[0].length, 2, places=4)
            finally:
                export.importer._remove_imported(objects, actions)

    def test_scoped_aim_recipe_fbx_round_trip(self):
        bone = self.rig.pose.bones[0]

        def action(name, first, last):
            result = bpy.data.actions.new(name)
            self.rig.animation_data.action = result
            for frame, value in ((1, first), (5, last)):
                bone.location.x = value
                bone.keyframe_insert('location', frame=frame)
            return result

        source, base, aim = action('base_shoot', 0, 4), action('base_idle', 0, 0), action('aim_idle', 2, 2)
        ordinary = action('ordinary_aim', 8, 8)
        scope = self.cfg.attachments.add()
        scope.name, scope.kind = 'holographic', 'scope'
        name = 'shoot_aim_scope_holographic'
        pairs = self.pairs(name)
        families.refresh(self.scene, self.rig, pairs)
        for key, clip in (('core:shoot', source), ('core:idle', base), ('core:idle_aim', ordinary),
                          ('configured:scope:holographic:aim', aim)):
            self.state.slots[key].action = clip
        self.rig.animation_data.action = source
        settings = self.scene.arsenal_export
        settings.actions.clear()
        item = settings.actions.add()
        item.name, item.status = name, 'Warning: generated from family actions'
        with tempfile.TemporaryDirectory() as output:
            donor = str(Path(output) / 'donor.fbx')
            player, weapon = str(Path(output) / 'player.fbx'), str(Path(output) / 'weapon.fbx')
            self.scene.frame_start, self.scene.frame_end = 1, 5
            export.export_fbx(bpy.context, self.rig, donor)
            before = set(bpy.data.actions)
            recipes, _consumed = families.pose_recipes(self.scene, pairs, set())
            recipe = recipes[0]
            self.assertEqual(recipe.sources, (source, base, aim))
            mapping = [(bone.name, bone.name, 'rot_loc')]
            with patch.object(export, 'resolve_animation_mapping', return_value=(mapping, [])):
                written, failures = export.run_exports(bpy.context, self.rig, self.rig, [
                    (recipe, None, [('player', donor, player), ('weapon', donor, weapon)])])
            self.assertEqual(failures, [])
            self.assertEqual(written, [player, weapon])
            self.assertEqual(set(bpy.data.actions), before)
            objects, actions, armature, clip = export.importer._import_fbx(player)
            try:
                self.scene.frame_set(int(clip.frame_range[0]))
                first = (armature.matrix_world @ armature.pose.bones[bone.name].matrix).translation.copy()
                self.scene.frame_set(int(clip.frame_range[1]))
                last = (armature.matrix_world @ armature.pose.bones[bone.name].matrix).translation.copy()
                self.assertAlmostEqual(first.length / (last - first).length, 0.5, places=4)
            finally:
                export.importer._remove_imported(objects, actions)
            self.assertEqual(self.rig.animation_data.action, source)

    def test_recipe_preserves_authored_duration_despite_padded_imported_donor_range(self):
        bone = self.rig.pose.bones[0]
        source = self.action('base_shoot')
        self.rig.animation_data.action = source
        bone.keyframe_insert('location', frame=6)
        aim = self.action('aim_idle')
        self.rig.animation_data.action = source
        settings = self.scene.arsenal_export
        settings.actions.clear()
        item = settings.actions.add()
        item.name, item.status = 'shoot_aim', 'Warning: generated from family actions'
        with tempfile.TemporaryDirectory() as output:
            donor = str(Path(output) / 'donor.fbx')
            player, weapon = str(Path(output) / 'player.fbx'), str(Path(output) / 'weapon.fbx')
            self.scene.frame_start, self.scene.frame_end = 1, 5
            export.export_fbx(bpy.context, self.rig, donor)
            actual_import = export.importer._import_fbx

            def padded_import(path):
                objects, actions, armature, clip = actual_import(path)
                clip.use_frame_range = True
                clip.frame_start, clip.frame_end = 1, 6
                return objects, actions, armature, clip

            recipe = families.PlannedPose('shoot_aim', (source, self.idle, aim))
            mapping = [(bone.name, bone.name, 'rot_loc')]
            with patch.object(export, 'resolve_animation_mapping', return_value=(mapping, [])), patch.object(
                    export.importer, '_import_fbx', side_effect=padded_import):
                written, failures = export.run_exports(bpy.context, self.rig, self.rig, [
                    (recipe, None, [('player', donor, player), ('weapon', donor, weapon)])])
            self.assertEqual(written, [player, weapon])
            self.assertEqual(failures, [])
            self.assertAlmostEqual(export.fbx_take_duration(player) / export.fbx_take_duration(donor),
                                   5 / 4, places=6)

    def test_recipe_keeps_quarter_frame_motion_with_whole_frame_export_bounds(self):
        bone = self.rig.pose.bones[0]
        source = self.action('base_shoot')
        source.use_frame_range = True
        source.frame_start, source.frame_end = 1.25, 5.25
        aim = self.action('aim_idle')
        self.rig.animation_data.action = source
        item = self.scene.arsenal_export.actions.add()
        item.name, item.status = 'shoot_aim', 'Warning: generated from family actions'
        with tempfile.TemporaryDirectory() as output:
            donor = str(Path(output) / 'donor.fbx')
            player, weapon = str(Path(output) / 'player.fbx'), str(Path(output) / 'weapon.fbx')
            self.scene.frame_start, self.scene.frame_end = 1, 5
            export.export_fbx(bpy.context, self.rig, donor)
            recipe = families.PlannedPose('shoot_aim', (source, self.idle, aim))
            mapping = [(bone.name, bone.name, 'rot_loc')]
            with patch.object(export, 'resolve_animation_mapping', return_value=(mapping, [])):
                written, failures = export.run_exports(bpy.context, self.rig, self.rig, [
                    (recipe, None, [('player', donor, player), ('weapon', donor, weapon)])])
            self.assertEqual(written, [player, weapon])
            self.assertEqual(failures, [])
            self.assertAlmostEqual(export.fbx_take_duration(player) / export.fbx_take_duration(donor),
                                   5 / 4, places=6)

    def test_fbx_take_timing_rejects_missing_ambiguous_and_invalid_metadata(self):
        from io_scene_fbx import parse_fbx

        def elem(name, *children, props=()):
            return SimpleNamespace(id=name, elems=children, props=props)

        missing = elem(b'')
        ambiguous = elem(b'', elem(b'Takes', elem(b'Take'), elem(b'Take')))
        no_time = elem(b'', elem(b'Takes', elem(b'Take')))
        bad_time = elem(b'', elem(b'Takes', elem(b'Take', elem(b'LocalTime', props=(0, 'bad')))))
        reversed_time = elem(b'', elem(b'Takes', elem(b'Take', elem(b'LocalTime', props=(1, 0)))))
        for root in (missing, ambiguous, no_time, bad_time, reversed_time):
            with self.subTest(root=root), patch.object(parse_fbx, 'parse', return_value=(root, 7400)):
                with self.assertRaises(export.RecipeSkipped):
                    export.fbx_take_duration('donor.fbx')
        with patch.object(parse_fbx, 'parse', side_effect=OSError('invalid file')):
            with self.assertRaisesRegex(export.RecipeSkipped, 'invalid file'):
                export.fbx_take_duration('donor.fbx')

    def test_recipe_preflight_blocks_before_any_export_and_uses_donor_frame_rate(self):
        source = self.action('remove_mag')
        self.rig.animation_data.action = source
        bone = self.rig.pose.bones[0]
        bone.keyframe_insert('location', frame=5)
        settings = self.scene.arsenal_export
        recipe = families.PlannedStages('reload', (source,))
        with tempfile.TemporaryDirectory() as output:
            donor = str(Path(output) / 'donor.fbx')
            self.scene.render.fps, self.scene.render.fps_base = 30, 1
            self.scene.frame_start, self.scene.frame_end = 1, 5
            export.export_fbx(bpy.context, self.rig, donor)
            outputs = [('player', donor, str(Path(output) / 'player.fbx')),
                       ('weapon', donor, str(Path(output) / 'weapon.fbx'))]
            plans = [(recipe, None, outputs)]
            self.scene.render.fps = 25
            self.scene.frame_set(9, subframe=0.25)
            before = set(bpy.data.actions)
            export.preflight_recipes(bpy.context, self.rig, plans)
            self.assertEqual(self.scene.render.fps, 25)
            bad = self.action('bad_mode')
            bone['IK_FK'] = 0.0
            bone.keyframe_insert('["IK_FK"]', frame=1)
            bone.keyframe_insert('["IK_FK"]', frame=5)
            self.rig.animation_data.action = source
            before = set(bpy.data.actions)
            plans.append((families.PlannedStages('reload_bad', (source, bad)), None, outputs))
            with patch.object(export, '_build_plans', return_value=(self.rig, self.rig, plans, 0)), \
                    patch.object(export, 'run_exports') as write:
                with self.assertRaisesRegex(RuntimeError, 'preflight blocked.*no animation files'):
                    export._run_animation_export(bpy.context)
            write.assert_not_called()
            self.assertEqual(set(bpy.data.actions), before)
            self.assertEqual(self.rig.animation_data.action, source)
            self.assertEqual(self.scene.render.fps, 25)
            self.assertEqual(self.scene.frame_current, 9)
            self.assertEqual(self.scene.frame_subframe, 0.25)
            self.assertFalse(Path(outputs[0][2]).exists())

    def test_mixed_rate_donors_export_in_sync_and_restore_scene_rate(self):
        bone = self.rig.pose.bones[0]
        original_rate = self.scene.render.fps, self.scene.render.fps_base
        try:
            with tempfile.TemporaryDirectory() as output:
                paths = [str(Path(output) / name) for name in ('player_donor.fbx', 'weapon_donor.fbx',
                                                                'player.fbx', 'weapon.fbx')]
                for rate, end, path in ((30, 5, paths[0]), (60, 9, paths[1])):
                    action = bpy.data.actions.new('donor_' + str(rate))
                    self.rig.animation_data.action = action
                    for frame, value in ((1, 0), (end, 4)):
                        bone.location.x = value
                        bone.keyframe_insert('location', frame=frame)
                    for curve in variants.curves_for(action, self.rig).values():
                        for key in curve.keyframe_points:
                            key.interpolation = 'LINEAR'
                    self.scene.render.fps, self.scene.render.fps_base = rate, 1
                    self.scene.frame_start, self.scene.frame_end = 1, end
                    export.export_fbx(bpy.context, self.rig, path)
                action = self.action('shoot_end')
                self.rig.animation_data.action = action
                bone.keyframe_insert('location', frame=9)
                slot = self.rig.animation_data.action_slot
                self.scene.render.fps = 25
                samples = []
                original_sample = export.sample_template

                def capture(*args, **kwargs):
                    result = original_sample(*args, **kwargs)
                    samples.append(result)
                    return result

                mapping = [(bone.name, bone.name, 'rot_loc')]
                outputs = [('player', paths[0], paths[2]), ('weapon', paths[1], paths[3])]
                with patch.object(export, 'resolve_animation_mapping', return_value=(mapping, [])), \
                        patch.object(export, 'sample_template', side_effect=capture):
                    written, failures = export.run_exports(bpy.context, self.rig, self.rig,
                                                           [(action, slot, outputs)])
                self.assertEqual(failures, [])
                self.assertEqual(written, paths[2:])
                self.assertEqual(self.scene.render.fps, 25)
                for path in paths[2:]:
                    self.assertEqual(export.fbx_frame_rate(path), 60)
                    self.assertAlmostEqual(export.fbx_take_duration(path), 8 / 60, places=6)
                start = min(samples[0])
                player_start = samples[0][start][0][bone.name].translation.x
                weapon_start = samples[1][start][0][bone.name].translation.x
                for frame in sorted(samples[0]):
                    player_motion = samples[0][frame][0][bone.name].translation.x - player_start
                    weapon_motion = samples[1][frame][0][bone.name].translation.x - weapon_start
                    self.assertAlmostEqual(player_motion, weapon_motion, places=4, msg=f'frame {frame}')
                self.assertGreater(abs(player_motion), 0.1)
        finally:
            self.scene.render.fps, self.scene.render.fps_base = original_rate

    def test_authored_animation_with_unreadable_donor_blocks_before_export(self):
        action = self.action('shoot_end')
        slot = self.rig.animation_data.action_slot
        with tempfile.TemporaryDirectory() as output:
            missing = str(Path(output) / 'missing.fbx')
            plans = [(action, slot, [('player', missing, str(Path(output) / 'player.fbx'))])]
            with patch.object(export, '_build_plans', return_value=(self.rig, self.rig, plans, 0)), \
                    patch.object(export, 'run_exports') as write:
                with self.assertRaisesRegex(RuntimeError, 'preflight blocked.*no animation files'):
                    export._run_animation_export(bpy.context)
            write.assert_not_called()

    def test_stand_in_donor_is_checked_but_does_not_choose_export_rate(self):
        outputs = [('player', 'player.fbx', 'output.fbx'), ('weapon', 'idle.fbx', None)]
        original_rate = self.scene.render.fps, self.scene.render.fps_base
        try:
            with patch.object(export, 'fbx_frame_rate', side_effect=(30, 60)) as read:
                export.set_donor_frame_rate(self.scene, outputs)
            self.assertEqual(self.scene.render.fps, 30)
            self.assertEqual([call.args[0] for call in read.call_args_list], ['player.fbx', 'idle.fbx'])
            with patch.object(export, 'fbx_frame_rate', side_effect=(30, export.RecipeSkipped('bad idle'))):
                with self.assertRaisesRegex(export.RecipeSkipped, 'bad idle'):
                    export.set_donor_frame_rate(self.scene, outputs)
        finally:
            self.scene.render.fps, self.scene.render.fps_base = original_rate

    def test_recipe_warnings_and_runtime_failures_are_reported_accurately(self):
        settings = self.scene.arsenal_export
        settings.actions.clear()
        item = settings.actions.add()
        item.name, item.status = 'reload_increased', 'Warning: reused a standard reload as a fallback'
        item = settings.actions.add()
        item.name, item.status = 'reload', 'Export failed: incompatible mode'
        with patch.object(export, 'report') as report:
            summary, failed = export._report_animation(
                None, bpy.context, (['player.fbx'], [('reload', 'incompatible mode')], 2, 0))
        self.assertTrue(failed)
        self.assertIn('1 freshly exported', summary)
        self.assertIn('1 failed', summary)
        self.assertEqual(report.call_count, 2)


if __name__ == '__main__':
    unittest.main(argv=[__file__])
