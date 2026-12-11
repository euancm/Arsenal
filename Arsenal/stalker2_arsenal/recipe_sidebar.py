"""Two-track recipe canvas in the Blender sidebar; source Actions remain untouched."""

import hashlib
import json
import math
import uuid
from dataclasses import dataclass

import bpy
import gpu

from . import animation_families as families
from . import animation_variants as variants
from . import export_animation as export
from . import recipe_events
from . import recipe_timeline_ui as timeline_ui


CATEGORY = 'Recipes'
_handle = None
_keymaps = []
_drags = {}
_tab_timers = set()
_action_items = {}
_output_items = {}
_draw_error = ''
COLORS = ((0.18, 0.39, 0.65, 1), (0.44, 0.26, 0.62, 1), (0.24, 0.48, 0.25, 1),
          (0.65, 0.32, 0.12, 1), (0.57, 0.22, 0.26, 1), (0.17, 0.47, 0.49, 1))


@dataclass(frozen=True)
class Item:
    kind: str
    rect: tuple
    recipe: str = ''
    index: int = -1
    montage: str = ''
    track: int = 0
    text: str = ''

    def contains(self, x, y):
        left, bottom, width, height = self.rect
        return left <= x <= left + width and bottom <= y <= bottom + height


def active_preview(scene):
    from . import variant_editor
    session = variant_editor._recipe_previews.get(scene.as_pointer())
    return session.name if session else ''


@bpy.app.handlers.persistent
def _cancel_drags(_unused):
    for drag in list(_drags.values()):
        drag.close(cancel=True)


@bpy.app.handlers.persistent
def _before_load(_unused):
    _cancel_drags(None)
    _cancel_tab_requests()
    from . import variant_editor
    variant_editor._clear_live_previews_on_save(None)


def _cancel_tab_requests():
    for callback in _tab_timers:
        if bpy.app.timers.is_registered(callback):
            bpy.app.timers.unregister(callback)
    _tab_timers.clear()


def _request_tab(window, space):
    # Category enums are read-only until Blender has drawn the newly opened sidebar.
    attempts = 0

    def select():
        nonlocal attempts
        try:
            area = next((area for area in window.screen.areas if area.spaces.active == space), None)
            region = next((r for r in area.regions if r.type == 'UI'), None) if area else None
            if region is not None and region.is_property_readonly('active_panel_category'):
                attempts += 1
                area.tag_redraw()
                if attempts < 20:
                    return 0.1
                message = 'Could not select the Recipes tab automatically; select it in the sidebar.'
                print('[Arsenal] ' + message)
                bpy.context.window_manager.popup_menu(
                    lambda menu, _context: menu.layout.label(text=message),
                    title='Animation Recipes', icon='ERROR')
            elif region is not None:
                region.active_panel_category = CATEGORY
                area.tag_redraw()
        except ReferenceError:
            pass
        _tab_timers.discard(select)
        return None

    _tab_timers.add(select)
    bpy.app.timers.register(select, first_interval=0.1)


