"""Disposable viewport editor for recipe timing; no animation data is modified."""

import math

import blf
import bpy
import gpu
from gpu_extras.batch import batch_for_shader


def frame_x(frame, left, width, extent):
    return left + frame * width / extent


def x_frame(x, left, width, extent):
    return (x - left) * extent / width


def drag_range(start, end, delta, part, *, point=False):
    """Return quarter-frame aligned values without changing the source record."""
    delta = round(delta * 4) / 4
    if point:
        value = max(0.0, start + delta)
        return value, value
    if part == 'left':
        return max(0.0, min(start + delta, end - 0.25)), end
    if part == 'right':
        return start, max(start + 0.25, end + delta)
    delta = max(-start, delta)
    return start + delta, end + delta


def snapshot(timeline):
    state = getattr(getattr(timeline, 'id_data', None), 'arsenal_families', None)
    return {
        'end': timeline.end_frame,
        'fps': timeline.fps,
        'edit_events': state.edit_event_timing if state is not None else True,
        'stages': [{'key': s.slot_key, 'start': s.start, 'end': s.end,
                    'action': s.action.name if getattr(s, 'use_action', False) and s.action else '',
                    'hold_end_pose': getattr(s, 'hold_end_pose', False),
                    'override': getattr(s, 'use_action', False), 'track': getattr(s, 'visual_track', 0)}
                   for s in timeline.stages if getattr(s, 'enabled', True)],
        'montages': [
            {'name': m.name, 'side': m.side, 'reviewed': m.reviewed,
             'review_signature': m.review_signature, 'events': [
                {'index': e.index, 'name': e.name, 'track': e.track, 'state': e.is_state,
                 'start': e.start, 'end': e.end} for e in m.events]}
            for m in getattr(timeline, 'montages', ())
        ],
    }


def restore_reviews(timeline, original):
    for saved in original['montages']:
        montage = timeline.montages.get(saved['name'])
        if montage is None or montage.side != saved['side']:
            continue
        if montage.reviewed != saved['reviewed']:
            montage.reviewed = saved['reviewed']
        # Setting reviewed can recompute the fingerprint from actions changed
        # while the modal editor was open; retain the originally reviewed one.
        montage.review_signature = saved['review_signature']


def validate(data):
    end = data['end']
    if not math.isfinite(end) or end < 1:
        return 'Duration must be at least one frame.'
    stages = sorted(data['stages'], key=lambda stage: stage['start'])
    if not stages:
        return 'Add an Action clip to this recipe.'
    for stage in stages:
        start, stop = stage['start'], stage['end']
        if not (math.isfinite(start) and math.isfinite(stop) and 0 <= start < stop <= end):
            return 'Stages must have positive duration within the recipe end.'
    for montage in (data['montages'] if data.get('edit_events', True) else ()):
        for event in montage['events']:
            start, stop = event['start'], event['end']
            if not math.isfinite(start) or not 0 <= start <= end:
                return 'Event markers must be within the recipe end.'
            if event['state'] and not (math.isfinite(stop) and start < stop <= end):
                return 'Event states must have positive duration within the recipe end.'
    return ''


