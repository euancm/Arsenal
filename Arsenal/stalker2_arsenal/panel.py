import bpy


class ARSENAL_PT_MainPanel(bpy.types.Panel):
    """
    Addon panel
    """
    bl_label = '3. Retarget'
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'STALKER 2'
    bl_order = 3

    def draw_object(self, col, context):
        col.operator('object.arsenal_retarget_animation', text='Retarget Animation')

    def draw(self, context):
        layout = self.layout
        col = layout.column()
        if not context.object:
            return

        if context.object.mode == 'OBJECT':
            self.draw_object(col, context)
