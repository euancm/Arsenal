Swapping default weapon parts (stock, handguard, barrel)
3 Dec 2026 · @Someone
How it works
You never remove the old part yourself. A gun holds one part per attachment slot, so fitting a part takes off whatever already sits in that slot. Give the default part and all its replacements the same slot and the same attach type, and the game does the swap:
• Default part: preinstalled on the gun and hidden in the inventory.
• Fitting a replacement: the default comes off. It does not turn into an inventory item.
• Taking the replacement off: the game puts the slot's default back by itself.
This is how the SA58 (PP_weapon_core) swaps its barrels, handguards and stocks. It was tested in play mode for upgrade swaps and for parts fitted from the inventory.
How the SA58 does it
The setup is spread over three cfg files. Paths are under the kit's Stalker2/Mods/ folder.
File
What it holds
PP_weapon_framework/Content/GameLite/ModGameData/PP_weapon_framework/ItemPrototypes.cfg
One template per part family, with its attach type and slot: PPWF_Barrel 200, PPWF_Handguard 205, PPWF_Stock 210
PP_weapon_core/Content/GameLite/ModGameData/PP_weapon_core/ItemPrototypes.cfg
The 14 SA58 parts (7 handguards, 3 barrels, 4 stocks). Each one inherits its family template.
PP_weapon_core/Content/GameLite/GameData/WeaponData/WeaponGeneralSetupPrototypes/WeaponGeneralSetupPrototypes_PPWC_sa58.cfg
The gun: one CompatibleAttachments row per part, and the preinstalled defaults (533 barrel, Default handguard, SOLID stock)
The SA58 hands out its replacement parts through upgrade tiles (AttachPrototypeSIDs in ModGameData/PP_weapon_core/UpgradePrototypes.cfg). Parts the player carries and fits from the inventory need no upgrade.
Recipe for your gun
1.  Split the mesh. The main gun mesh must not contain the stock, handguard or barrel. Export each part as its own static mesh in the gun's body space, so it lands in place on a bone. The SA58 puts every part on jnt_offset.
2.  Pick a family per kind of part. Stock, handguard and barrel each get their own slot and their own attach type. The default and every replacement of that kind share them. The easiest way is to depend on PP_weapon_framework and inherit PPWF_Stock / PPWF_Handguard / PPWF_Barrel. The setup, including the .uplugin dependency, is in PP_weapon_framework/ATTACH_FAMILIES.md.
3.  Define the parts in your mod's Content/GameLite/ModGameData/<YourMod>/ItemPrototypes.cfg, defaults and replacements alike.
    ◦ Defaults: bPermanent = true, as on the SA58.
    ◦ Replacements the player carries and fits: bPermanent = false, an inventory Icon, and FittingWeaponsSIDs naming your gun. Without FittingWeaponsSIDs the tooltip logs "No fitting weapons are set".
    ◦ MeshPrototypeSID names an entry in your MeshPrototypes cfg, which points at the static mesh.
4.  Set up the gun in its WeaponGeneralSetupPrototypes node:
    ◦ one CompatibleAttachments row per part, the defaults included, with Socket and WeaponSpecificIcon;
    ◦ the three defaults in PreinstalledAttachmentsItemPrototypeSIDs, one per slot, each with bHiddenInInventory = true.
5.  Add a first-person attach animation entry for every replacement part (see below).
6.  Test in play mode: fit a part from the inventory and in hand, take it off, fit another one, then drop the gun.
If you'd rather not depend on the framework, pick your own numbers: attach type 14–199 and slot 10–199. 200–255 belong to the framework, and the numbers must not clash with another mod's.
Cfg examples
The examples use a stock; the handguard and barrel work the same way with their own templates. Swap the MyGun_ names and paths for yours.
Parts, in Content/GameLite/ModGameData/<YourMod>/ItemPrototypes.cfg:
MyGun_Stock_Default : struct.begin {refurl=@PP_weapon_framework/ItemPrototypes.cfg;refkey=PPWF_Stock}
   SID = MyGun_Stock_Default
   MeshPrototypeSID = MyGun_Stock_Default
   InventoryActionTime = 5.5
   bPermanent = true
   Weight = 0.1
struct.end
MyGun_Stock_Folding : struct.begin {refurl=@PP_weapon_framework/ItemPrototypes.cfg;refkey=PPWF_Stock}
   SID = MyGun_Stock_Folding
   MeshPrototypeSID = MyGun_Stock_Folding
   bPermanent = false
   Icon = Texture2D'/YourMod/.../T_inv_icon_mygun_stock_folding.T_inv_icon_mygun_stock_folding'
   Weight = 0.5
   Cost = 1500.0
   FittingWeaponsSIDs : struct.begin
      [0] = MyGun_ST
   struct.end