def canvas(scene, width, top, scale=1):
    """Return display/hit geometry in region pixels, independent of GPU and RNA operators."""
    items, y = [], top
    left, right = 12 * scale, max(120 * scale, width - 32 * scale)
    line = 26 * scale

    def add(kind, x, bottom, w, h, recipe='', index=-1, montage='', track=0, text=''):
        items.append(Item(kind, (x, bottom, max(1, w), h), recipe, index, montage, track, text))

    add('title', left, y - line, right - left, line, text='Animation Recipes (WIP)')
    y -= line + 8 * scale
    for recipe in scene.arsenal_families.timelines:
        if not recipe.active:
            continue
        name = recipe.name
        add('collapse', left, y - line, right - left - 28 * scale, line, name,
            text=('v  ' if recipe.expanded else '>  ') + families.label_for(name)
                 + (' *' if active_preview(scene) == name else ''))
        add('options', right - 26 * scale, y - line, 26 * scale, line, name, text='...')
        y -= line + 4 * scale
        if not recipe.expanded:
            y -= 6 * scale
            continue
        drag = _drags.get(scene.as_pointer())
        data = drag.data if drag and drag.recipe == name else timeline_ui.snapshot(recipe)
        extent = max(1, data['end'], *(stage['end'] for stage in data['stages']))
        x1, x2 = left + 23 * scale, right - 25 * scale
        span = max(1, x2 - x1)
        for track in range(2):
            bottom = y - 32 * scale
            add('lane', x1, bottom, span, 30 * scale, name, track=track)
            add('label', left, bottom, 22 * scale, 30 * scale, text=str(track + 1))
            add('add', x2 + 2 * scale, bottom, 23 * scale, 30 * scale, name, track=track, text='+')
            for index, stage in enumerate(data['stages']):
                if stage.get('track', index % 2) != track:
                    continue
                action = (bpy.data.actions.get(stage.get('action', '')) if stage.get('override')
                          else families.stage_action(scene, [s for s in recipe.stages if s.enabled][index]))
                start = timeline_ui.frame_x(stage['start'], x1, span, extent)
                end = timeline_ui.frame_x(stage['end'], x1, span, extent)
                add('clip', start, bottom + 2 * scale, max(10 * scale, end - start), 26 * scale,
                    name, index=index, track=track, text=action.name if action else 'Choose Action')
            y -= 34 * scale
        add('ruler', x1, y - 23 * scale, span, 23 * scale, name, text=str(extent))
        add('playhead', timeline_ui.frame_x(scene.frame_current + scene.frame_subframe - 1, x1, span, extent),
            y - 23 * scale, 1, 92 * scale, name)
        y -= 27 * scale
        add('length', left, y - line, right - left, line, name,
            text=f'Length: {data["end"]} frames ({data["end"] / 30:.2f}s)')
        y -= line + 3 * scale
        add('preview', left, y - line, right - left, line, name,
            text='* Active Preview' if active_preview(scene) == name else 'o Enable Preview')
        y -= line + 3 * scale
        add('events', left, y - line, right - left, line, name,
            text=('v  ' if recipe.events_expanded else '>  ') + 'Sounds & gameplay events'
                 + f' ({sum(len(m.events) for m in recipe.montages)})')
        y -= line
        if recipe.events_expanded:
            edit_events = scene.arsenal_families.edit_event_timing
            add('event_mode', left, y - line, right - left, line, name,
                text=('[x]' if edit_events else '[ ]') + ' Custom events (all recipes)')
            y -= line
            if not edit_events:
                for text in ('Using existing ZoneKit events.', 'Timings adapt to clip length.',
                             'Check sound/gameplay sync in game.'):
                    add('label', left, y - line, right - left, line, text=text)
                    y -= line
            elif not recipe.montages:
                add('label', left, y - line, right - left, line, text='Captured automatically during setup.')
                y -= line
            for montage in (recipe.montages if edit_events else ()):
                add('montage', left, y - line, right - left, line, name,
                    montage=montage.name, text=('v ' if montage.expanded else '> ')
                    + montage.side.title() + f' events ({len(montage.events)})')
                y -= line
                if montage.expanded:
                    saved = next(m for m in data['montages'] if m['name'] == montage.name)
                    for index, event in enumerate(saved['events']):
                        add('event_label', left, y - 20 * scale, right - left, 20 * scale,
                            name, index=index, montage=montage.name, text=event['name'])
                        y -= 20 * scale
                        add('event_lane', x1, y - 20 * scale, span, 20 * scale, name)
                        start = timeline_ui.frame_x(event['start'], x1, span, extent)
                        end = timeline_ui.frame_x(event['end'], x1, span, extent)
                        add('event', start - (3 * scale if not event['state'] else 0), y - 18 * scale,
                            max(6 * scale, end - start), 16 * scale, name, index, montage.name,
                            text=f'{event["start"]:g}' + (f' - {event["end"]:g}' if event['state'] else ''))
                        y -= 23 * scale
                    add('review', left, y - line, right - left, line, name,
                        montage=montage.name, text=('[x]' if montage.reviewed else '[ ]')
                        + ' Event timing reviewed')
                    y -= line
            if edit_events:
                add('load', left, y - line, right - left, line, name, text='Load saved events...')
                y -= line
        from . import variant_editor
        status = variant_editor.recipe_preview_status(scene, name)
        problem = timeline_ui.validate(data)
        if problem or status:
            add('status', left, y - line, right - left, line, name, text=problem or status)
            y -= line
        y -= 14 * scale
    add('new', left, y - line, right - left, line, text='+ New Recipe')
    y -= line + 6 * scale
    add('help', left, y - line, right - left, line, text='?  Drag clips / edges. Overlap = blend.')
    return items, top - y + line + 12 * scale


def hit_test(items, x, y):
    passive = {'title', 'label', 'lane', 'playhead', 'event_lane', 'status'}
    return next((item for item in reversed(items) if item.kind not in passive and item.contains(x, y)), None)


