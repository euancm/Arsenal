"""Sample native grip state during ZoneKit Play in Editor; does not modify assets.

Start PIE, release the mouse with Shift+F1, and run in the Output Log's Cmd input:
    py "<absolute path to this file>"

Return to PIE and exercise idle, reload and grip removal. The next 30 seconds of
ARSENAL_GRIP_TRACE lines appear in the Output Log and the ZoneKit log. The active
montage is only the first active montage on the sampled player instance; it does
not include every montage or linked animation instance.
"""
import json
import time
import traceback


def _property(value, name):
    return value.get_editor_property(name)


def _path(value):
    return value.get_path_name() if value is not None else None


def capture(character, instance, elapsed):
    weapon = _property(instance, 'weapon_data')
    firearm = _property(weapon, 'firearm_data')
    state = _property(instance, 'state_data')
    collections = _property(instance, 'collection_data')
    collection = _property(collections, 'firearm_anim_collection')
    poses = None
    if collection is not None:
        animations = _property(collection, 'weapon_animations')
        poses = _property(animations, 'player_weapon_base_poses')
    montage = instance.get_current_active_montage()
    return {
        'seconds': round(elapsed, 2),
        'character': _path(character),
        'anim_instance': _path(instance),
        'has_weapon': _property(weapon, 'has_weapon_in_hands'),
        'idle_type': str(_property(firearm, 'idle_type')),
        'left_hand_curve_inverse': _property(firearm, 'left_hand_curve_value_inverse'),
        'left_hand_idle_unlocked': _property(firearm, 'is_left_hand_idle_unlocked'),
        'left_hand_busy': _property(state, 'is_left_hand_busy'),
        'collection': _path(collection),
        'grip_idle': _path(_property(poses, 'grip_idle')) if poses is not None else None,
        'grip_aim_idle': _path(_property(poses, 'grip_aim_idle')) if poses is not None else None,
        'active_montage': _path(montage),
        'montage_position': instance.montage_get_position(montage) if montage is not None else None,
    }


def player_instance(unreal, world):
    character = unreal.GameplayStatics.get_player_character(world, 0)
    if character is None:
        raise RuntimeError('No local player character found in the PIE world.')
    instances = []
    for component in character.get_components_by_class(unreal.SkeletalMeshComponent):
        instance = component.get_anim_instance()
        if isinstance(instance, unreal.AnimInstancePlayer):
            instances.append(instance)
    if len(instances) != 1:
        raise RuntimeError(f'Expected one player animation instance, found {len(instances)}.')
    return character, instances[0]


def start():
    import unreal

    editor = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
    world = editor.get_game_world()
    if world is None:
        raise RuntimeError('Start Play in Editor before running the grip probe.')
    character, instance = player_instance(unreal, world)
    started = time.monotonic()
    unreal.log('ARSENAL_GRIP_TRACE ' + json.dumps(capture(character, instance, 0)))
    unreal.log('ARSENAL_GRIP_TRACE: sampling for 30 seconds; return to PIE.')
    last_sample = started
    handle = None

    def tick(_delta):
        nonlocal last_sample
        now = time.monotonic()
        if now - last_sample < 0.1:
            return
        last_sample = now
        try:
            current_world = editor.get_game_world()
            if current_world is None:
                raise RuntimeError('PIE ended before grip sampling finished.')
            current_character, current_instance = player_instance(unreal, current_world)
            unreal.log('ARSENAL_GRIP_TRACE ' + json.dumps(
                capture(current_character, current_instance, now - started)))
            if now - started >= 30:
                unreal.unregister_slate_post_tick_callback(handle)
                unreal.log('ARSENAL_GRIP_TRACE: sampling complete.')
        except Exception:
            unreal.unregister_slate_post_tick_callback(handle)
            unreal.log_error('ARSENAL_GRIP_TRACE failed:\n' + traceback.format_exc())

    handle = unreal.register_slate_post_tick_callback(tick)


if __name__ == '__main__':
    start()
