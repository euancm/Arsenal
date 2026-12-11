# Inventory and upgrade images

Weapon import automatically creates **Scene_ArsenalInventory** for inventory/standalone
images and **Scene_ArsenalUpgrade** for upgrade images. Each has independent geometry,
lights, world and compositor so the opposite viewing directions can be lit separately.
Clicking **Render** creates missing studios for an existing project. No manual scene
setup or camera selection is required. Existing names are not overwritten; Blender adds
a numeric suffix if necessary.

The bundled template contains three artist-authored cameras, four sun lamps, sky world and compositor. It contains no weapon, player model, game textures or project scripts. Its compositor uses **ViewLayer_ArsenalInventory**. Camera transforms and settings, including the authored **Clip Start = 1.0**, lighting, colour management and compositor settings are retained; transparent film and PNG RGBA output are enabled for component images.

## Render previews

Inventory and upgrade image cards use the original compact side-by-side layout, with
standalone item images below when applicable. Each card has **Open Preview**; saving and
external editing use the Image Editor's native **Image** menu instead of duplicate buttons.
The thumbnail area uses half the original height to conserve vertical space; the
inline image is smaller too. Native thumbnail widgets retain square display space;
transparent alignment margins are not cropped to fill it. **Open Preview** opens the selected
full-resolution packed image in a separate Blender **Image Editor** window, initially fitted
to its canvas with colour and alpha displayed. Use the editor's zoom/pan controls to inspect
it, and **Home** to fit it again. Opening the preview does not replace your working editor,
save your project, write a PNG or change the packed image. Close the preview window when done.
No rerender is needed.

Transparent margins **inside** a component image remain: those pixels align its layer with
the other weapon parts. The Image Editor preserves the image's aspect ratio and displays
transparency normally; it does not tile the image or composite it over the weapon viewport.
The experimental inline texture-preview approach was withdrawn.

- **Weapon** has **Inventory image** and **Upgrade image** previews.
  Rendering either weapon image also creates any missing preinstalled magazine and
  attachment layers for that image family. Existing component artwork is kept.
  Existing images are retained, including for referenced magazines.
- Select a magazine under **Ammo & Magazines** for its corresponding component-layer previews.
- **Reference Existing Magazine** requires inventory and upgrade layers aligned to this
  weapon. Select its **Preview Full Mesh** and render them, or select existing images.
  Export All blocks until both are present. This does not copy the magazine's meshes or
  replace its owning item's standalone icon. Existing saved layers are used automatically.
- A magazine without **Preinstalled** also has a **Standalone inventory image** preview.
- Custom attachments under **Attachments & Upgrades > Attachments > Visual Setup > Images**
  have component-layer and standalone previews too. **Technician-installed Only** entries have
  weapon layers only; their saved standalone images are retained but ignored by preflight/export.
  Custom iron sights render both meshes together.
- **Reference Existing** attachments (for example a game scope) have **Inventory image** and
  **Upgrade image** previews, because those layers show the item on this weapon. They have no
  standalone preview: the attachment's own icon still comes from the game. Without an inventory
  layer, the compatible-attachment entry has an empty `WeaponSpecificIcon` and export warns.
  No replacement attachment meshes or textures are exported unless **Override Mesh for
  This Weapon** is enabled; the standalone icon still comes from the existing item.
- **Render All Attachment Images** (in **Visual Setup > Images**) renders the **Inventory image**
  and **Upgrade image** of every listed attachment, custom or referenced, in one go, replacing
  their current images. Attachments without a mesh in the weapon scene are skipped with a
  warning. Standalone images and stock silencer/laser layers are not included; render those
  individually. Cancelling a render stops the batch but keeps the images already rendered.
- Enabled stock silencers/lasers have preview layers under **Advanced Editing > Built-in Attachment Layers**.
  Select a **Preview Mesh** and render their inventory/upgrade layers with the same cameras
  as the weapon, or use **Select Image** for already aligned artwork. This mesh is used
  only for the preview; it does not change the attachment's SID, in-game mesh or behavior.
  Use the mesh corresponding to the mounted stock model, not an unrelated donor accessory.
  Stock attachment standalone icons continue to come from the game.
- **Render** replaces that preview; **X** clears it. Rendered images and thumbnails are packed into the blend. Save the blend normally to retain them; rendering does not save your project.
- **Select Image** uses an existing image from your computer instead of rendering. It creates an independent RGBA copy, resizes it to this preview's canvas size and packs it with a thumbnail. The original file and other Blender image users are not changed. Selected images use the same export and CFG references as rendered images. A failed selection keeps the previous preview.
- In **Open Preview**, use **Image > Save a Copy...** to export the full-resolution image
  while retaining the packed original's path. Choose **PNG** and **RGBA** to preserve
  transparency. Save copies outside the add-on checkout.
