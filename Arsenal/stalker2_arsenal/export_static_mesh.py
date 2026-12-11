import json
import math
import os
import re

import bmesh
import bpy
from mathutils import Matrix

WEAPON_COLLECTION = 'Weapon'
WORLD_PREFIX = 'world:'
UNSAFE_NAME = re.compile(r'[<>:"/\\|?*\s]')


def weapon_bone_joints(rig, mapping):
    """Return {rig weapon bone: game joint name} for every mapped weapon bone."""
    collection = rig.data.collections.get(WEAPON_COLLECTION)
    weapon_bones = {bone.name for bone in collection.bones} if collection else set()
    weapon_bones.add('Weapon')
    return {
        target: source
        for target, source, _kind in mapping
        if target in weapon_bones and target in rig.data.bones
    }


def static_mesh_stem(weapon_name, joint_name):
    part = joint_name[4:] if joint_name.startswith('jnt_') else joint_name
    return f'SM_wpn_{weapon_name}_SM_{part}'


BLENDER_SUFFIX = re.compile(r'\.\d{3}$')


def template_token(scene):
    """The template weapon's name ("udp"), as set by the Set Up panel."""
    importer = getattr(scene, 'stalker2_animation_importer', None)
    return importer.weapon_name.strip().lower() if importer else ''


def weapon_mesh_name(main, scene):
    name = main.name
    template = template_token(scene)
    if (getattr(getattr(scene, 'arsenal_cfg', None), 'replace_base_weapon', False)
            or name.casefold() == template.casefold()):
        from .export_animation import weapon_name
        name = weapon_name(scene)
        if not name:
            raise ValueError('Enter the custom or existing template weapon name.')
    return name


def attachment_part(obj_name, weapon_name, template=''):
    """Name an attachment object's mesh after the new weapon: SM_pt_udp_mag_full -> pt_<weapon>_mag_full.

    Drops the object's own SM_ prefix (the stem adds one) and Blender's .001 suffix, and swaps the
    template weapon's name for the new one. Shared attachments (SM_sc01_en_silen_1) keep their name."""
    name = BLENDER_SUFFIX.sub('', obj_name)
    if name[:3].upper() == 'SM_':
        name = name[3:]
    if template and template != weapon_name.lower():
        name = re.sub(rf'(?i)(?<![a-z0-9]){re.escape(template)}(?![a-z0-9])', weapon_name, name)
    return name


def attachment_stem(weapon_name, obj_name, template=''):
    return f'SM_wpn_{weapon_name}_SM_{attachment_part(obj_name, weapon_name, template)}'


def world_attachment_stem(weapon_name, obj_name, template=''):
    return f'SM_{weapon_name}_{attachment_part(obj_name, weapon_name, template)}'


def static_mesh_folder(output_root, category, weapon_name):
    return os.path.join(output_root, '_Stalker_2', 'weapons', category, f'p_{weapon_name}', 'AnimMesh')


def validate_names(weapon_name, category):
    if not weapon_name or UNSAFE_NAME.search(weapon_name):
        raise ValueError(
            f'"{weapon_name}" is not a usable weapon name; rename the main weapon mesh object '
            '(it supplies the weapon name in the static mesh file names).')
    parts = [part for part in re.split(r'[\\/]+', category) if part]
    if not parts or any(UNSAFE_NAME.search(part) for part in parts):
        raise ValueError('Enter a valid weapon category folder, for example "pistol".')
    return os.path.join(*parts)


def weapon_meshes(rig, scene):
    result = []
    cfg = getattr(scene, 'arsenal_cfg', None)
    references = {obj for item in (cfg.attachments if cfg else ())
                  if item.use_existing and not item.override_mesh
                  for obj in (item.mesh_object, item.front_object) if obj}
    for obj in scene.objects:
        if obj.type != 'MESH' or not obj.vertex_groups or obj in references:
            continue
        bound = obj.parent == rig or any(
            modifier.type == 'ARMATURE' and modifier.object == rig for modifier in obj.modifiers)
        if bound:
            result.append(obj)
    return result


def face_bones(mesh, obj, bone_joints):
    """Assign faces to the mapped bone with the greatest summed vertex weight."""
    names = {group.index: group.name for group in obj.vertex_groups if group.name in bone_joints}
    deform = mesh.verts.layers.deform.active
    if deform is None:
        return {}
    owners = {}
    for face in mesh.faces:
        totals = {}
        for vert in face.verts:
            for index, weight in vert[deform].items():
                name = names.get(index)
                if name and weight > 0:
                    totals[name] = totals.get(name, 0.0) + weight
        if totals:
            owners[face.index] = max(totals, key=totals.get)
    return owners