struct.end
Use the refurl form exactly as shown, in ModGameData. A bare {refkey=PPWF_Stock} does not resolve, and a refurl in a GameData patch file can crash at load.
Mesh, in your MeshPrototypes cfg (the SA58 inherits the kharod's static-mesh template):
MyGun_Stock_Folding : struct.begin {refkey=GunKharod_StaticMesh}
   SID = MyGun_Stock_Folding
   MeshPath = StaticMesh'/YourMod/.../SM_mygun_stock_folding.SM_mygun_stock_folding'
struct.end
Gun, inside its WeaponGeneralSetupPrototypes node:
   CompatibleAttachments : struct.begin {bskipref}
      [0] : struct.begin
         AttachPrototypeSID = MyGun_Stock_Default
         Socket = jnt_offset
         WeaponSpecificIcon = Texture2D'/YourMod/.../T_inv_w_mygun_stock_default.T_inv_w_mygun_stock_default'
      struct.end
      [1] : struct.begin
         AttachPrototypeSID = MyGun_Stock_Folding
         Socket = jnt_offset
         WeaponSpecificIcon = Texture2D'/YourMod/.../T_inv_w_mygun_stock_folding.T_inv_w_mygun_stock_folding'
      struct.end
   struct.end
   PreinstalledAttachmentsItemPrototypeSIDs : struct.begin {bskipref}
      [0] : struct.begin
         AttachSID = MyGun_Stock_Default
         bHiddenInInventory = true
      struct.end
   struct.end
• Keep the gun's other rows and its factory magazine in these lists; the example shows only the stock entries.
• Give each part exactly one CompatibleAttachments row. A second row for the same part replaces the first.
• The SA58 parts also carry HideOnAttachPrototypeIDInstalled lists naming their siblings. With one slot per family you don't need them.
First-person attach animation entries
A part fitted while the gun is in hand (drag onto the held gun, or the attach selector) is built hidden and only shown by its install animation. The game looks that animation up by part SID in the gun's first-person anim collection (PlayerFirearmAnimCollection, map attaching_by_sid).
• No entry: the part is fitted but stays invisible in first person until the gun is re-equipped.
• Entry with empty attach clips: the part shows, but the player is stuck (no aim, no selector) until a reload or the inventory interrupts. Use two real attach clips. A copy of the gun's raise pair (EquipWeapon) with an AnimNotify_AttachItem / FinishRequestedInstallAttach notify at 0.03 s on the hands clip works, and one pair serves every part.
• Detach clips can stay empty for stocks, handguards and barrels. Magazines are the exception.
• Defaults: the SA58's hidden default muzzle has no entry and comes back fine. If the player hangs after taking a part off, give that slot's default an entry too.
• A gun that isn't in hand takes the part straight away and shows it when equipped.
Where the collection comes from: the gun's <Gun>_ST_Player node in WeaponAttributesPrototypes sets AnimBlueprint, and that AnimBP's weapon_anim_collection default names the collection. A vanilla collection doesn't know your parts, so duplicate the AnimBP and its collection into your mod and point your gun at the copies, as the SA58 does (AnimBP_sa58_fp, AnimCollection_fp_sa58).
Pictures: inventory and upgrade screen
Each fitted part draws its compat row's WeaponSpecificIcon over the gun's picture. Draw it on a full canvas the size of the gun's inventory picture, with the part in place, like the gun's other layers. The vanilla canvas is 648 x 258 for 5-cell-wide guns and 908 x 258 for 6- and 7-cell-wide ones.
Inventory tile and quick-select wheel
• Layers stack in the order the parts were installed. LayerImagePriority does nothing here.
• A part whose mesh is hidden by a hide list still draws its picture, since hide lists only affect the 3D model. This is another reason the swap has to really remove the default (one slot per family).
• Each part has one picture per gun, so it can't sit in different places for different barrels. A part that should look different per barrel needs its own SID per barrel.
Upgrade screen
• LayerImagePriority (on the part) sets the order: lower values are drawn first, higher ones on top.
• A negative value draws the part under the gun body; 0 or more draws it over the body.
• Equal values come out in reverse order, so overlapping parts need different values. The SA58 uses barrels 0 and handguards 1, so the handguard is drawn over the barrel.
• A WeaponSpecificIcon path that fails to load blanks every part picture on this screen. An empty icon is fine.
Troubleshooting
Symptom
Cause
Fix
The old and the new part both show
They sit in different slots
Put the default and its replacements in the same family
Taking off one part removes another kind (a stock takes the handguard with it)
Two families share an attach type; in-hand removal goes by type
Give each family its own type and slot
A dropped gun shows only one of its parts
A dropped gun draws one part per attach type
Give each family its own type
A dropped gun shows the parts at its origin or inside the receiver
The world (drop) static mesh has no socket with the compat row's Socket name
Add static-mesh sockets with the same names to the drop mesh
A part fitted in hand stays invisible
No attaching_by_sid entry for it
Add the entry (see the animation section)
After fitting in hand the player can't aim or open the selector
The entry's attach clips are empty
Use two real attach clips
A backpack mesh appears instead of the part
MeshPrototypeSID doesn't resolve
Fix the mesh prototype SID or its MeshPath
The game crashes when the part spawns; the log says has missing child for Key
The family template didn't resolve
Use the refurl form in ModGameData and the framework dependency with "Activate": true
A part gets stuck on the gun
Slot 0 or 8
Use another slot
Aiming behaves as if a scope is fitted
A structural part is on slot 2 or 5
Use another slot
The muzzle flash stays at the default barrel's tip
The flash position comes from the gun, not the part
The SA58 moves a flash bone per barrel in its first-person AnimBP