def _scale(context):
    return context.preferences.system.ui_scale


def _geometry(context):
    scale = _scale(context)
    top = context.region.view2d.view_to_region(0, 0, clip=False)[1] - 8 * scale
    return canvas(context.scene, context.region.width, top, scale)[0]


def _draw():
    global _draw_error
    context = bpy.context
    if (context.region is None or context.region.type != 'UI'
            or context.region.active_panel_category != CATEGORY):
        return
    state = getattr(context.scene, 'arsenal_families', None)
    if state is None or not state.enabled or _draw_error:
        return
    try:
        drag = _drags.get(context.scene.as_pointer())
        if drag:
            try:
                drag.owner.as_pointer()
            except ReferenceError:
                drag.close(cancel=True)
        scale = _scale(context)
        items = _geometry(context)
        gpu.state.blend_set('ALPHA')
        try:
            for item in items:
                x, y, width, height = item.rect
                color = (0.16, 0.17, 0.18, 1)
                if item.kind == 'clip':
                    color = COLORS[int(hashlib.sha256(item.text.encode()).hexdigest()[:4], 16) % len(COLORS)]
                elif item.kind in {'lane', 'event_lane'}:
                    color = (0.09, 0.10, 0.11, 1)
                elif item.kind == 'event':
                    color = (0.20, 0.48, 0.67, 1)
                elif item.kind == 'preview' and item.text.startswith('*'):
                    color = (0.65, 0.28, 0.09, 1)
                elif item.kind == 'playhead':
                    color = (1, 0.45, 0.06, 1)
                timeline_ui._rect(x, y, width, height, color)
                if item.kind == 'ruler':
                    extent = float(item.text)
                    ticks = max(2, int(width / (55 * scale)))
                    for tick in range(ticks + 1):
                        at = x + width * tick / ticks
                        timeline_ui._rect(at, y + height - 5 * scale, 1, 5 * scale, (0.6, 0.6, 0.6, 1))
                        timeline_ui._text(at, y + 3 * scale, f'{extent * tick / ticks:g}', round(10 * scale))
                    continue
                text = item.text
                if item.kind == 'clip':
                    timeline_ui._rect(x, y, 3 * scale, height, (0.8, 0.8, 0.8, 1))
                    timeline_ui._rect(x + width - 3 * scale, y, 3 * scale, height, (0.8, 0.8, 0.8, 1))
                    if width > 55 * scale:
                        timeline_ui._text(x + width - 27 * scale, y + 8 * scale, 'v  x', round(11 * scale))
                    text = text[:max(1, int((width - 34 * scale) / (7 * scale)))]
                elif item.kind != 'playhead':
                    text = text[:max(1, int((width - 8 * scale) / (6.6 * scale)))]
                if text and item.kind not in {'lane', 'playhead', 'event_lane'}:
                    timeline_ui._text(x + 4 * scale, y + max(3, (height - 13 * scale) / 2),
                                      text, round((15 if item.kind == 'title' else 12) * scale))
        finally:
            gpu.state.blend_set('NONE')
    except (ReferenceError, RuntimeError, TypeError, ValueError, KeyError) as error:
        _draw_error = f'Recipe sidebar: {error}'
        print('[Arsenal] ' + _draw_error)
        context.region.tag_redraw()