def world_meshes(main, main_bones, others, bone_joints):
    """Keep weapon/attachment objects, not objects weighted only to ammunition joints."""
    return [obj for obj, bones in [(main, main_bones)] + others
            if any(not ammunition_joint(bone_joints[bone]) for bone in bones)]


def ammunition_joint(joint):
    return bool(re.search(r'(?i)(?:^|_)(?:bullet|shell)\d*(?:_|$)', joint))


def split_by_bone(rig, backup, obj, bone_joints):
    """Split obj into one rest-pose mesh per weapon bone, positioned relative to the
    bone head in the game skeleton's units. Returns {bone name: (bmesh, materials)}."""
    source = bmesh.new()
    source.from_mesh(obj.data)
    owner = face_bones(source, obj, bone_joints)
    if not owner:
        source.free()
        return {}

    to_source_units = backup.matrix_world.to_3x3().inverted_safe()
    object_matrix = obj.matrix_world
    parts = {}
    for bone_name in sorted(set(owner.values())):
        part = source.copy()
        part.faces.ensure_lookup_table()
        unwanted = [face for face in part.faces if owner.get(face.index) != bone_name]
        bmesh.ops.delete(part, geom=unwanted, context='FACES')

        head_world = rig.matrix_world @ rig.data.bones[bone_name].head_local
        for vert in part.verts:
            vert.co = to_source_units @ (object_matrix @ vert.co - head_world)

        deform_layer = part.verts.layers.deform.active
        if deform_layer is not None:
            part.verts.layers.deform.remove(deform_layer)

        used = sorted({face.material_index for face in part.faces})
        remap = {index: new for new, index in enumerate(used)}
        for face in part.faces:
            face.material_index = remap[face.material_index]
        materials = [
            obj.material_slots[index].material if index < len(obj.material_slots) else None
            for index in used
        ]
        parts[bone_name] = (part, materials)
    source.free()
    return parts


def weighted_bones(obj, bone_joints):
    """Return {mapped weapon bone: summed vertex weight} for a mesh object."""
    names = {group.index: group.name for group in obj.vertex_groups if group.name in bone_joints}
    totals = {}
    for vert in obj.data.vertices:
        for assignment in vert.groups:
            name = names.get(assignment.group)
            if name and assignment.weight > 0:
                totals[name] = totals.get(name, 0.0) + assignment.weight
    return totals


def classify_meshes(rig, scene, bone_joints):
    """Return (main object, {bone: weight} of main, [(other object, {bone: weight})]).

    The main weapon mesh is the one weighted to the most weapon bones (ties: most faces);
    it is split per bone. Every other bound mesh is exported whole."""
    weighted = [(obj, weighted_bones(obj, bone_joints)) for obj in weapon_meshes(rig, scene)]
    weighted = [item for item in weighted if item[1]]
    weighted.sort(key=lambda item: (len(item[1]), len(item[0].data.polygons)), reverse=True)
    cfg = getattr(scene, 'arsenal_cfg', None)
    overrides = {item.mesh_object for item in (cfg.attachments if cfg else ())
                 if item.use_existing and item.override_mesh and item.mesh_object}
    candidates = [item for item in weighted if item[0] not in overrides]
    if not candidates:
        return None, {}, []
    main, main_bones = candidates[0]
    return main, main_bones, [item for item in weighted if item[0] != main]


def attachment_socket_markers(scene, rig):
    """Resolve custom mounts independently of attachment-preview parenting."""
    cfg = getattr(scene, 'arsenal_cfg', None)
    state = getattr(scene, 'arsenal_sockets', None)
    entries = {entry.socket_name: entry.marker for entry in state.entries} if state else {}
    result = {}
    for item in cfg.attachments if cfg else ():
        if item.use_existing and not item.override_mesh:
            continue
        mounts = [(item.mesh_object, item.socket)]
        if item.kind == 'iron_sight' and item.front_object != item.mesh_object:
            mounts.append((item.front_object, item.front_socket))
        for obj, name in mounts:
            marker = entries.get(name)
            if marker is None or marker.parent != rig:
                from .weapon_sockets import missing_mount_message
                raise RuntimeError(
                    f'Attachment "{item.name}": {missing_mount_message(name, entries)}')
            if obj in result and result[obj] != marker:
                raise RuntimeError(f'Attachment mesh "{obj.name}" is assigned to different sockets.')
            result[obj] = marker
    return result