- **Image > Edit Externally** uses the application configured in **Preferences > File
  Paths > Applications > Image Editor**. For a packed/generated render without a file
  path, use **Image > Save As...** first to give it a disk path; unlike **Save a Copy**,
  this changes the image's path. Alternatively, save a copy and open that PNG directly in
  Photoshop or another application. Bring external edits back through **Select Image**
  on the same preview; Arsenal does not automatically reload them. The same workflow
  applies to custom technician upgrade illustrations.

The weapon images contain the body without magazines or optional accessory meshes. Magazine layer images contain the selected full magazine, with the weapon body rendered as a **holdout**: portions behind the weapon become transparent instead of showing through it. Custom accessory layers also use the preinstalled full magazine as a holdout. Coexisting preinstalled attachments occlude component layers too, so a barrel and handguard follow actual camera-space depth rather than an arbitrary layer order. Parts replaced by the selected attachment or its active installation upgrade, and defaults of the same attachment type, are excluded from its holdouts. This only changes temporary snapshot material slots, not the weapon's materials. Standalone images omit the holdouts so the complete attachment is visible. Empty magazines, ammunition, character meshes and control shapes are not rendered.

**Preinstalled parts are separate layers too.** Generated preinstalled entries no longer
mark these layers hidden in inventory, and the render-scene assembly shows the preinstalled
parts rather than every optional variant. The base image still excludes replaceable parts:
do not paint their silhouettes permanently into it. Render the weapon to create missing
default layers, render each replacement, then configure the native part-hiding relationships
under **Replaces / Hides**. Existing default layers are not refreshed by rendering the body;
render those separately after changing their geometry or camera framing. **Render All
Attachment Images** refreshes attachment layers, but not magazines. Export All reuses
the saved images and does not render them. After updating the holdout behaviour, refresh
both attachment image families with **Render All Attachment Images**, and re-render magazine
layers too; rendering the body alone preserves existing component artwork.
These are static 2D layers, not a runtime depth buffer: changed replacement silhouettes can
still need artwork review where a formerly occluding part is absent.
An earlier Viper test reported default-part overlap and retained handguard layers after
cross-type replacements. The user now reports the 3D mesh-visibility issue appears fixed;
the separate image-layer issue remains open. The holdout fix addresses render occlusion,
not whether the game removes an installed part's icon. Export now adds generated, image-less
framework slot parts to such upgrades so the native slot swap removes the replaced default's
layer; see [Replacement behaviour](cfg_export.md#replacement-behaviour). This awaits
in-game confirmation.

Weapon and component **Inventory image** canvases use the size of the bundled template for
the weapon type:

| Weapon type | Inventory canvas |
|---|---|
| Pistol | 258 x 128 |
| Assault rifle, SMG, shotgun | 648 x 258 |
| Sniper rifle, DMR, Gauss | 908 x 258 |

Templates without a guide (PKP, RPG-7) keep the donor preset's size. Upgrade-screen layers
are **1940 x 800**. "Upgrade image" means the large weapon/component layer, not a small
upgrade-module close-up. The weapon CFG still inherits the donor's inventory grid, so an SMG
or sniper canvas can be wider than the donor's slot; check the composed icon in game.

**Standalone inventory image** canvases follow the item's inventory grid, using the game's
icon spans: 1 cell = **128**, 2 cells = **262**, 3 cells = **388** pixels. Magazines and
1 x 1 attachments are **128 x 128**; a 2 x 1 silencer is **262 x 128**. A custom attachment
uses the grid of its **Base Attachment SID**.

Export rejects images with an obsolete size. After updating the add-on, re-render or reselect
the affected images (in particular magazine and attachment standalone images, which used to be
258 x 128), then **Export All**, run the fresh ZoneKit importer and repackage.

## Adjust the setup

The default setup is automatic and its studio lighting is initialized once, on first
weapon import. New lights are oriented relative to each studio's viewing camera, not the
weapon's rest orientation. Later renders and geometry refreshes preserve your lighting,
world and compositor edits. Select **Scene_ArsenalInventory** or **Scene_ArsenalUpgrade**
with Blender's normal scene selector to edit that studio. Use the same selector to return
to your weapon scene.

- **Camera_ArsenalInventory_Standard** is shared unchanged by the weapon body and every attachment **Inventory image** layer.
- **Camera_ArsenalInventory_Upgrade** in **Scene_ArsenalUpgrade** is shared unchanged
  by all large **Upgrade image** layers.
- **Camera_ArsenalInventory_MagazineStandalone** renders every **Standalone inventory image**,
  for magazines and all custom attachments. Before each standalone render it is moved (and,
  for an orthographic camera, scaled) so that the item is centred and fills most of the canvas.
  Its rotation, lens and clipping are kept, so set its viewing angle once and every standalone
  icon follows it. The fitted position remains after rendering.

The Standard and Upgrade cameras show a translucent template guide as a camera background:
a silhouette traced from a game icon of the same weapon type (`<type>_inventory.png` /
`<type>_upgrade.png`). Look through the camera to line the weapon up with it. Guides are only
visible in the viewport; they are not rendered. They follow the weapon template: the guide is
replaced when the template changes. A camera that already has your own background image is left
alone, and the add-on guide is removed from it.

The Standard and Upgrade cameras are not reframed automatically. New scenes retain the template's exact positions, angles, lens and clipping settings, and initially show the preinstalled magazine and attachment previews.

The add-on assigns the three cameras internally; there are no camera-selection inputs. Existing A/B preview scenes migrate on their next render: the new named cameras are loaded from the clean template unless already present in that scene. Existing cameras with these new names keep their edits. Former camera objects, lighting and compositor edits are left untouched. The new assignments replace the A/B assignments; re-render old previews to use the updated cameras. Subsequent renders preserve camera edits.

Existing single-studio projects keep their inventory studio and all its lighting edits.
The new upgrade studio copies the previous Upgrade camera's settings/framing, but starts
with independent default lighting. The old studio's unused Upgrade camera remains saved.
For new default inventory lighting in an existing project, remove only that project's
inventory render scene with Blender's scene selector, then render again to recreate it.
Do not delete the weapon source scene. Re-render all layers in a family after lighting
or camera changes; existing packed images are not automatically replaced.

Every render automatically refreshes independent mesh copies from the edited weapon,
without changing your animation, rig pose, frame, visibility or production render settings.
All rendered layers always use the first retargeted idle frame with the weapon root fixed,
matching world-model assembly; the production rest pose is unchanged.
**Render Geometry from Idle** is no longer a checkbox, and an old saved unchecked value
does not disable idle rendering. Import can create an initial rest preview before an
authored idle is available. Retargeting refreshes both studios to idle; creating a studio
after idle exists also uses idle immediately. Actual image rendering requires a valid
retargeted idle action.
Materials remain shared so material edits
are reflected in the previews. Geometry refresh does not reset cameras, lights or compositor edits.

Inventory and upgrade layers must stay aligned. To change their framing, move the Standard or Upgrade camera, never for a single layer, and re-render every image in that family. Custom iron sights frame front and rear sights together in their standalone image, so the two parts can end up at opposite edges.

Previews are snapshots, not live renders. Re-render after editing geometry, materials, cameras or lighting. Rendering is synchronous and may take time; Blender's render cancellation reports a failure without replacing the existing preview.

When using external images for weapon/component layers, align their contents before selecting
them so the inventory and upgrade layers still compose correctly. Automatic resizing does not
align the artwork or remove an opaque background.

## Export to ZoneKit

**Export All** writes the rendered images as RGBA PNGs under `UI/Arsenal/<WeaponID>/` in the output folder. It adds only currently assigned images to the generated import manifest; clearing a preview stops referencing it even if an old PNG remains on disk. Images with obsolete dimensions block Export All in preflight before animation export starts. Export does not render automatically. Referenced existing magazines do not require their own rendered meshes or images.

Run the freshly generated import script in ZoneKit. Images are imported into the mod's own content mount at `/<Mod>/UI/Arsenal/<WeaponID>/`, with UI compression, sRGB, no mipmaps and no virtual-texture streaming. Re-running the importer replaces these generated image assets. No shared base-game textures are modified.

The generated weapon CFG uses the body inventory image as `Icon`. Each compatible magazine/custom accessory uses its inventory layer as `WeaponSpecificIcon`, with zero X/Y offsets because the full canvases align. Purchasable attachments use their standalone image as `Icon`. Referenced (**Reference Existing**) attachments also use this weapon's inventory layer as `WeaponSpecificIcon`, while their `Icon` stays the game's. Missing previews retain the existing donor image behaviour for weapons/magazines; a custom or referenced accessory without a layer has an empty weapon-specific icon. Render the complete set before packaging.

Assigned stock attachment layers also use mod-owned `WeaponSpecificIcon` textures and zero
offsets. Without a stock layer, the legacy donor overlay and offsets are retained; export
warns when this is combined with a custom weapon body image. In particular, the stock
silencer fallback uses Integral artwork, which is not aligned to a custom pistol canvas
and can alter the bounds/scale of the entire composed inventory icon. Render the stock
layer to avoid mixing these layouts. Custom attachments of the same kind take precedence;
disabled/replaced stock layers are not exported. Clear a stock preview with **X** to stop
exporting it. Re-render all layers after camera edits, regenerate the import script with
**Export All**, import in ZoneKit and repackage before checking the composed icon in game.

Large upgrade layers are exported and imported as UI textures too, using the game's paired
texture naming: `T_inv_w_<WeaponID>_<component>` for inventory and the same name with `_upgrade`
appended for the large layer. Standalone icons use `T_inv_icon_<WeaponID>_<component>`.
Inventory/upgrade composition has been confirmed in earlier weapon tests and the latest
Viper report, including its default/replacement layers. New lighting and the separated
studios still need artist/gameplay review after re-rendering.
These layers are not the small
`UpgradePrototypes.Image` module illustrations. The importer does not edit a shared upgrade-screen
widget or the shared `DT_UpgradesSettings` asset.

PDA statistics images and upgrade-module close-ups are not generated here.