class _Drag:
    def __init__(self, owner, context, item, event):
        self.owner, self.scene, self.recipe = owner, context.scene, item.recipe
        self.window, self.space = context.window, context.space_data
        self.item, self.origin = item, event.mouse_region_x
        self.original_frame = self.scene.frame_current, self.scene.frame_subframe
        recipe = self.scene.arsenal_families.timelines[self.recipe]
        self.original, self.data = timeline_ui.snapshot(recipe), timeline_ui.snapshot(recipe)
        ruler = next(i for i in _geometry(context) if i.recipe == self.recipe and i.kind == 'ruler')
        self.left, self.width, self.extent = ruler.rect[0], ruler.rect[2], float(ruler.text)
        self.part = 'move'
        if item.kind in {'clip', 'event'} and not event.shift:
            x, _y, width, _height = item.rect
            if event.mouse_region_x < x + 6 * _scale(context):
                self.part = 'left'
            elif event.mouse_region_x > x + width - 6 * _scale(context):
                self.part = 'right'
        self.closed = False

    def request(self):
        from . import variant_editor
        session = variant_editor._recipe_previews.get(self.scene.as_pointer())
        if session and session.name == self.recipe:
            session.request(self.data)

    def update(self, event):
        if self.item.kind == 'ruler':
            frame = min(self.data['end'], max(0, timeline_ui.x_frame(
                event.mouse_region_x, self.left, self.width, self.extent)))
            frame = round(frame) if event.shift else round(frame * 4) / 4
            self.scene.frame_set(1 + math.floor(frame), subframe=frame - math.floor(frame))
            return
        if self.item.kind == 'clip':
            before = self.original['stages'][self.item.index]
            after = self.data['stages'][self.item.index]
            point = False
        else:
            before_m = next(m for m in self.original['montages'] if m['name'] == self.item.montage)
            after_m = next(m for m in self.data['montages'] if m['name'] == self.item.montage)
            before, after = before_m['events'][self.item.index], after_m['events'][self.item.index]
            point = not before['state']
        delta = (event.mouse_region_x - self.origin) * self.extent / self.width
        if event.shift:
            anchor = before['end'] if self.part == 'right' else before['start']
            delta = round(anchor + delta) - anchor
        after['start'], after['end'] = timeline_ui.drag_range(
            before['start'], before['end'], delta, self.part, point=point)
        self.data['end'] = max(self.original['end'], math.ceil(after['end']))
        self.request()

    def close(self, *, cancel):
        if self.closed:
            return
        self.closed = True
        _drags.pop(self.scene.as_pointer(), None)
        if cancel:
            self.scene.frame_set(self.original_frame[0], subframe=self.original_frame[1])
        from . import variant_editor
        variant_editor.recipe_timing_changed(self.scene, self.recipe)
        self.owner = None


class ARSENAL_OT_RecipePointer(bpy.types.Operator):
    bl_idname = 'anim.arsenal_recipe_pointer'
    bl_label = 'Edit Recipe'
    bl_description = 'Move clips, resize their edges, or scrub the recipe ruler; Escape cancels'
    bl_options = {'UNDO', 'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return (context.area is not None and context.area.type == 'VIEW_3D'
                and context.region is not None and context.region.type == 'UI'
                and context.region.active_panel_category == CATEGORY
                and getattr(context.scene, 'arsenal_families', None) is not None
                and context.scene.arsenal_families.enabled)

    def invoke(self, context, event):
        item = hit_test(_geometry(context), event.mouse_region_x, event.mouse_region_y)
        if item is None:
            return {'PASS_THROUGH'}
        recipe = context.scene.arsenal_families.timelines.get(item.recipe)
        if item.kind in {'clip', 'ruler', 'event'}:
            if item.kind == 'clip':
                x, _y, width, _height = item.rect
                local = event.mouse_region_x - x
                if width > 55 * _scale(context) and width - 31 * _scale(context) < local < width - 4 * _scale(context):
                    operation = 'DELETE' if local > width - 17 * _scale(context) else 'REPLACE'
                    source_index = [i for i, stage in enumerate(recipe.stages) if stage.enabled][item.index]
                    bpy.ops.anim.arsenal_recipe_clip('INVOKE_DEFAULT', recipe_name=item.recipe,
                                                    index=source_index, operation=operation)
                    return {'FINISHED'}
            if context.scene.as_pointer() in _drags:
                return {'PASS_THROUGH'}
            self._session = _Drag(self, context, item, event)
            _drags[context.scene.as_pointer()] = self._session
            context.window_manager.modal_handler_add(self)
            if item.kind == 'ruler':
                self._session.update(event)
            return {'RUNNING_MODAL'}
        if item.kind == 'collapse':
            recipe.expanded = not recipe.expanded
        elif item.kind == 'events':
            recipe.events_expanded = not recipe.events_expanded
        elif item.kind == 'event_mode':
            state = context.scene.arsenal_families
            state.edit_event_timing = not state.edit_event_timing
        elif item.kind == 'montage':
            montage = recipe.montages[item.montage]
            montage.expanded = not montage.expanded
        elif item.kind == 'review':
            montage = recipe.montages[item.montage]
            montage.reviewed = not montage.reviewed
        elif item.kind == 'preview':
            bpy.ops.anim.arsenal_recipe_active(recipe_name=item.recipe)
        elif item.kind == 'add':
            bpy.ops.anim.arsenal_recipe_clip('INVOKE_DEFAULT', recipe_name=item.recipe,
                                            visual_track=item.track, operation='ADD')
        elif item.kind == 'length':
            bpy.ops.anim.arsenal_recipe_length('INVOKE_DEFAULT', recipe_name=item.recipe)
        elif item.kind == 'event_label':
            event = recipe.montages[item.montage].events[item.index]
            bpy.ops.anim.arsenal_edit_recipe_event('INVOKE_DEFAULT', recipe_name=item.recipe,
                                                 montage_name=item.montage, index=item.index,
                                                 is_state=event.is_state)
        elif item.kind == 'load':
            bpy.ops.anim.arsenal_load_recipe_events('INVOKE_DEFAULT', recipe_name=item.recipe)
        elif item.kind == 'options':
            bpy.ops.anim.arsenal_recipe_options('INVOKE_DEFAULT', recipe_name=item.recipe)
        elif item.kind == 'new':
            bpy.ops.anim.arsenal_recipe_new('INVOKE_DEFAULT')
        elif item.kind == 'help':
            bpy.ops.anim.arsenal_recipe_help('INVOKE_DEFAULT')
        context.region.tag_redraw()
        return {'FINISHED'}

    def modal(self, context, event):
        session = self._session
        try:
            if session.closed:
                return {'CANCELLED'}
            if (context.window != session.window or context.space_data != session.space
                    or event.type in {'ESC', 'RIGHTMOUSE'}):
                session.close(cancel=True)
                return {'CANCELLED'}
            if event.type == 'MIDDLEMOUSE' and event.value == 'PRESS' and session.item.kind == 'clip':
                stage = session.data['stages'][session.item.index]
                stage['track'] = 1 - stage.get('track', 0)
            if event.type == 'MOUSEMOVE':
                session.update(event)
            if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
                recipe = session.scene.arsenal_families.timelines[session.recipe]
                timeline_ui.apply(recipe, session.original, session.data)
                session.close(cancel=False)
                return {'FINISHED'}
            context.area.tag_redraw()
            return {'RUNNING_MODAL'}
        except (ReferenceError, ValueError, RuntimeError, KeyError) as error:
            session.close(cancel=True)
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}

    def cancel(self, context):
        self._session.close(cancel=True)