def idle_actions(rig):
    """Find authored idle candidates, preferring actions owned by this rig."""
    from . import export_animation
    from .stalker2_animation_importer import _pair_key
    actions = export_animation.exportable_actions(rig)
    def idle_name(name):
        name = BLENDER_SUFFIX.sub('', name).removeprefix('rig_')
        return _pair_key(name) == 'idle'

    idle = [action for action in actions if idle_name(action.name)
            or idle_name(action.get('arsenal_source_action', ''))]
    owned = [action for action in idle if
             export_animation.rig_action_slot(action, rig).name_display == rig.name
             or rig in export_animation.rig_action_slot(action, rig).users()]
    if owned:
        idle = owned
    canonical = [action for action in idle if action.name.casefold() == 'idle']
    if len(canonical) == 1:
        idle = canonical
    return idle


def world_reference(scene, rig, backup, root_bone='Weapon'):
    """Snapshot idle skin transforms in weapon-root space without leaving a posed production rig."""
    from . import bone_functions, export_animation
    idle = idle_actions(rig)
    if len(idle) != 1:
        raise RuntimeError('World model export needs exactly one retargeted idle action. '
                           'Import/retarget idle, or rename spare idle variants before exporting.')
    action = idle[0]
    slot = export_animation.rig_action_slot(action, rig)
    animation = rig.animation_data_create()
    old_action, old_slot, old_nla = animation.action, animation.action_slot, animation.use_nla
    frame, subframe = scene.frame_current, scene.frame_subframe
    world = rig.matrix_world.copy()
    pose = export_animation.snapshot_pose(rig)
    custom = [(bone, key, bone[key]) for bone in rig.pose.bones for key in bone.keys()
              if isinstance(bone[key], (int, float, str, bool))]
    try:
        animation.use_nla = False
        animation.action, animation.action_slot = action, slot
        bone_functions.rest_pose_channels(rig)
        with bone_functions.forced_pose_position(rig):
            scene.frame_set(math.floor(action.frame_range[0]), subframe=action.frame_range[0] % 1)
            rig.matrix_world = world
            scene.view_layers[0].update()
            rest_root = world @ rig.data.bones[root_bone].matrix_local
            idle_root = world @ rig.pose.bones[root_bone].matrix
            root_head = world @ rig.data.bones[root_bone].head_local
            root = (backup.matrix_world.to_3x3().inverted().to_4x4()
                    @ Matrix.Translation(-root_head) @ rest_root @ idle_root.inverted())
            bones = {bone.name: world @ rig.pose.bones[bone.name].matrix
                     @ (world @ bone.matrix_local).inverted() for bone in rig.data.bones}
            return {'root': root, 'bones': bones, 'inventory_root': rest_root @ idle_root.inverted()}
    finally:
        animation.action = old_action
        if old_action is not None:
            animation.action_slot = old_slot
        animation.use_nla = old_nla
        scene.frame_set(frame, subframe=subframe)
        rig.matrix_world = world
        export_animation.restore_pose(pose)
        for bone, key, value in custom:
            bone[key] = value
        scene.view_layers[0].update()


def posed_vertex(reference, obj, co, weights, world, *, socket=None):
    marker = socket or obj.parent
    if marker and (socket is not None or getattr(marker, 'arsenal_socket_id', '')):
        delta = reference['bones'][marker.parent_bone]
        return reference['root'] @ delta @ world @ co
    total = sum(weight for name, weight in weights if name in reference['bones'])
    if total:
        position = co * 0.0
        for name, weight in weights:
            if name in reference['bones']:
                position += (reference['bones'][name] @ world @ co) * (weight / total)
    else:
        position = world @ co
    return reference['root'] @ position


