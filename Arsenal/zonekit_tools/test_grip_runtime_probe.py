"""Run with Python: python -m unittest Arsenal.zonekit_tools.test_grip_runtime_probe."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from . import probe_grip_runtime as probe


class Properties:
    def __init__(self, path=None, **values):
        self.path = path
        self.values = values

    def get_path_name(self):
        return self.path

    def get_editor_property(self, name):
        return self.values[name]

    def get_current_active_montage(self):
        return self.values.get('active_montage')

    def montage_get_position(self, montage):
        return self.values['montage_position']


class GripRuntimeProbeTests(unittest.TestCase):
    def test_capture_reports_live_selection_and_collection(self):
        grip = Properties('/Mod/grip')
        poses = Properties(grip_idle=grip, grip_aim_idle=grip)
        animations = Properties(player_weapon_base_poses=poses)
        collection = Properties('/Mod/collection', weapon_animations=animations)
        firearm = Properties(idle_type='Grip', left_hand_curve_value_inverse=0.25,
                             is_left_hand_idle_unlocked=True)
        weapon = Properties(firearm_data=firearm, has_weapon_in_hands=True)
        instance = Properties(
            '/Player/Anim', weapon_data=weapon,
            state_data=Properties(is_left_hand_busy=False),
            collection_data=Properties(firearm_anim_collection=collection))

        result = probe.capture(Properties('/Player'), instance, 1.234)

        self.assertEqual(result['idle_type'], 'Grip')
        self.assertEqual(result['left_hand_curve_inverse'], 0.25)
        self.assertTrue(result['left_hand_idle_unlocked'])
        self.assertFalse(result['left_hand_busy'])
        self.assertEqual(result['collection'], '/Mod/collection')
        self.assertEqual(result['grip_idle'], '/Mod/grip')
        self.assertEqual(result['grip_aim_idle'], '/Mod/grip')

    def test_capture_handles_absent_firearm_collection(self):
        instance = Properties(
            '/Player/Anim',
            weapon_data=Properties(
                has_weapon_in_hands=False,
                firearm_data=Properties(idle_type='Default', left_hand_curve_value_inverse=0.0,
                                        is_left_hand_idle_unlocked=False)),
            state_data=Properties(is_left_hand_busy=False),
            collection_data=Properties(firearm_anim_collection=None))
        result = probe.capture(Properties('/Player'), instance, 0)
        self.assertIsNone(result['collection'])
        self.assertIsNone(result['grip_idle'])
        self.assertIsNone(result['grip_aim_idle'])
        self.assertIsNone(result['active_montage'])
        self.assertIsNone(result['montage_position'])

    def test_capture_reports_player_montage_and_position(self):
        montage = Properties('/Mod/player_equip')
        instance = Properties(
            '/Player/Anim', active_montage=montage, montage_position=0.25,
            weapon_data=Properties(
                has_weapon_in_hands=True,
                firearm_data=Properties(idle_type='Grip', left_hand_curve_value_inverse=1.0,
                                        is_left_hand_idle_unlocked=False)),
            state_data=Properties(is_left_hand_busy=False),
            collection_data=Properties(firearm_anim_collection=None))
        result = probe.capture(Properties('/Player'), instance, 1)
        self.assertEqual(result['active_montage'], '/Mod/player_equip')
        self.assertEqual(result['montage_position'], 0.25)

    def test_missing_or_ambiguous_player_instances_are_explicit(self):
        class PlayerInstance:
            pass

        class Component:
            def __init__(self, instance):
                self.instance = instance

            def get_anim_instance(self):
                return self.instance

        character = SimpleNamespace(get_components_by_class=lambda _cls: [])
        unreal = SimpleNamespace(
            GameplayStatics=SimpleNamespace(get_player_character=lambda _world, _index: character),
            SkeletalMeshComponent=Component, AnimInstancePlayer=PlayerInstance)
        with self.assertRaisesRegex(RuntimeError, 'found 0'):
            probe.player_instance(unreal, object())
        character.get_components_by_class = lambda _cls: [Component(PlayerInstance()), Component(PlayerInstance())]
        with self.assertRaisesRegex(RuntimeError, 'found 2'):
            probe.player_instance(unreal, object())

    def test_sampling_stops_after_thirty_seconds(self):
        editor = SimpleNamespace(get_game_world=lambda: object())
        callbacks = []
        unreal = SimpleNamespace(
            UnrealEditorSubsystem=object,
            get_editor_subsystem=lambda _cls: editor,
            log=Mock(), log_error=Mock(),
            register_slate_post_tick_callback=lambda callback: callbacks.append(callback) or 42,
            unregister_slate_post_tick_callback=Mock())
        with patch.dict('sys.modules', unreal=unreal), \
                patch.object(probe, 'player_instance', return_value=('character', 'instance')), \
                patch.object(probe, 'capture', side_effect=lambda _c, _i, elapsed: {'seconds': elapsed}), \
                patch.object(probe.time, 'monotonic', side_effect=(100, 100.25, 130)):
            probe.start()
            callbacks[0](0.1)
            callbacks[0](0.1)
        unreal.unregister_slate_post_tick_callback.assert_called_once_with(42)
        unreal.log_error.assert_not_called()
        self.assertIn('"seconds": 30', unreal.log.call_args_list[-2].args[0])


if __name__ == '__main__':
    unittest.main()
