# SPDX-License-Identifier: GPL-3.0-or-later

bl_info = {
    "name": "Fast Move The Collection",
    "author": "Stanislav Kolesnikov",
    "version": (3, 9, 2),
    "blender": (3, 6, 1),
    "location": "View 3D > Sidebar > FastTools",
    "description": "Move collection by active object to selected collection from list",
    "warning": "",
    "wiki_url": "",
    "tracker_url": "",
    "category": "Object"
}

import bpy
from bpy.types import Panel
from bpy.app.handlers import persistent

# Dictionary to store the mapping between collection names and collections
collection_map = {}
dynamic_menus = {}
_tree_signature = None

# Function to build the collection_map dictionary
def build_collection_map(collection):
    if collection.name in collection_map:
        return
    collection_map[collection.name] = collection
    for child_collection in collection.children:
        build_collection_map(child_collection)

# Function to find a collection by name
def find_collection(name):
    return collection_map.get(name)

# Function to recursively generate submenus for all child collections
def generate_child_menus(collection):
    for child_collection in collection.children:
        if child_collection.children:
            class_name = f"CHILD_MT_{generate_class_name(child_collection.name)}"
            if class_name in dynamic_menus:
                continue
            child_menu_class = type(
                class_name,
                (MYADDON_MT_ChildMenu,),
                {
                    "bl_label": child_collection.name,
                    "bl_idname": class_name,
                    "collection_name": child_collection.name
                }
            )
            bpy.utils.register_class(child_menu_class)
            dynamic_menus[class_name] = child_menu_class
            generate_child_menus(child_collection)

# Function to generate a safe class name
def generate_class_name(name):
    # Session-local IDs avoid collisions for names such as "C-1" and "C 1".
    return f"FMC_{bpy.data.collections[name].as_pointer():x}"

# Function to compare conditions and create menu items
def compareConditions(layout, obj, ccol, attr):
    if not (obj and obj.name in ccol.objects):
        if ccol.children:
            child_menu_class = dynamic_menus.get(attr)
            if child_menu_class is not None:
                layout.menu(child_menu_class.bl_idname, text=ccol.name)
        else:
            op = layout.operator("object.move_to_collection_operator", text=ccol.name)
            op.collection_name = ccol.name
    return {'FINISHED'}

# Operator class to move objects to a collection
class MoveToCollectionOperator(bpy.types.Operator):
    bl_idname = "object.move_to_collection_operator"
    bl_label = "Move the Collection"
    bl_options = {'REGISTER', 'UNDO'}
    collection_name: bpy.props.StringProperty()
    
    @classmethod
    def poll(cls, context):
        return context.active_object is not None
    
    def draw(self, context):
        layout = self.layout
        row = layout.row()
        row.label(text="Moved To")
        box = row.box()
        box.scale_x = 2
        box.scale_y = 0.5
        box.label(text=self.collection_name)
    
    def execute(self, context):
        obj = context.active_object
        collectionTarget = self.collection_name
        scene_collection = context.scene.collection
        
        if not obj or not obj.select_get() or not obj.users_collection:
            self.report({'WARNING'}, "Select an object in a collection")
            return {'CANCELLED'}
        if len(obj.users_collection) != 1:
            self.report({'WARNING'}, "Choose an object linked to only one collection")
            return {'CANCELLED'}
        col = obj.users_collection[0]
        if col == scene_collection or col not in list(scene_collection.children_recursive):
            self.report({'WARNING'}, "Select a non-root collection in this scene")
            return {'CANCELLED'}

        target = (scene_collection if collectionTarget == scene_collection.name
                  else bpy.data.collections.get(collectionTarget))
        if not target or (target != scene_collection and target not in list(scene_collection.children_recursive)):
            self.report({'WARNING'}, "Target collection is missing from this scene")
            return {'CANCELLED'}
        if target == col or target in list(col.children_recursive):
            self.report({'WARNING'}, "Cannot move a collection inside itself or a descendant")
            return {'CANCELLED'}

        parents = [parent for parent in (scene_collection, *scene_collection.children_recursive)
                   if parent.children.get(col.name) == col]
        if len(parents) != 1 or target in parents:
            self.report({'WARNING'}, "Ambiguous parent or collection already at destination")
            return {'CANCELLED'}

        # Keep the original link until the new one succeeds.
        try:
            target.children.link(col)
            try:
                parents[0].children.unlink(col)
            except RuntimeError:
                target.children.unlink(col)
                raise
        except RuntimeError as err:
            self.report({'ERROR'}, str(err))
            return {'CANCELLED'}

        initialize()
        
        return {'FINISHED'}