def extract_whole(rig, backup, obj, bone_name, world_joints=None, socket=None, *, reference=None):
    """Return the whole mesh in socket-local space, or relative to the bone head for bone mounts."""
    part = bmesh.new()
    part.from_mesh(obj.data)
    if world_joints is not None:
        owners = face_bones(part, obj, world_joints)
        unwanted = [face for face in part.faces if face.index in owners
                    and ammunition_joint(world_joints[owners[face.index]])]
        bmesh.ops.delete(part, geom=unwanted, context='FACES')
    head_world = rig.matrix_world @ rig.data.bones[bone_name].head_local
    to_source_units = backup.matrix_world.to_3x3().inverted_safe()
    if socket is None and obj.parent and getattr(obj.parent, 'arsenal_socket_id', ''):
        socket = obj.parent
    socket_local = None
    if socket and world_joints is None:
        from .weapon_sockets import marker_rest_matrix, preview_rest_matrix
        socket_local = marker_rest_matrix(socket).inverted() @ preview_rest_matrix(obj)
    world = obj.matrix_world
    if socket and world_joints is not None:
        from .weapon_sockets import preview_rest_matrix
        world = preview_rest_matrix(obj)
    deform_layer = part.verts.layers.deform.active
    if reference is not None:
        from .weapon_sockets import preview_rest_matrix
        world = preview_rest_matrix(obj)
        names = {group.index: group.name for group in obj.vertex_groups}
        for vert in part.verts:
            weights = [(names[index], weight) for index, weight in vert[deform_layer].items()
                       if index in names] if deform_layer else []
            vert.co = posed_vertex(reference, obj, vert.co, weights, world, socket=socket)
    else:
        for vert in part.verts:
            vert.co = (socket_local @ vert.co if socket_local is not None
                       else to_source_units @ (world @ vert.co - head_world))
    if deform_layer is not None:
        part.verts.layers.deform.remove(deform_layer)
    return part, [slot.material for slot in obj.material_slots]


def world_magazine_sockets(rig, backup, bone_joints, magazines, mesh_path, root_bone='Weapon', *, reference=None):
    """Mount bone-local magazine meshes on the root-relative static world model."""
    entries = []
    names = {magazine['socket'] for magazine in magazines}
    if not names:
        return None
    by_joint = {joint: bone for bone, joint in bone_joints.items()}
    for name in sorted(names):
        if name not in by_joint:
            raise RuntimeError(f'World magazine socket {name} has no mapped weapon bone.')
    root = rig.matrix_world @ rig.data.bones[root_bone].head_local
    to_source_units = backup.matrix_world.to_3x3().inverted_safe()
    for name in sorted(names):
        head = rig.matrix_world @ rig.data.bones[by_joint[name]].head_local
        if reference is not None:
            from .weapon_sockets import matrix_socket
            matrix = (reference['root'] @ reference['bones'][by_joint[name]]
                      @ Matrix.Translation(head) @ backup.matrix_world.to_3x3().to_4x4())
            entries.append({'name': name, **matrix_socket(matrix)})
            continue
        location = to_source_units @ (head - root)
        entries.append({'name': name, 'location': [location.x, -location.y, location.z],
                        'rotation': [0.0, 0.0, 0.0], 'scale': [1.0, 1.0, 1.0]})
    return {'version': 1, 'units': 'cm', 'mesh': mesh_path, 'entries': entries}


def world_mesh_sockets(scene, rig, backup, bone_joints, magazines, mesh_path):
    """Mount the same attachment meshes on skeletal and root-relative world carriers."""
    from . import weapon_sockets
    root_bone = 'Weapon'
    if root_bone not in rig.data.bones:
        _main, main_bones, _others = classify_meshes(rig, scene, bone_joints)
        root_bone = max(main_bones, key=main_bones.get)
    reference = world_reference(scene, rig, backup, root_bone)
    payload = world_magazine_sockets(
        rig, backup, bone_joints, magazines, mesh_path, root_bone, reference=reference)
    entries = payload['entries'] if payload else []
    cfg = getattr(scene, 'arsenal_cfg', None)
    names = set()
    for item in cfg.attachments if cfg else ():
        names.add(item.socket)
        if item.kind == 'iron_sight' and (item.use_existing or item.front_object != item.mesh_object):
            names.add(item.front_socket)
    if cfg and cfg.allow_silencer and not any(item.kind == 'silencer' for item in cfg.attachments):
        names.add('SilencerMuzzleSocket')
    if cfg and cfg.allow_laser and not any(item.kind == 'laser' for item in cfg.attachments):
        names.add('LaserSocket')
    state = weapon_sockets.check_markers(scene)
    markers = {entry.socket_name: entry for entry in state.entries} if state else {}
    if names and (state is None or state.rig != rig):
        raise RuntimeError('Refresh weapon sockets on the export rig before exporting world attachment mounts.')
    if not names:
        return payload
    for name in sorted(names):
        entry = markers.get(name)
        if entry is None:
            raise RuntimeError(weapon_sockets.missing_mount_message(name, markers))
        marker = entry.marker
        rest = weapon_sockets.marker_rest_matrix(marker)
        if not entry.enabled:
            rest = (rest @ marker.matrix_basis.inverted() @ weapon_sockets.frame_matrix(entry)
                    @ weapon_sockets.socket_matrix(json.loads(entry.baseline)))
        transform = weapon_sockets.matrix_socket(
            reference['root'] @ reference['bones'][marker.parent_bone] @ rest)
        entries.append({'name': name, **transform})
    return {'version': 1, 'units': 'cm', 'mesh': mesh_path, 'entries': entries}