def _enum_item(cache, name, label, description):
    # Blender retains enum string pointers; keep entries and numeric IDs stable.
    if name not in cache:
        cache[name] = (name, label, description, 0, len(cache))
    return cache[name]


def _actions(self, context):
    return [_enum_item(_action_items, action.name, action.name, 'Reference this Action without copying it')
            for action in bpy.data.actions if not action.is_action_legacy
            and not action.get(variants.GENERATED) and not action.get(export.importer.ACTION_MARKER)
            and not action.name.startswith(('__Arsenal', '__arsenal'))]


class ARSENAL_OT_RecipeClip(bpy.types.Operator):
    bl_idname = 'anim.arsenal_recipe_clip'
    bl_label = 'Choose Action'
    bl_description = 'Add, replace or remove an Action reference; source animation data is never deleted'
    bl_options = {'REGISTER', 'UNDO'}
    bl_property = 'action_name'
    recipe_name: bpy.props.StringProperty()
    index: bpy.props.IntProperty(default=-1)
    visual_track: bpy.props.IntProperty(min=0, max=1)
    operation: bpy.props.EnumProperty(items=[(key, key.title(), '') for key in ('ADD', 'REPLACE', 'DELETE', 'TRACK')])
    action_name: bpy.props.EnumProperty(items=_actions)

    def invoke(self, context, event):
        if self.operation in {'DELETE', 'TRACK'}:
            return self.execute(context)
        choices = _actions(self, context)
        if not choices:
            self.report({'ERROR'}, 'Retarget or create an authored rig Action before adding a clip.')
            return {'CANCELLED'}
        self.action_name = choices[0][0]
        context.window_manager.invoke_search_popup(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        recipe = context.scene.arsenal_families.timelines.get(self.recipe_name)
        if recipe is None or self.operation != 'ADD' and not 0 <= self.index < len(recipe.stages):
            self.report({'ERROR'}, 'Recipe clip is no longer available.')
            return {'CANCELLED'}
        if self.operation == 'TRACK':
            recipe.stages[self.index].visual_track = 1 - recipe.stages[self.index].visual_track
            return {'FINISHED'}
        if self.operation == 'DELETE':
            recipe.stages.remove(self.index)
        else:
            action = bpy.data.actions.get(self.action_name)
            if action is None:
                self.report({'ERROR'}, 'Choose an existing Action.')
                return {'CANCELLED'}
            if self.operation == 'ADD':
                stage = recipe.stages.add()
                stage.name = uuid.uuid4().hex
                stage.start = max(0, round((context.scene.frame_current + context.scene.frame_subframe - 1) * 4) / 4)
                stage.end = stage.start + max(1, round(float(action.frame_range[1] - action.frame_range[0]) * 4) / 4)
                stage.visual_track = self.visual_track
                recipe.end_frame = max(recipe.end_frame, math.ceil(stage.end))
            else:
                stage = recipe.stages[self.index]
            stage.use_action = True
            stage.action = action
        recipe.customized = True
        recipe_events.timing_changed(recipe, context)
        return {'FINISHED'}


class ARSENAL_OT_RecipeLength(bpy.types.Operator):
    bl_idname = 'anim.arsenal_recipe_length'
    bl_label = 'Scale Recipe Length'
    bl_description = 'Scale every clip and event proportionally; source Action timing stays unchanged'
    bl_options = {'REGISTER', 'UNDO'}
    recipe_name: bpy.props.StringProperty()
    length: bpy.props.IntProperty(name='Length (frames)', min=1)

    def invoke(self, context, event):
        recipe = context.scene.arsenal_families.timelines.get(self.recipe_name)
        if recipe is None:
            self.report({'ERROR'}, 'Recipe is no longer available.')
            return {'CANCELLED'}
        self.length = recipe.end_frame
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        self.layout.prop(self, 'length')
        self.layout.label(text=f'{self.length / 30:.2f} seconds at 30 FPS')
        self.layout.label(text='All clips and events scale together.')

    def execute(self, context):
        recipe = context.scene.arsenal_families.timelines.get(self.recipe_name)
        try:
            if recipe is None:
                raise ValueError('Recipe is no longer available.')
            families.scale_recipe(recipe, self.length)
        except ValueError as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class ARSENAL_OT_RecipeActive(bpy.types.Operator):
    bl_idname = 'anim.arsenal_recipe_active'
    bl_label = 'Set Active Recipe Preview'
    bl_description = 'Toggle the only active recipe preview; use Blender timeline playback normally'
    recipe_name: bpy.props.StringProperty()

    def execute(self, context):
        from . import variant_editor
        try:
            if active_preview(context.scene) == self.recipe_name:
                variant_editor.clear_recipe_live_preview(context.scene)
            else:
                variants.clear_previews(context.scene)
                session = variant_editor.begin_recipe_live_preview(context.scene, self.recipe_name, None)
                recipe = context.scene.arsenal_families.timelines.get(self.recipe_name)
                if recipe and not 1 <= context.scene.frame_current <= recipe.end_frame + 1:
                    context.scene.frame_set(1)
                variant_editor.finish_recipe_live_preview(session, commit=True)
        except (ValueError, RuntimeError) as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


def _outputs(self, context):
    settings = context.scene.stalker2_animation_importer
    try:
        pairs, *_unused = export.importer._scan_library(
            bpy.path.abspath(settings.animation_root), settings.weapon_name.strip())
    except (ValueError, OSError) as error:
        print(f'[Arsenal] Cannot list recipe outputs: {error}')
        return []
    return [_enum_item(_output_items, name, families.label_for(name), 'Use this template animation output')
            for name, _player, _weapon in pairs
            if context.scene.arsenal_families.timelines.get(name) is None]


class ARSENAL_OT_RecipeNew(bpy.types.Operator):
    bl_idname = 'anim.arsenal_recipe_new'
    bl_label = 'New Recipe for Template Animation'
    bl_description = 'Create an empty recipe for an existing template output, then add Action clips'
    bl_options = {'REGISTER', 'UNDO'}
    bl_property = 'output'
    output: bpy.props.EnumProperty(items=_outputs)

    def invoke(self, context, event):
        choices = _outputs(self, context)
        if not choices:
            self.report({'ERROR'}, 'No unused template outputs are available. Check the donor folder and refresh Action Mapping.')
            return {'CANCELLED'}
        self.output = choices[0][0]
        context.window_manager.invoke_search_popup(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        settings = context.scene.stalker2_animation_importer
        recipe = None
        try:
            pairs, *_unused = export.importer._scan_library(
                bpy.path.abspath(settings.animation_root), settings.weapon_name.strip())
            pair = next((pair for pair in pairs if pair[0] == self.output), None)
            if pair is None or context.scene.arsenal_families.timelines.get(self.output):
                raise ValueError('Choose an unused template output.')
            stand_in = export.importer.stand_in_half(pair)
            donor = pair[1] if stand_in == 'weapon' else pair[2]
            length = max(1, round(export.fbx_take_duration(donor) * 30))
            recipe = context.scene.arsenal_families.timelines.add()
            recipe.name, recipe.binding = pair[0], json.dumps([pair[1], pair[2], []])
            recipe.end_frame, recipe.fps = length, 30
            recipe.customized, recipe.active, recipe.expanded = True, True, True
            recipe_events.load_setup_events(context.scene)
        except (ValueError, RuntimeError, OSError) as error:
            if recipe is not None:
                context.scene.arsenal_families.timelines.remove(
                    context.scene.arsenal_families.timelines.find(recipe.name))
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class ARSENAL_OT_RecipeRemove(bpy.types.Operator):
    bl_idname = 'anim.arsenal_recipe_remove'
    bl_label = 'Remove Custom Recipe'
    bl_description = 'Remove this custom recipe without changing its source Actions or template assets'
    bl_options = {'UNDO'}
    recipe_name: bpy.props.StringProperty()

    def execute(self, context):
        recipes = context.scene.arsenal_families.timelines
        index = recipes.find(self.recipe_name)
        if index < 0:
            self.report({'ERROR'}, 'Recipe is no longer available.')
            return {'CANCELLED'}
        if active_preview(context.scene) == self.recipe_name:
            from . import variant_editor
            variant_editor.clear_recipe_live_preview(context.scene)
        recipes.remove(index)
        return {'FINISHED'}


class ARSENAL_OT_RecipeOptions(bpy.types.Operator):
    bl_idname = 'anim.arsenal_recipe_options'
    bl_label = 'Recipe Options'
    bl_description = 'Precise clip editing, native montage capture and reset options'
    recipe_name: bpy.props.StringProperty()

    def invoke(self, context, event):
        return context.window_manager.invoke_popup(self, width=360)

    def draw(self, context):
        recipe = context.scene.arsenal_families.timelines.get(self.recipe_name)
        if recipe is None:
            self.layout.label(text='Recipe is no longer available.', icon='ERROR')
            return
        for index, stage in enumerate(recipe.stages):
            action = families.stage_action(context.scene, stage)
            box = self.layout.box()
            row = box.row(align=True)
            row.label(text=action.name if action else 'Missing Action')
            for operation, icon in (('REPLACE', 'DOWNARROW_HLT'), ('DELETE', 'X'), ('TRACK', 'NLA')):
                op = row.operator('anim.arsenal_recipe_clip', text='', icon=icon)
                op.recipe_name, op.index, op.operation = recipe.name, index, operation
            row = box.row(align=True)
            row.prop(stage, 'start')
            row.prop(stage, 'end')
            box.prop(stage, 'hold_end_pose')
        self.layout.prop(context.scene.arsenal_families, 'edit_event_timing')
        if context.scene.arsenal_families.edit_event_timing:
            self.layout.operator('anim.arsenal_load_recipe_events', text='Load Saved Montage Events').recipe_name = recipe.name
            for montage in recipe.montages:
                row = self.layout.row(align=True)
                row.label(text=f'{montage.side.title()}: {montage.name.rsplit("/", 1)[-1]}')
                op = row.operator('anim.arsenal_remove_recipe_events', text='', icon='X')
                op.recipe_name, op.montage_name = recipe.name, montage.name
        else:
            self.layout.label(text='Using existing ZoneKit event timing.')
            self.layout.label(text='Timings adapt proportionally to clip length.')
        if families._stage_keys(context.scene, recipe.name):
            self.layout.operator('anim.arsenal_reset_recipe', text='Reset to Template Timing').recipe_name = recipe.name
        if recipe.customized and not json.loads(recipe.binding)[2]:
            self.layout.operator('anim.arsenal_recipe_remove').recipe_name = recipe.name

    def execute(self, context):
        return {'FINISHED'}


class ARSENAL_OT_RecipeHelp(bpy.types.Operator):
    bl_idname = 'anim.arsenal_recipe_help'
    bl_label = 'Animation Recipes'
    bl_description = 'How to assemble Actions and adjust sounds and gameplay events'

    def invoke(self, context, event):
        return context.window_manager.invoke_popup(self, width=420)

    def draw(self, context):
        for line in ('Actions are referenced, not copied or deleted.',
                     '+ adds an Action at the current playhead.',
                     'Drag a clip to move it; drag its edges to stretch it.',
                     'Middle-click during a drag switches visual track.',
                     'Shift moves narrow clips and snaps movement to whole frames.',
                     'Click the ruler to scrub. Orange line = current frame.',
                     'Gaps blend to the next start pose by default.',
                     'Clip options: Hold End Pose in Gap keeps the last pose.',
                     'Overlap is the full blend; outer gaps hold.',
                     'Length scales clips and events together at 30 FPS.',
                     'Enable Preview sets the only active recipe; use normal playback.',
                     'Existing ZoneKit events are reused by default.',
                     'Their clip-relative timing follows changed animation lengths.',
                     'Custom Event Timings (WIP) opts all recipes into event editing.',
                     'Only custom event mode requires captured/reviewed events.'):
            self.layout.label(text=line)

    def execute(self, context):
        return {'FINISHED'}


class ARSENAL_OT_OpenRecipes(bpy.types.Operator):
    bl_idname = 'anim.arsenal_open_recipes'
    bl_label = 'Open Animation Recipes'
    bl_description = 'Open the two-track recipe editor in the Recipes sidebar tab'

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == 'VIEW_3D'

    def execute(self, context):
        global _draw_error
        _draw_error = ''
        context.space_data.show_region_ui = True
        region = next((region for region in context.area.regions if region.type == 'UI'), None)
        if region is None:
            self.report({'ERROR'}, 'Open Animation Recipes from a 3D View.')
            return {'CANCELLED'}
        if region.is_property_readonly('active_panel_category'):
            _request_tab(context.window, context.space_data)
        else:
            region.active_panel_category = CATEGORY
        context.area.tag_redraw()
        return {'FINISHED'}


class ARSENAL_PT_RecipeSidebar(bpy.types.Panel):
    bl_idname = 'ARSENAL_PT_RecipeSidebar'
    bl_label = 'Animation Recipes'
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = CATEGORY
    bl_options = {'HIDE_HEADER'}

    @classmethod
    def register(cls):
        global _handle, _draw_error
        _draw_error = ''
        _handle = bpy.types.SpaceView3D.draw_handler_add(_draw, (), 'UI', 'POST_PIXEL')
        bpy.app.handlers.save_pre.insert(0, _cancel_drags)
        bpy.app.handlers.load_pre.append(_before_load)
        config = bpy.context.window_manager.keyconfigs.addon
        if config is not None:
            keymap = config.keymaps.new(name='Window', space_type='EMPTY', region_type='WINDOW')
            item = keymap.keymap_items.new('anim.arsenal_recipe_pointer', 'LEFTMOUSE', 'PRESS', head=True)
            _keymaps.append((keymap, item))

    @classmethod
    def unregister(cls):
        global _handle
        _cancel_drags(None)
        _cancel_tab_requests()
        bpy.app.handlers.save_pre.remove(_cancel_drags)
        bpy.app.handlers.load_pre.remove(_before_load)
        if _handle is not None:
            bpy.types.SpaceView3D.draw_handler_remove(_handle, 'UI')
            _handle = None
        for keymap, item in _keymaps:
            keymap.keymap_items.remove(item)
        _keymaps.clear()

    def draw(self, context):
        state = context.scene.arsenal_families
        if not state.enabled:
            self.layout.prop(state, 'enabled')
            self.layout.label(text='Enable Action Mapping to assemble recipes.')
            return
        if _draw_error:
            self.layout.label(text=_draw_error, icon='ERROR')
            self.layout.operator('anim.arsenal_open_recipes', text='Retry Recipe Editor')
            return
        rig, _backup = export.find_export_rig(context)
        families.request_refresh(context.scene, rig)
        _items, height = canvas(context.scene, context.region.width, 0, _scale(context))
        row = self.layout.row()
        row.scale_y = height / (20 * _scale(context))
        row.label(text='')


CLASSES = (ARSENAL_OT_RecipePointer, ARSENAL_OT_RecipeClip, ARSENAL_OT_RecipeLength,
           ARSENAL_OT_RecipeActive, ARSENAL_OT_RecipeNew, ARSENAL_OT_RecipeRemove, ARSENAL_OT_RecipeOptions,
           ARSENAL_OT_RecipeHelp, ARSENAL_OT_OpenRecipes, ARSENAL_PT_RecipeSidebar)