def apply(timeline, original, edited):
    """Apply one transaction after detecting outside edits; retain entire RNA records."""
    if snapshot(timeline) != original:
        raise ValueError('Recipe changed while the editor was open; reopen it.')
    problem = validate(edited)
    if problem:
        raise ValueError(problem)
    stages_changed = original['end'] != edited['end'] or any(
        {key: value for key, value in before.items() if key != 'track'} !=
        {key: value for key, value in after.items() if key != 'track'}
        for before, after in zip(original['stages'], edited['stages']))
    if original['end'] != edited['end']:
        timeline.end_frame = edited['end']
    enabled = [stage for stage in timeline.stages if getattr(stage, 'enabled', True)]
    for stage, values in zip(enabled, edited['stages']):
        stage.visual_track = values.get('track', stage.visual_track)
        if stage.start != values['start']:
            stage.start = values['start']
        if stage.end != values['end']:
            stage.end = values['end']
        if stage.hold_end_pose != values.get('hold_end_pose', False):
            stage.hold_end_pose = values.get('hold_end_pose', False)
    # Move whole collection records rather than exchanging the slot keys.
    order = sorted(range(len(edited['stages'])), key=lambda index: edited['stages'][index]['start'])
    current = list(range(len(order)))
    for destination, original_index in enumerate(order if stages_changed and len(enabled) == len(timeline.stages) else []):
        source = current.index(original_index)
        if source != destination:
            timeline.stages.move(source, destination)
            current.insert(destination, current.pop(source))
            stages_changed = True
    for montage, before, after in zip(timeline.montages, original['montages'], edited['montages']):
        changed = before['events'] != after['events']
        for event, values in zip(montage.events, after['events']):
            if event.start != values['start']:
                event.start = values['start']
            if event.end != values['end']:
                event.end = values['end']
        if stages_changed or changed:
            montage.reviewed = False


def _rect(x, y, width, height, color):
    if width <= 0 or height <= 0:
        return
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    batch = batch_for_shader(shader, 'TRI_FAN', {
        'pos': ((x, y), (x + width, y), (x + width, y + height), (x, y + height))})
    shader.bind()
    shader.uniform_float('color', color)
    batch.draw(shader)


def _text(x, y, text, size=13, color=(1, 1, 1, 1)):
    blf.size(0, size)
    blf.color(0, *color)
    blf.position(0, x, y, 0)
    blf.draw(0, str(text))