# Main menu class
class MYADDON_MT_MainMenu(bpy.types.Menu):
    bl_label = "Move The Collection"
    bl_idname = "VIEW3D_MT_collection_menu"

    def invoke(self, context, event):
        initialize()

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        obj = context.active_object
        
        # Check if the active object is in a child collection of the Scene Collection
        if not (obj and any(obj.name in collection.objects for collection in scene.collection.children)):
            layout.operator("object.move_to_collection_operator", text="Scene Collection").collection_name = scene.collection.name

        for collection in scene.collection.children:
            compareConditions(layout, obj, collection, f"CHILD_MT_{generate_class_name(collection.name)}")

# Submenu class
class MYADDON_MT_ChildMenu(bpy.types.Menu):
    bl_label = "My Sub-Menu"
    bl_idname = ""
    collection_name = ""

    def invoke(self, context, event):
        initialize()
        
    def draw(self, context):
        layout = self.layout
        obj = context.active_object
        
        parent_collection = find_collection(self.collection_name)

        if parent_collection:
            op = layout.operator("object.move_to_collection_operator", text=parent_collection.name)
            op.collection_name = parent_collection.name

            for child_collection in parent_collection.children:
                compareConditions(layout, obj, child_collection, f"CHILD_MT_{generate_class_name(child_collection.name)}")

# Panel class to display the Move Collection button
class OnePanel(Panel):
    bl_label = "Move The Collection"
    bl_idname = "OBJECT_PT_move_collection_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "FastTools"
    bl_context = "objectmode"

    def draw(self, context):
        layout = self.layout
        row = layout.row()
        row.operator("wm.call_menu", text="Move Collection").name = MYADDON_MT_MainMenu.bl_idname

# Handler functions
@persistent
def depsgraph_update_handler(scene):
    # Call initialize function on every depsgraph update
    initialize()

@persistent
def load_handler(dummy):
    initialize(force=True)

def clear_menus():
    global _tree_signature
    for cls in reversed(list(dynamic_menus.values())):
        bpy.utils.unregister_class(cls)
    dynamic_menus.clear()
    collection_map.clear()
    _tree_signature = None

def initialize(force=False):
    global _tree_signature
    scene = bpy.context.scene
    if not scene:
        return
    root = scene.collection
    signature = tuple((c.as_pointer(), c.name, tuple(child.as_pointer() for child in c.children))
                      for c in (root, *root.children_recursive))
    if not force and signature == _tree_signature:
        return
    clear_menus()
    build_collection_map(root)
    generate_child_menus(root)
    _tree_signature = signature

# Register and unregister functions
classes = [
    OnePanel,
    MYADDON_MT_MainMenu,
    MoveToCollectionOperator
]

def register():
    for cl in classes:
        bpy.utils.register_class(cl)
    # Blender restricts scene access while registering an extension.
    bpy.app.timers.register(initialize)
    for handlers, callback in ((bpy.app.handlers.load_post, load_handler),
                               (bpy.app.handlers.depsgraph_update_post, depsgraph_update_handler)):
        if callback not in handlers:
            handlers.append(callback)

def unregister():
    if bpy.app.timers.is_registered(initialize):
        bpy.app.timers.unregister(initialize)
    for handlers, callback in ((bpy.app.handlers.load_post, load_handler),
                               (bpy.app.handlers.depsgraph_update_post, depsgraph_update_handler)):
        if callback in handlers:
            handlers.remove(callback)
    clear_menus()
    for cl in reversed(classes):
        bpy.utils.unregister_class(cl)

if __name__ == "__main__":
    register()