def plan_static_meshes(rig, bone_joints, category, output_root, scene):
    """Return (weapon name, [(label, stem, path)]) for the meshes that would be written."""
    main, main_bones, others = classify_meshes(rig, scene, bone_joints)
    if main is None:
        raise ValueError('No weapon mesh is weighted to the mapped weapon bones.')
    weapon_name = weapon_mesh_name(main, scene)
    folder = static_mesh_folder(output_root, validate_names(weapon_name, category), weapon_name)
    template = template_token(scene)
    source = bmesh.new()
    try:
        source.from_mesh(main.data)
        owned = set(face_bones(source, main, bone_joints).values())
    finally:
        source.free()
    missing = sorted(set(main_bones) - owned)
    if missing:
        details = ', '.join(f'{name} -> {bone_joints[name]}' for name in missing)
        raise ValueError(
            f'Main weapon mesh "{main.name}" has weighted parts with no faces assigned: {details}. '
            'Each face exports under the bone with the greatest summed vertex weight. '
            'Check overlapping vertex-group weights and loose vertices; assign geometry to the intended '
            'parts or remove unused influences before exporting.')
    plan = []
    for bone_name in sorted(main_bones, key=lambda name: bone_joints[name]):
        stem = static_mesh_stem(weapon_name, bone_joints[bone_name])
        plan.append((bone_name, stem, os.path.join(folder, stem + '.FBX')))
    for obj, _bones in sorted(others, key=lambda item: item[0].name):
        if UNSAFE_NAME.search(obj.name):
            raise ValueError(f'Mesh object name "{obj.name}" contains characters that are not allowed in a file name.')
        stem = attachment_stem(weapon_name, obj.name, template)
        plan.append((obj.name, stem, os.path.join(folder, stem + '.FBX')))
    world_folder = os.path.dirname(folder)
    for obj in world_meshes(main, main_bones, sorted(others, key=lambda item: item[0].name), bone_joints):
        stem = f'SM_{weapon_name}' if obj is main else world_attachment_stem(weapon_name, obj.name, template)
        plan.append((WORLD_PREFIX + obj.name, stem, os.path.join(world_folder, stem + '.FBX')))
    stems = [stem for _label, stem, _path in plan]
    duplicates = sorted({stem for stem in stems if stems.count(stem) > 1})
    if duplicates:
        details = [
            f'{stem} <- ' + ', '.join(f'"{label}"' for label, candidate, _path in plan if candidate == stem)
            for stem in duplicates
        ]
        raise ValueError('These static mesh names would collide:\n' + '\n'.join(details)
                         + '\nThe listed source objects/bone parts resolve to the same export names after '
                         'normalizing Blender numeric suffixes and template names. Rename intended meshes '
                         'distinctly; delete or unbind only unwanted copies.')
    return weapon_name, plan