class _RecipeTimelineSession:
    # Draw handlers can outlive the RNA operator that opened them.
    _instances = []

    def __init__(self, operator, recipe_name):
        self._operator = operator
        self.recipe_name = recipe_name
        self._closed = False
        self._handle = self._timer = self._area = None

    def report(self, levels, message):
        if self._operator is not None:
            try:
                self._operator.report(levels, message)
                return
            except ReferenceError:
                pass
        print(f'[Arsenal] {message}')

    def _cleanup(self):
        self._closed = True
        handle = getattr(self, '_handle', None)
        if handle is not None:
            self._handle = None
            bpy.types.SpaceView3D.draw_handler_remove(handle, 'WINDOW')
        timer = getattr(self, '_timer', None)
        if timer is not None:
            self._timer = None
            try:
                self._wm.event_timer_remove(timer)
            except ReferenceError:
                pass  # The window manager was removed during a file load.
        if self in self.__class__._instances:
            self.__class__._instances.remove(self)
        self._operator = None
        try:
            if self._area is not None:
                self._area.tag_redraw()
        except ReferenceError:
            pass

    def _cancel(self):
        if getattr(self, '_closed', False):
            return
        try:
            from . import variant_editor
            variant_editor.finish_recipe_live_preview(getattr(self, '_live', None), commit=False)
            if not getattr(self, '_live', None) and hasattr(self, '_original_frame'):
                self._scene.frame_set(self._original_frame[0], subframe=self._original_frame[1])
            timeline = self._scene.arsenal_families.timelines.get(self.recipe_name)
            if timeline is not None:
                restore_reviews(timeline, self._original)
        except (AttributeError, ReferenceError):
            pass
        finally:
            self._cleanup()

    def invoke(self, context, event):
        if not context.area or context.area.type != 'VIEW_3D':
            self.report({'ERROR'}, 'Open this editor from a 3D View.')
            return {'CANCELLED'}
        timeline = context.scene.arsenal_families.timelines.get(self.recipe_name)
        region = next((r for r in context.area.regions if r.type == 'WINDOW'), None)
        if timeline is None or region is None:
            self.report({'ERROR'}, 'Recipe or viewport is no longer available.')
            return {'CANCELLED'}
        import copy
        self._original = snapshot(timeline)
        self._data = copy.deepcopy(self._original)
        self._area, self._region, self._scene, self._wm = context.area, region, context.scene, context.window_manager
        self._window, self._space = context.window, context.area.spaces.active
        self._scroll, self._drag, self._message = 0, None, ''
        self._original_frame = context.scene.frame_current, context.scene.frame_subframe
        self._live = None
        try:
            from . import variant_editor
            self._live = variant_editor.begin_recipe_live_preview(context.scene, self.recipe_name, self._data)
        except ValueError as error:
            self._message = 'Preview unavailable: ' + str(error)
        self._handle = bpy.types.SpaceView3D.draw_handler_add(self._draw, (), 'WINDOW', 'POST_PIXEL')
        self._timer = self._wm.event_timer_add(0.5, window=context.window)
        self.__class__._instances.append(self)
        self._wm.modal_handler_add(self._operator)
        self._area.tag_redraw()
        return {'RUNNING_MODAL'}

    def _rows(self):
        rows = [('stage', i, s) for i, s in enumerate(self._data['stages'])]
        for mi, montage in enumerate(self._data['montages']):
            rows.extend(('event', (mi, ei), e) for ei, e in enumerate(montage['events']))
        return rows

    def _layout(self):
        width, height = self._region.width, self._region.height
        left, right = 190, max(260, width - 45)
        top, bottom = min(height - 122, max(150, height // 2)), 76
        rows = self._rows()
        visible = max(1, int((top - bottom) // 30))
        self._scroll = min(self._scroll, max(0, len(rows) - visible))
        values = [self._data['end']]
        for _, _, item in rows:
            values.extend((item['start'], item['end']))
        extent = max(2, max(values) * 1.2)
        if self._drag:
            extent = self._drag[4]
        return left, right, top, bottom, visible, extent, rows

    def _draw(self):
        if self._closed:
            return
        try:
            self._operator.as_pointer()
            self._draw_contents()
        except (ReferenceError, RuntimeError, TypeError) as error:
            try:
                self.report({'ERROR'}, f'Timeline editor closed: {error}')
            finally:
                self._cancel()

    def _draw_contents(self):
        if (bpy.context.window != self._window or bpy.context.space_data != self._space
                or bpy.context.region is None or bpy.context.region.type != 'WINDOW'
                or not self._sync_viewport(bpy.context)):
            return
        left, right, top, bottom, visible, extent, rows = self._layout()
        width, height = self._region.width, self._region.height
        gpu.state.blend_set('ALPHA')
        try:
            _rect(8, 8, width - 16, top + 102, (0.08, 0.08, 0.09, 0.96))
            fps = self._data['fps'] or 1
            _text(24, top + 82, self.recipe_name, 22)
            _text(left, top + 60,
                  f"{self._data['end']} frames / {self._data['end'] / fps:.2f}s at {fps:g} fps", 15)
            _text(24, top + 36, 'Drag bars/edges; Shift moves narrow bars. Drag ruler to scrub.', 13)
            _rect(left, bottom, right - left, top - bottom, (0.22, 0.22, 0.23, 1))
            for n in range(5):
                x = left + (right - left) * n / 4
                _rect(x, bottom, 1, top - bottom, (0.35, 0.35, 0.36, 1))
                _text(x, bottom - 18, f'{extent * n / 4:.1f}', 11)
            end_x = frame_x(self._data['end'], left, right - left, extent)
            _rect(end_x - 2, bottom, 4, top - bottom, (0.9, 0.15, 0.12, 1))
            _rect(end_x - 8, top + 3, 16, 16, (0.9, 0.15, 0.12, 1))
            _text(end_x + 10, top + 5, 'END', 12)
            playhead = frame_x(self._scene.frame_current + self._scene.frame_subframe - 1,
                               left, right - left, extent)
            _rect(playhead - 1, bottom - 25, 2, top - bottom + 25, (1, 0.8, 0.2, 0.9))
            for row, (kind, index, item) in enumerate(rows[self._scroll:self._scroll + visible]):
                y = top - (row + 1) * 30 + 3
                if kind == 'stage':
                    slot = self._scene.arsenal_families.slots.get(item['key'])
                    label = slot.label if slot else item['key']
                    color = (0.65, 0.65, 0.68, 1)
                else:
                    montage = self._data['montages'][index[0]]
                    label = f"{montage['side']} T{item['track']}: {item['name']}"
                    color = (0.28, 0.62, 0.84, 1)
                _text(22, y + 6, label[:24], 12)
                x1 = frame_x(item['start'], left, right - left, extent)
                x2 = frame_x(item['end'], left, right - left, extent)
                if kind == 'event' and not item['state']:
                    _rect(x1 - 4, y, 8, 23, color)
                else:
                    _rect(x1, y, max(3, x2 - x1), 23, color)
                    _rect(x1, y, 3, 23, (1, 1, 1, 1))
                    _rect(x2 - 3, y, 3, 23, (1, 1, 1, 1))
                    if x2 - x1 > 55:
                        _text(x1 + 8, y + 6, label[:max(1, int((x2 - x1 - 16) / 7))], 12)
            problem = self._message or validate(self._data)
            _text(24, 39, problem if problem else 'Gaps blend unless Hold End Pose is enabled. Enter: Apply  |  Esc: Cancel',
                  13, (1, 0.55, 0.4, 1) if problem else (1, 1, 1, 1))
            status = self._live.status if self._live else 'No live preview'
            _text(24, 19, f'Rows {self._scroll + 1 if rows else 0}-{min(len(rows), self._scroll + visible)} / {len(rows)} | {status}', 11)
        finally:
            gpu.state.blend_set('NONE')

    def _sync_viewport(self, context):
        if context.window is None or context.window != self._window or context.scene != self._scene:
            return False
        # Maximising replaces the Area but moves its existing SpaceView3D into the new screen.
        area = next((area for area in context.window.screen.areas
                     if area.type == 'VIEW_3D' and area.spaces.active == self._space), None)
        if area is None:
            return False
        region = next((region for region in area.regions if region.type == 'WINDOW'), None)
        if region is None:
            return False
        if area != self._area or region != self._region:
            self._drag = None
        self._area, self._region = area, region
        return True

    def modal(self, context, event):
        if getattr(self, '_closed', False):
            return {'CANCELLED'}
        try:
            if not self._sync_viewport(context):
                self._cancel()
                return {'CANCELLED'}
            return self._modal(context, event)
        except (ReferenceError, RuntimeError, TypeError) as error:
            try:
                self.report({'ERROR'}, f'Timeline editor closed: {error}')
            finally:
                self._cancel()
            return {'CANCELLED'}

    def _modal(self, context, event):
        if event.type == 'SPACE' and event.ctrl:
            self._drag = None
            return {'PASS_THROUGH'}
        if event.type in {'ESC', 'RIGHTMOUSE'} and event.value == 'PRESS':
            self._cancel()
            return {'CANCELLED'}
        if event.type in {'RET', 'NUMPAD_ENTER'} and event.value == 'PRESS':
            timeline = self._scene.arsenal_families.timelines.get(self.recipe_name)
            try:
                if timeline is None:
                    raise ValueError('Recipe no longer exists.')
                apply(timeline, self._original, self._data)
            except ValueError as error:
                self._message = str(error)
                self._area.tag_redraw()
                return {'RUNNING_MODAL'}
            from . import variant_editor
            variant_editor.finish_recipe_live_preview(getattr(self, '_live', None), commit=True)
            self._cleanup()
            return {'FINISHED'}
        left, right, top, bottom, visible, extent, rows = self._layout()
        x, y = event.mouse_x - self._region.x, event.mouse_y - self._region.y
        if event.type in {'WHEELUPMOUSE', 'WHEELDOWNMOUSE'}:
            self._scroll = max(0, min(max(0, len(rows) - visible),
                                      self._scroll + (-1 if event.type == 'WHEELUPMOUSE' else 1)))
        elif event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            self._message = ''
            end_x = frame_x(self._data['end'], left, right - left, extent)
            if abs(x - end_x) <= 10 and top <= y <= top + 25:
                self._drag = ('end', None, None, x, extent, self._data['end'], 0)
            elif left <= x <= right and bottom - 27 <= y < bottom:
                self._drag = ('scrub', None, None, x, extent, 0, 0)
                self._scrub(x, left, right, extent)
            elif left - 6 <= x <= right + 6 and bottom <= y <= top:
                row = int((top - y) // 30) + self._scroll
                if 0 <= row < len(rows) and row < self._scroll + visible:
                    kind, index, item = rows[row]
                    x1 = frame_x(item['start'], left, right - left, extent)
                    x2 = frame_x(item['end'], left, right - left, extent)
                    point = kind == 'event' and not item['state']
                    if x1 - 6 <= x <= max(x1 + 6, x2 + 6):
                        part = ('move' if point or event.shift else 'left' if abs(x - x1) <= 6 else
                                'right' if abs(x - x2) <= 6 else 'move')
                        self._drag = (kind, index, part, x, extent, item['start'], item['end'])
        elif event.type == 'MOUSEMOVE' and self._drag:
            kind, index, part, origin, drag_extent, start, end = self._drag
            delta = x_frame(x, 0, right - left, drag_extent) - x_frame(origin, 0, right - left, drag_extent)
            if kind == 'end':
                self._data['end'] = max(1, round(start + delta))
            elif kind == 'scrub':
                self._scrub(x, left, right, drag_extent)
            else:
                item = (self._data['stages'][index] if kind == 'stage'
                        else self._data['montages'][index[0]]['events'][index[1]])
                item['start'], item['end'] = drag_range(start, end, delta, part,
                                                        point=kind == 'event' and not item['state'])
            if kind != 'scrub' and getattr(self, '_live', None):
                self._live.request(self._data)
        elif event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            self._drag = None
        self._area.tag_redraw()
        return {'RUNNING_MODAL'}

    def _scrub(self, x, left, right, extent):
        elapsed = max(0, min(self._data['end'], x_frame(x, left, right - left, extent)))
        frame = 1 + round(elapsed * 4) / 4
        whole = math.floor(frame)
        self._scene.frame_set(whole, subframe=frame - whole)


class ARSENAL_OT_RecipeTimeline(bpy.types.Operator):
    bl_idname = 'anim.arsenal_recipe_timeline'
    bl_label = 'Edit Recipe Timeline'
    bl_description = 'Drag stages and montage events in the viewport; Enter applies, Escape cancels'
    bl_options = {'REGISTER', 'UNDO'}

    recipe_name: bpy.props.StringProperty()

    @classmethod
    def register(cls):
        from . import variant_editor
        handler = variant_editor._clear_live_previews_on_save
        if handler not in bpy.app.handlers.save_pre:
            bpy.app.handlers.save_pre.append(handler)

    @classmethod
    def unregister(cls):
        for session in _RecipeTimelineSession._instances[:]:
            session._cancel()
        from . import variant_editor
        handler = variant_editor._clear_live_previews_on_save
        if handler in bpy.app.handlers.save_pre:
            bpy.app.handlers.save_pre.remove(handler)
        for session in list(variant_editor._recipe_previews.values()):
            variant_editor.clear_recipe_live_preview(session.scene)

    def invoke(self, context, event):
        session = self._session = _RecipeTimelineSession(self, self.recipe_name)
        try:
            result = session.invoke(context, event)
            if result == {'CANCELLED'}:
                session._cancel()
            return result
        except (ReferenceError, RuntimeError, TypeError, ValueError) as error:
            try:
                session.report({'ERROR'}, f'Timeline editor could not open: {error}')
            finally:
                session._cancel()
            return {'CANCELLED'}

    def modal(self, context, event):
        return self._session.modal(context, event)

    def cancel(self, context):
        self._session._cancel()