def export_static_meshes(context, rig, backup, bone_joints, category, output_root):
    """Write the weapon static meshes. Returns (written paths, labels skipped for lack of geometry)."""
    scene = context.scene
    from .animation_cache import AssetCache, asset_code_data, mesh_data
    cache = AssetCache(output_root)
    force = getattr(getattr(scene, 'arsenal_export', None), 'reexport_all', False)
    code = asset_code_data('export_static_mesh')
    _name, plan = plan_static_meshes(rig, bone_joints, category, output_root, scene)
    targets = {label: (stem, path) for label, stem, path in plan}
    main, main_bones, others = classify_meshes(rig, scene, bone_joints)
    attachment_markers = attachment_socket_markers(scene, rig)
    root_bone = 'Weapon' if 'Weapon' in rig.data.bones else max(main_bones, key=main_bones.get)
    reference = world_reference(scene, rig, backup, root_bone)

    saved_scale = scene.unit_settings.scale_length
    active = context.view_layer.objects.active
    selected = [obj for obj in scene.objects if obj.select_get()]
    jobs = []
    for bone_name, (part, materials) in split_by_bone(rig, backup, main, bone_joints).items():
        jobs.append((bone_name, [(part, materials, main)]))
    for obj, bones in others:
        dominant = max(bones, key=bones.get)
        marker = attachment_markers.get(obj)
        if marker is None:
            part, materials = extract_whole(rig, backup, obj, dominant)
        else:
            part, materials = extract_whole(rig, backup, obj, dominant, socket=marker)
        jobs.append((obj.name, [(part, materials, obj)]))
    for obj in world_meshes(main, main_bones, others, bone_joints):
        part, materials = extract_whole(
            rig, backup, obj, root_bone, bone_joints,
            socket=attachment_markers.get(obj), reference=reference)
        jobs.append((WORLD_PREFIX + obj.name, [(part, materials, obj)]))

    written = []
    temporaries = []
    try:
        scene.unit_settings.scale_length = 1.0
        for label, pieces in jobs:
            stem, path = targets[label]
            temp = create_part_object(context, stem, pieces)
            temporaries.append(temp)
            key = os.path.normcase(os.path.abspath(path))
            payload = [code, mesh_data(context, temp)]
            if force or not cache.is_current(key, payload=payload):
                write_static_mesh(context, temp, path)
                cache.record(key, payload=payload)
            else:
                print(f'[Arsenal export] {stem}: unchanged, kept the existing FBX')
            written.append(path)
    finally:
        for _label, pieces in jobs:
            for piece, _materials, _obj in pieces:
                piece.free()
        for temp in temporaries:
            mesh = temp.data
            bpy.data.objects.remove(temp)
            bpy.data.meshes.remove(mesh)
        scene.unit_settings.scale_length = saved_scale
        for obj in scene.objects:
            obj.select_set(obj in selected)
        context.view_layer.objects.active = active
        cache.save()
    skipped = sorted(set(targets) - {label for label, _pieces in jobs})
    return written, skipped


def create_part_object(context, stem, pieces):
    """Build a temporary object from the pieces of one bone, linked into the scene."""
    mesh = bpy.data.meshes.new(stem)
    merged = bmesh.new()
    materials = []
    for piece, piece_materials, _obj in pieces:
        offset = len(materials)
        materials.extend(piece_materials)
        piece_mesh = bpy.data.meshes.new(stem + '_piece')
        piece.to_mesh(piece_mesh)
        for face in piece_mesh.polygons:
            face.material_index += offset
        merged.from_mesh(piece_mesh)
        bpy.data.meshes.remove(piece_mesh)
    merged.to_mesh(mesh)
    merged.free()
    for material in materials:
        mesh.materials.append(material)

    obj = bpy.data.objects.new(stem, mesh)
    context.scene.collection.objects.link(obj)
    for modifier in pieces[0][2].modifiers:
        if modifier.type == 'EDGE_SPLIT':
            copy = obj.modifiers.new(modifier.name, 'EDGE_SPLIT')
            copy.use_edge_angle = modifier.use_edge_angle
            copy.split_angle = modifier.split_angle
            copy.use_edge_sharp = modifier.use_edge_sharp
    return obj


def write_static_mesh(context, obj, filepath):
    for other in context.scene.objects:
        other.select_set(other == obj)
    context.view_layer.objects.active = obj
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    partial = os.path.splitext(filepath)[0] + '.partial.fbx'
    try:
        bpy.ops.export_scene.fbx(
            filepath=partial,
            use_selection=True,
            object_types={'MESH'},
            use_mesh_modifiers=True,
            mesh_smooth_type='FACE',
            add_leaf_bones=False,
            bake_anim=False,
            axis_forward='Y',
            axis_up='Z',
            global_scale=0.01,
            apply_unit_scale=True,
            apply_scale_options='FBX_SCALE_NONE',
            path_mode='AUTO',
        )
        os.replace(partial, filepath)
    finally:
        if os.path.exists(partial):
            os.remove(partial)
