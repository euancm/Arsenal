"""Weapon settings and the CFG files STALKER 2 needs for a working weapon mod.

The base files use the game's Content/GameLite/ModGameData layout in the export folder:
ItemPrototypes (weapon, attachments), MeshPrototypes, and the WeaponData general setup, player
settings and player attributes. Custom trees add UpgradePrototypes and EffectPrototypes.
Everything the add-on already knows (weapon name, mesh names,
bone sockets, mod name, folders) is filled in automatically; the rest comes from the panel.
"""
import json
import os
import re
from types import SimpleNamespace

import bpy

from . import export_animation as animation_export
from . import export_static_mesh as static_mesh
from .weapon_presets import PRESETS
from .notifications import report
from . import weapon_upgrades
from . import weapon_distribution
from . import distribution_compose
from . import upgrade_editor

PISTOL = PRESETS['TemplatePistol']
SAFE_ID = re.compile(r'^[A-Za-z0-9_]+$')
# Longer than any base-game FittingWeaponsSIDs list (EN_GoloScope_1 has 12 entries).
FITTING_WEAPONS_OVERWRITE = 32
GAME_ICONS = '/Game/GameLite/FPS_Game/UIRemaster/UITextures/Inventory/WeaponAndAttachments'
SETUP_TEMPLATES = tuple(
    (key, preset['label'], f'Use the models, animations and settings of {preset["base_weapon"]}',
     preset['enum_id'])
    for key, preset in sorted(PRESETS.items(), key=lambda row: row[1]['label'].casefold()))
# Settings that follow the template; everything else in PRESETS is written to the files as-is.
PRESET_PROPERTIES = tuple(key for key, value in PISTOL.items()
                          if isinstance(value, (int, float, str)) and key not in (
                              'recoil_pattern', 'recoil_blend', 'camera_shake', 'aim_loop_start',
                              'hip_loop_start', 'label', 'enum_id', 'category', 'animation', 'mesh',
                              'general_ref', 'settings_ref', 'slot')) + ('fire_modes',)
FIRE_MODES = (
    ('SemiAutomatic', 'Semi-automatic', 'One shot per trigger pull', 1),
    ('Queue', 'Burst', 'A fixed number of shots per trigger pull', 2),
    ('Automatic', 'Automatic', 'Keep firing while the trigger is held', 4),
)
FIRING_SOUND_DONORS = (
    ('TEMPLATE', 'Follow Weapon Template', 'Keep the template firing sounds'),
    ('APB', 'APB (automatic pistol)', 'Complete APB one-shot, loop, break and weapon sound switch'),
    ('UDP', 'UDP (single-shot pistol)', 'UDP one-shot only; does not support sustained automatic audio'),
    ('Viper', 'Viper (SMG)', 'Complete Viper firing sound set'),
    ('AK74', 'AK-74 (rifle)', 'Complete AK-74 firing sound set'),
)
FIRING_AUDIO_FIELDS = ('FireEventOneShot', 'FireEventLoop', 'FireEventBreak', 'WeaponTypeSoundSwitch')


def firing_audio(cfg):
    """Matched firing events/switch, independent of stats and non-firing audio."""
    donor = cfg.firing_sound_donor
    if donor == 'TEMPLATE':
        return [line for line in PRESETS[cfg.setup_template]['audio']
                if line.split(' = ', 1)[0] in FIRING_AUDIO_FIELDS]
    folders = {'APB': 'HG/APB', 'UDP': 'HG/UDP', 'Viper': 'SMG/Viper', 'AK74': 'AR/AK74'}
    root = '/Game/_STALKER2/Audio/WwiseAudio'
    lines = []
    for field, suffix in (('FireEventOneShot', 'Oneshot'), ('FireEventLoop', 'Loop'), ('FireEventBreak', 'Break')):
        path = f'{root}/Events/Weapons/{folders[donor]}/{donor}_Fire/SFX_{donor}_{suffix}'
        value = "AkAudioEvent''" if donor == 'UDP' and suffix != 'Oneshot' else (
            f"AkAudioEvent'{path}.{path.rsplit('/', 1)[-1]}'")
        lines.append(f'{field} = {value}')
    path = f'{root}/Switches/Weapons/WeaponType/WeaponType-{donor}'
    lines.append(f"WeaponTypeSoundSwitch = AkSwitchValue'{path}.WeaponType-{donor}'")
    return lines


def has_automatic_audio(cfg):
    fields = dict(line.split(' = ', 1) for line in firing_audio(cfg))
    return all(fields.get(field, "AkAudioEvent''") != "AkAudioEvent''"
               for field in ('FireEventLoop', 'FireEventBreak'))


CALIBERS = (
    ('A918', '9x18', ''), ('A919', '9x19', ''), ('A045', '.45 ACP', ''), ('A545', '5.45x39', ''),
    ('A556', '5.56x45', ''), ('A762NATO', '7.62x51 NATO', ''), ('A762Sniper', '7.62x54R', ''),
    ('A939', '9x39', ''), ('A012', '12 gauge', ''),
    ('AGA', 'Gauss', ''), ('APG7V', 'RPG-7 rocket', ''),
)
MAG_SUFFIX = re.compile(r'(?i)[_\-. ]*(full|empty)[_\-. ]*')
# Game culture code, ELocalizationLanguage member used in the mod text assets, label.
LANGUAGE_TABLE = (
    ('en', 'English', 'English'), ('uk', 'Ukrainian', 'Ukrainian'), ('de', 'German', 'German'),
    ('fr', 'French', 'French'), ('es', 'SpanishEuropean', 'Spanish (Spain)'), ('it', 'Italian', 'Italian'),
    ('pl', 'Polish', 'Polish'), ('cs', 'Czech', 'Czech'), ('tr', 'Turkish', 'Turkish'),
    ('sr', 'Serbian', 'Serbian'), ('pt-BR', 'PortugalBrazilian', 'Portuguese (Brazil)'),
    ('es-419', 'SpanishLatinoAmerican', 'Spanish (Latin America)'), ('ar', 'Arabic', 'Arabic'),
    ('zh-Hans', 'ChineseSimplified', 'Chinese (Simplified)'), ('zh-Hant', 'ChineseTraditional', 'Chinese (Traditional)'),
    ('ja', 'Japanese', 'Japanese'), ('ko', 'Korean', 'Korean'), ('ru', 'Russian', 'Russian'),
)
LANGUAGES = tuple((code, f'{code} - {label}', '') for code, _member, label in LANGUAGE_TABLE)
LANGUAGE_MEMBERS = {code: member for code, member, _label in LANGUAGE_TABLE}


def apply_preset(cfg, template=None):
    """Copy the template weapon's values into the settings."""
    preset = PRESETS[template or cfg.setup_template]
    cfg.fire_modes = preset['fire_modes']
    for key in PRESET_PROPERTIES:
        if key in preset and key != 'fire_modes':
            setattr(cfg, key, preset[key])
    cfg.recoil_recovery_delay = 0.0
    cfg.recoil_recovery_time = 0.06


def _template_changed(self, context):
    apply_preset(self)
    weapon_distribution.load_defaults(self, reset=True)
    from . import setup_panel
    setup_panel.apply_template_defaults(context.scene, self.setup_template)


def number(value):
    text = f'{value:.6g}'
    return text if any(c in text for c in '.e') else text + '.0'


class Writer:
    def __init__(self):
        self.lines = []
        self.depth = 0

    def line(self, text=''):
        self.lines.append('   ' * self.depth + text if text else '')

    def begin(self, name, ref=''):
        self.line(f'{name} : struct.begin' + (f' {ref}' if ref else ''))
        self.depth += 1

    def end(self):
        self.depth -= 1
        self.line('struct.end')

    def text(self):
        return '\n'.join(self.lines) + '\n'


class ARSENAL_CfgText(bpy.types.PropertyGroup):
    """An item's name and description in one language."""
    language: bpy.props.StringProperty()
    name: bpy.props.StringProperty()
    description: bpy.props.StringProperty()


def _current_text(cfg, create=False):
    for entry in cfg.texts:
        if entry.language == cfg.text_language:
            return entry
    if create:
        entry = cfg.texts.add()
        entry.language = cfg.text_language
        return entry
    return None


def _get_text_name(self):
    entry = _current_text(self)
    return entry.name if entry else ''


def _set_text_name(self, value):
    _current_text(self, create=True).name = value


def _get_text_description(self):
    entry = _current_text(self)
    return entry.description if entry else ''


def _set_text_description(self, value):
    _current_text(self, create=True).description = value


class ARSENAL_CfgMagazine(bpy.types.PropertyGroup):
    use_existing: bpy.props.BoolProperty(
        name='Reference Existing Magazine',
        description='Make this weapon compatible with a magazine already defined by the game or another mod; '
                    'do not create a new magazine item or export its meshes or text')
    weapon_image_layers: bpy.props.BoolProperty(
        name='Legacy Image Layers Setting',
        description='Retained for saved projects; referenced magazines always use weapon-specific layers')
    existing_sid: bpy.props.StringProperty(name='Existing Magazine SID')
    extra_weapon_sids: bpy.props.StringProperty(
        name='Extra Weapon SIDs',
        description='Comma-separated weapon item SIDs this magazine also fits; '
                    'the current weapon is included automatically')
    socket: bpy.props.StringProperty(
        name='Socket', default='jnt_magazine',
        description='Game bone or socket on this weapon where the existing magazine attaches')
    texts: bpy.props.CollectionProperty(type=ARSENAL_CfgText)
    text_language: bpy.props.EnumProperty(name='Language', items=LANGUAGES, default='en')
    text_name: bpy.props.StringProperty(name='Display Name', get=_get_text_name, set=_set_text_name)
    text_description: bpy.props.StringProperty(
        name='Description', get=_get_text_description, set=_set_text_description)
    localization_sid: bpy.props.StringProperty(name='Text Key Override')
    inventory_image: bpy.props.PointerProperty(type=bpy.types.Image)
    upgrade_image: bpy.props.PointerProperty(type=bpy.types.Image)
    standalone_image: bpy.props.PointerProperty(type=bpy.types.Image)
    standalone_camera: bpy.props.PointerProperty(type=bpy.types.Object)
    name: bpy.props.StringProperty(name='ID', default='Default',
                                   description='Used in the IDs: Gun<ID>_Mag<Name>')
    full_object: bpy.props.PointerProperty(name='Full Mesh', type=bpy.types.Object,
                                           description='Mesh object shown while the magazine has rounds',
                                           poll=lambda self, obj: obj.type == 'MESH')
    empty_object: bpy.props.PointerProperty(name='Empty Mesh', type=bpy.types.Object,
                                            description='Mesh object shown when the magazine is empty',
                                            poll=lambda self, obj: obj.type == 'MESH')
    capacity: bpy.props.IntProperty(name='Capacity', default=15, min=1,
                                    description='Rounds this magazine holds (MaxAmmo)')
    preinstalled: bpy.props.BoolProperty(
        name='Preinstalled', default=True,
        description='Comes with the weapon (free, hidden in the inventory). Otherwise it is a '
                    'purchasable extra magazine')
    cost: bpy.props.FloatProperty(name='Cost', description='Price of this extra magazine', default=2500.0, min=0.0)
    weight: bpy.props.FloatProperty(name='Weight', description='Weight of this extra magazine in kg',
                                    default=0.1, min=0.0)
    tactical_reload: bpy.props.FloatProperty(
        name='Tactical Reload Time x', default=1.0, min=0.0,
        description='Multiplier on the reload time when rounds remain in the chamber. Below 1 is faster')
    full_reload: bpy.props.FloatProperty(
        name='Full Reload Time x', default=1.0, min=0.0,
        description='Multiplier on the reload time from an empty weapon. Below 1 is faster')


ATTACHMENT_KINDS = (
    ('silencer', 'Silencer', 'Silencer', 0),
    ('laser', 'Laser', 'Lasersight', 1),
    ('scope', 'Scope', 'Scope', 2),
    ('grenade_launcher', 'Grenade Launcher', 'GrenadeLauncher', 3),
    ('iron_sight', 'Iron Sights', 'IronSight', 4),
    ('grip', 'Grip', 'Grip', 5),
    ('muzzle', 'Muzzle', 'Muzzle', 6),
    ('plank_scope', 'Scope Rail', 'PlankScope', 7),
    ('shotgun', 'Underbarrel Shotgun', 'Shotgun', 8),
    ('flashlight', 'Weapon Flashlight', 'WeaponFlashlight', 9),
    ('magazine', 'Magazine', 'Magazine', 10),
    ('barrel', 'Barrel', 'Barrel', 11),
    ('internal', 'Internal', 'Internal', 12),
    ('handguard', 'Handguard', 'Handguard', 13),
    ('stock', 'Stock', 'Stock', 14),
)

MESH_OVERRIDE_KINDS = frozenset(('scope', 'silencer', 'laser', 'grip', 'muzzle',
                                 'plank_scope', 'flashlight'))


def _attachment_kind_changed(self, context):
    if self.socket in ('SilencerMuzzleSocket', 'LaserSocket'):
        self.socket = {'silencer': 'SilencerMuzzleSocket', 'laser': 'LaserSocket'}.get(self.kind, '')


class ARSENAL_CfgAttachment(bpy.types.PropertyGroup):
    reference_id: bpy.props.StringProperty(options={'HIDDEN'})
    allow_external: bpy.props.BoolProperty(
        name='Allow External Behaviour SID',
        description='Advanced: the behaviour donor is supplied by another mod or is not in the verified catalogue')
    name: bpy.props.StringProperty(name='ID', default='Silencer')
    kind: bpy.props.EnumProperty(
        name='Type', items=[(key, label, '', value) for key, label, _game, value in ATTACHMENT_KINDS],
        update=_attachment_kind_changed)
    use_existing: bpy.props.BoolProperty(
        name='Reference Existing',
        description='Use an attachment defined by the game or another mod. Export compatibility only, '
                    'without copying its meshes, textures, behaviour or text', default=False)
    override_mesh: bpy.props.BoolProperty(
        name='Override Mesh for This Weapon',
        description='Export this mesh for this weapon while retaining the existing attachment item and behaviour',
        default=False)
    existing_sid: bpy.props.StringProperty(name='Existing Attachment SID')
    template_sid: bpy.props.StringProperty(
        name='Base Attachment SID', description='Existing attachment whose behaviour this custom item inherits')
    preinstalled: bpy.props.BoolProperty(name='Preinstalled', default=False)
    technician_only: bpy.props.BoolProperty(
        name='Technician-installed Only', default=False,
        description='Permanent part installed by upgrades; not a separate trader item or quick-menu attachment')
    hide_default_mesh: bpy.props.StringProperty(
        name='Replace / Hide Default Part',
        description='Comma-separated project parts hidden when this attachment is installed; use Select Parts')
    donor_properties: bpy.props.StringProperty(options={'HIDDEN'})
    mesh_object: bpy.props.PointerProperty(
        name='Mesh', type=bpy.types.Object, poll=lambda self, obj: obj.type == 'MESH')
    front_object: bpy.props.PointerProperty(
        name='Front Sight Mesh', type=bpy.types.Object, poll=lambda self, obj: obj.type == 'MESH')
    front_socket: bpy.props.StringProperty(name='Front Sight Socket', default='IronSightFront')
    socket: bpy.props.StringProperty(
        name='Socket', default='SilencerMuzzleSocket', search=upgrade_editor.socket_search)
    cost: bpy.props.FloatProperty(name='Cost', default=2500, min=0)
    weight: bpy.props.FloatProperty(name='Weight', default=0.1, min=0)
    texts: bpy.props.CollectionProperty(type=ARSENAL_CfgText)
    text_language: bpy.props.EnumProperty(name='Language', items=LANGUAGES, default='en')
    text_name: bpy.props.StringProperty(name='Display Name', get=_get_text_name, set=_set_text_name)
    text_description: bpy.props.StringProperty(
        name='Description', get=_get_text_description, set=_set_text_description)
    localization_sid: bpy.props.StringProperty(name='Text Key Override')
    inventory_image: bpy.props.PointerProperty(type=bpy.types.Image)
    upgrade_image: bpy.props.PointerProperty(type=bpy.types.Image)
    standalone_image: bpy.props.PointerProperty(type=bpy.types.Image)
    reticle_image: bpy.props.PointerProperty(
        name='Reticle Image', type=bpy.types.Image,
        description='Custom scope reticle. Bright or opaque pixels form the mark; it is scaled to 256 x 256, '
                    'centred like the image, and tinted by the game material')
    # Defaults are EN_GoloScope_1's mark material values; colours are linear, as in the game.
    reticle_custom_colours: bpy.props.BoolProperty(
        name='Custom Reticle Colours',
        description="Override the reticle's colour and brightness. Off keeps the values of the game scope "
                    'this one is based on')
    reticle_colour: bpy.props.FloatVectorProperty(
        name='Reticle Colour', subtype='COLOR', size=3, min=0.0, soft_max=1.0,
        default=(1.0, 0.036458, 0.036458), description='Colour of the sharp reticle (SightColor)')
    reticle_colour_intensity: bpy.props.FloatProperty(
        name='Intensity', min=0.0, soft_max=10.0, default=1.0,
        description='Reticle colour intensity (SightColor alpha)')
    reticle_glow_colour: bpy.props.FloatVectorProperty(
        name='Glow Colour', subtype='COLOR', size=3, min=0.0, soft_max=1.0,
        default=(0.333, 0.30525, 0.30525), description='Colour of the soft halo around the reticle (SighAddColor)')
    reticle_glow_intensity: bpy.props.FloatProperty(
        name='Intensity', min=0.0, soft_max=10.0, default=0.436,
        description='Glow intensity (SighAddColor alpha)')
    reticle_brightness: bpy.props.FloatProperty(
        name='Brightness', min=0.0, soft_max=20.0, default=5.0,
        description='Overall reticle brightness (SightBrightnes)')
    reticle_nvg_brightness: bpy.props.FloatProperty(
        name='Night Vision Brightness', min=0.0, soft_max=20.0, default=3.0,
        description='Reticle brightness while night vision is on (NVGSightBrightnes)')


class ARSENAL_CfgUpgradeEffect(bpy.types.PropertyGroup):
    effect_type: bpy.props.EnumProperty(
        name='Effect', items=weapon_upgrades.EFFECT_TYPE_ITEMS,
        get=weapon_upgrades.get_effect_type, set=weapon_upgrades.set_effect_type,
        description='Choose the affected stat or behaviour; numerical types use signed custom values')
    prototype: bpy.props.EnumProperty(
        name='Base Effect', items=weapon_upgrades.EFFECT_ITEMS, default='DamagePos20Effect',
        update=weapon_upgrades.effect_changed,
        description='Existing game effect to use, or inherit for a custom numerical effect')
    behaviour: bpy.props.EnumProperty(
        name='Base Behaviour', items=weapon_upgrades.behaviour_items,
        get=weapon_upgrades.get_behaviour, set=weapon_upgrades.set_behaviour,
        description='Game behaviour to inherit; lists only prototypes of the selected effect type')
    custom: bpy.props.BoolProperty(name='Custom Values', description='Export a mod-owned effect with the values below')
    percent: bpy.props.BoolProperty(name='Percentage', default=True,
                                   description='Write percentage modifiers rather than absolute values')
    value_min: bpy.props.FloatProperty(name='Minimum', default=20,
                                       description='Signed game modifier; negative reduces the affected stat')
    value_max: bpy.props.FloatProperty(name='Maximum', default=20,
                                       description='Use the same minimum and maximum for a fixed modifier')
    value: bpy.props.FloatProperty(
        name='Value', get=weapon_upgrades.get_effect_value, set=weapon_upgrades.set_effect_value,
        description='Signed modifier: for example -20 with Percentage reduces the stat by 20 percent')
    use_range: bpy.props.BoolProperty(
        name='Value Range', get=weapon_upgrades.get_effect_range, set=weapon_upgrades.set_effect_range,
        description='Edit separate minimum and maximum modifiers instead of a fixed value')
    advanced: bpy.props.BoolProperty(
        name='Advanced: Base Effect',
        description='Choose the exact game prototype to inherit; changing it resets the displayed values to its defaults')
    beneficial: bpy.props.EnumProperty(
        name='Benefit', items=[(v, v, '') for v in ('None', 'Positive', 'Negative')], default='Positive',
        description='Whether the game presents this effect as a benefit or penalty')
    auto_benefit: bpy.props.BoolProperty(
        name='Automatic Benefit', default=True,
        description='Colour the effect as a benefit or penalty from its value and whether higher values of the stat are better')
    show_effect: bpy.props.BoolProperty(
        name='Show Effect in Upgrade Details', default=True,
        update=weapon_upgrades.effect_display_changed,
        description='Show this effect and its value in the technician upgrade details; does not enable or disable its gameplay effect')


class ARSENAL_CfgUpgrade(bpy.types.PropertyGroup):
    reference_id: bpy.props.StringProperty(options={'HIDDEN'})
    allow_external: bpy.props.BoolProperty(
        name='Allow External Attachment SIDs',
        description='Advanced: permit installed attachment SIDs defined outside this project and the native catalogue')
    name: bpy.props.StringProperty(name='ID', description='Unique ID within this tree; used by prerequisite lists')
    template_sid: bpy.props.StringProperty(options={'HIDDEN'})
    image: bpy.props.PointerProperty(
        type=bpy.types.Image, description='Small upgrade-module illustration; blank keeps the base upgrade image')
    texts: bpy.props.CollectionProperty(type=ARSENAL_CfgText)
    text_language: bpy.props.EnumProperty(
        name='Language', items=LANGUAGES, default='en', description='Language of the upgrade name and description below')
    text_name: bpy.props.StringProperty(
        name='Display Name', get=_get_text_name, set=_set_text_name,
        description='Upgrade name in the selected language; blank inherits the base upgrade name')
    text_description: bpy.props.StringProperty(
        name='Description', get=_get_text_description, set=_set_text_description,
        description='Upgrade tooltip in the selected language; blank inherits the base upgrade description')
    base_cost: bpy.props.FloatProperty(
        name='Cost', default=1000, min=0, description='Base technician installation cost before game discounts and modifiers')
    horizontal: bpy.props.IntProperty(
        name='Column', default=0, min=0, description='Horizontal column in this weapon part of the technician upgrade screen')
    layout_column: bpy.props.EnumProperty(
        name='Column', items=[('LEFT', '1 - Left', '', 0), ('MIDDLE', '2 - Middle', '', 1),
                              ('RIGHT', '3 - Right', '', 2)],
        get=weapon_upgrades.get_layout_column, set=weapon_upgrades.set_layout_column,
        description='Visible technician column; saved out-of-range positions need explicit repair')
    vertical: bpy.props.EnumProperty(
        name='Row', items=[('None', 'Centre (whole column)', '', 0),
                           ('Top', 'Upper', '', 1), ('Down', 'Lower', '', 2)],
        description='Vertical branch position in the technician layout; None uses the unbranched position '
                    'and must be the only node in its column')
    target_part: bpy.props.EnumProperty(
        name='Weapon Part', items=[(v, v, '') for v in ('Barrel', 'Body', 'PistolGrip', 'Stock', 'Handguard')],
        description='Section of the technician upgrade tree that contains this upgrade')
    modification: bpy.props.BoolProperty(
        name='Modification',
        description='Game IsModification classification: used by hardware/feature conversions such as rails, '
                    'lasers and canted aim. Leave off for ordinary stat upgrades; this does not create hardware or effects')
    hidden_without_item: bpy.props.BoolProperty(
        name='Hide Without Required Item',
        description='Hide this upgrade until its required item is available, rather than only showing it as locked')
    keep_restrictions: bpy.props.BoolProperty(
        name='Keep Base Global-variable Restrictions', default=True,
        description='Retain the donor blueprint/quest variable restrictions; item and skill requirements below remain editable')
    has_mesh: bpy.props.BoolProperty(
        name='Has Mesh',
        description='This upgrade changes or adds visible weapon geometry')
    separate_item: bpy.props.BoolProperty(
        name='Is Separate Item',
        description='Visual mesh is also a standalone attachment inventory item')
    replace_default_mesh: bpy.props.StringProperty(
        name='Replaces / Hides Parts',
        description='Comma-separated project parts hidden by the installed attachments; use Select Parts')
    integral_silencer: bpy.props.BoolProperty(
        name='Integral Silencer',
        description='Mark this upgrade as integrally suppressed; its installed part must use the Silencer '
                    'category and a real silencer behaviour donor to supply suppressed firing')
    required: bpy.props.StringProperty(name='Prerequisite Upgrade IDs',
                                      description='Comma-separated IDs of other upgrades in this custom tree')
    blocking: bpy.props.StringProperty(name='Mutually Exclusive Upgrade IDs',
                                      description='Cannot be installed while any listed upgrade is installed. '
                                                  'For swappable parts use Shares installation slot with instead.')
    interchangeable: bpy.props.StringProperty(name='Interchangeable Upgrade IDs',
                                              description='Occupies the same upgrade slot; installing this upgrade replaces listed IDs.')
    attachments: bpy.props.StringProperty(name='Attachment SIDs',
                                         description='Comma-separated item SIDs installed by this upgrade')
    required_items: bpy.props.StringProperty(name='Required Item SIDs',
                                            description='Comma-separated game item SIDs, for example blueprint items')
    skills: bpy.props.StringProperty(name='Required Skills', description='Comma-separated technician skill IDs')
    connection_lines: bpy.props.StringProperty(name='Connection Lines',
                                               description='Comma-separated None, Top or Down layout connectors')
    effects: bpy.props.CollectionProperty(type=ARSENAL_CfgUpgradeEffect)
    active_effect: bpy.props.IntProperty()


class ARSENAL_CfgReferenceChoice(bpy.types.PropertyGroup):
    name: bpy.props.StringProperty()
    value: bpy.props.StringProperty()
    selected: bpy.props.BoolProperty()


class ARSENAL_AttachmentWizard(bpy.types.PropertyGroup):
    step: bpy.props.IntProperty(default=0, min=0, max=4)
    display_name: bpy.props.StringProperty(name='Name')
    description: bpy.props.StringProperty(name='Description')
    category: bpy.props.EnumProperty(
        name='Category', items=[(key, label, '') for key, label in (
            ('scope', 'Scope'), ('laser', 'Laser'), ('stock', 'Stock'), ('barrel', 'Barrel'),
            ('grip', 'Grip'), ('other', 'Other'))],
        update=upgrade_editor.wizard_category_changed)
    kind: bpy.props.EnumProperty(
        name='Category', items=[(key, label, '', value) for key, label, _game, value in ATTACHMENT_KINDS
                                if key not in ('magazine', 'grenade_launcher', 'shotgun')],
        update=upgrade_editor.wizard_category_changed)
    installation: bpy.props.EnumProperty(name='Installation', items=[
        ('UPGRADE', 'Technician Upgrade', 'Create a linked upgrade that installs this permanent part'),
        ('ITEM', 'Separate Attachment', 'A purchasable attachment, using its donor gameplay behaviour'),
        ('DEFAULT', 'Fitted by Default', 'Starts fitted; no technician upgrade is created')])
    mesh_object: bpy.props.PointerProperty(
        name='Mesh', type=bpy.types.Object, poll=lambda self, obj: obj.type == 'MESH')
    socket: bpy.props.StringProperty(name='Socket', default='SocketOffset', search=upgrade_editor.socket_search)
    front_object: bpy.props.PointerProperty(
        name='Front Sight Mesh', type=bpy.types.Object, poll=lambda self, obj: obj.type == 'MESH')
    front_socket: bpy.props.StringProperty(name='Front Sight Socket', default='IronSightFront')
    template_sid: bpy.props.StringProperty(name='Behaviour Donor')
    allow_external: bpy.props.BoolProperty(name='Allow External Behaviour SID')
    cost: bpy.props.FloatProperty(name='Cost', default=1000, min=0)
    weight: bpy.props.FloatProperty(name='Weight', default=0.1, min=0)
    replacements: bpy.props.CollectionProperty(type=ARSENAL_CfgReferenceChoice)
    active_replacement: bpy.props.IntProperty()
    effects: bpy.props.CollectionProperty(type=ARSENAL_CfgUpgradeEffect)
    active_effect: bpy.props.IntProperty()
    inventory_image: bpy.props.PointerProperty(type=bpy.types.Image)
    upgrade_image: bpy.props.PointerProperty(type=bpy.types.Image)


def _get_fire_modes(self):
    # Older blends have no stored fire settings; retain their template's inherited modes.
    default = sum(value for mode, _label, _description, value in FIRE_MODES
                  if mode in PRESETS[self.setup_template]['fire_modes'])
    return (self.get('fire_modes', default) & 7) or default


def _set_fire_modes(self, value):
    self['fire_modes'] = (value & 7) or _get_fire_modes(self)
    self['default_fire_mode'] = _get_default_fire_mode(self)
    self['active_fire_mode'] = _get_active_fire_mode(self)


def _get_default_fire_mode(self):
    default = PRESETS[self.setup_template]['default_fire_mode']
    preferred = self.get('default_fire_mode', next(value for mode, _label, _description, value in FIRE_MODES
                                                 if mode == default))
    enabled = _get_fire_modes(self)
    return preferred if preferred in (1, 2, 4) and preferred & enabled else next(
        value for _mode, _label, _description, value in FIRE_MODES if value & enabled)


def _set_default_fire_mode(self, value):
    if value not in (1, 2, 4) or not value & _get_fire_modes(self):
        raise ValueError('The default fire mode must be enabled.')
    self['default_fire_mode'] = value


def _active_fire_mode_items(self, context):
    enabled = _get_fire_modes(self)
    return [item for item in FIRE_MODES if item[3] & enabled]


def _get_active_fire_mode(self):
    value = self.get('active_fire_mode', _get_default_fire_mode(self))
    return value if value in (1, 2, 4) and value & _get_fire_modes(self) else _get_default_fire_mode(self)


def _set_active_fire_mode(self, value):
    if value not in (1, 2, 4) or not value & _get_fire_modes(self):
        raise ValueError('Select an enabled fire mode.')
    self['active_fire_mode'] = value


def _fire_mode_checkbox(mode, label, description):
    def get(self):
        return mode in self.fire_modes

    def set_enabled(self, value):
        enabled = set(self.fire_modes)
        if value:
            enabled.add(mode)
        else:
            enabled.discard(mode)
        self.fire_modes = enabled

    return bpy.props.BoolProperty(name=label, description=description, get=get, set=set_enabled)


def _get_is_default_fire_mode(self):
    return _get_active_fire_mode(self) == _get_default_fire_mode(self)


def _set_is_default_fire_mode(self, value):
    if value:
        _set_default_fire_mode(self, _get_active_fire_mode(self))


class ARSENAL_CfgTrader(bpy.types.PropertyGroup):
    enabled: bpy.props.BoolProperty(name='Stocks this weapon')
    chance: bpy.props.FloatProperty(name='Stock chance %', min=0, max=100)
    min_quantity: bpy.props.IntProperty(name='Min quantity', min=0)
    max_quantity: bpy.props.IntProperty(name='Max quantity', min=0)
    min_condition: bpy.props.FloatProperty(name='Min condition %', min=0, max=100)
    max_condition: bpy.props.FloatProperty(name='Max condition %', min=0, max=100)
    sell_unloaded: bpy.props.BoolProperty(name='Sell unloaded')


class ARSENAL_CfgDistributionWeight(bpy.types.PropertyGroup):
    enabled: bpy.props.BoolProperty()
    percent: bpy.props.FloatProperty(name='%', min=0, max=100,
                                    description='Role % multiplied by rank % gives the nominal weapon share')


class ARSENAL_CfgFaction(bpy.types.PropertyGroup):
    roles: bpy.props.CollectionProperty(type=ARSENAL_CfgDistributionWeight)
    ranks: bpy.props.CollectionProperty(type=ARSENAL_CfgDistributionWeight)


def _trader_property(field, factory, default, **kwargs):
    def get(cfg):
        row = cfg.traders.get(cfg.distribution_trader)
        return getattr(row, field) if row else weapon_distribution.trader_defaults(
            cfg.setup_template, cfg.distribution_trader)[field]

    def set_value(cfg, value):
        row = weapon_distribution.selected_rule(cfg, 'traders', cfg.distribution_trader)
        setattr(row, field, value)
    return factory(get=get, set=set_value, default=default, **kwargs)


def _npc_property(collection, key, field, factory, default, **kwargs):
    def get(cfg):
        faction = cfg.npc_factions.get(cfg.distribution_faction)
        row = getattr(faction, collection).get(key) if faction else None
        if row:
            return getattr(row, field)
        values = weapon_distribution.faction_defaults(
            cfg.setup_template, cfg.distribution_faction)[collection][key]
        return values[0 if field == 'enabled' else 1]

    def set_value(cfg, value):
        faction = weapon_distribution.faction_rule(cfg)
        setattr(getattr(faction, collection)[key], field, value)
    return factory(get=get, set=set_value, default=default, **kwargs)


class ARSENAL_WeaponCfg(bpy.types.PropertyGroup):
    editor_tab: bpy.props.EnumProperty(name='Editor', items=[
        ('ATTACHMENTS', 'Attachments', 'Physical parts, meshes, images and names', 'MESH_DATA', 0),
        ('UPGRADES', 'Upgrades', 'Technician upgrades, effects and requirements', 'MODIFIER', 1),
        ('ECONOMY', 'Economy', 'Trader and NPC inventories', 'SOLO_ON', 2)])
    advanced_editing: bpy.props.BoolProperty(
        name='Advanced Editing', description='Show internal IDs, behaviour donors, tree ownership and expert restrictions')
    editor_basic: bpy.props.BoolProperty(default=True)
    editor_visual: bpy.props.BoolProperty(default=False)
    editor_images: bpy.props.BoolProperty(default=False)
    editor_gameplay: bpy.props.BoolProperty(default=False)
    editor_requirements: bpy.props.BoolProperty(default=False)
    editor_tree: bpy.props.BoolProperty(default=False)
    editor_advanced: bpy.props.BoolProperty(default=False)
    editor_stock: bpy.props.BoolProperty(default=False)
    wizard_open: bpy.props.BoolProperty(default=False, options={'HIDDEN'})
    attachment_wizard: bpy.props.PointerProperty(type=ARSENAL_AttachmentWizard)
    traders: bpy.props.CollectionProperty(type=ARSENAL_CfgTrader)
    npc_factions: bpy.props.CollectionProperty(type=ARSENAL_CfgFaction)
    stock_custom_attachments: bpy.props.BoolProperty(
        name='Stock Custom Attachments', default=True,
        description='Stock each purchasable custom magazine and attachment at enabled weapon traders '
                    "with half the weapon's effective stock chance")
    distribution_trader: bpy.props.EnumProperty(
        name='Trader', items=weapon_distribution.TRADER_ITEMS,
        default='RostokTraderSoviet_TradeItemGenerator')
    distribution_faction: bpy.props.EnumProperty(
        name='Faction', items=weapon_distribution.FACTION_ITEMS, default='Neutral')
    upgrades: bpy.props.CollectionProperty(type=ARSENAL_CfgUpgrade)
    active_upgrade: bpy.props.IntProperty()
    upgrade_template: bpy.props.StringProperty(options={'HIDDEN'})
    attachments: bpy.props.CollectionProperty(type=ARSENAL_CfgAttachment)
    active_attachment: bpy.props.IntProperty()
    inventory_image: bpy.props.PointerProperty(type=bpy.types.Image)
    upgrade_image: bpy.props.PointerProperty(type=bpy.types.Image)
    texts: bpy.props.CollectionProperty(type=ARSENAL_CfgText)
    text_language: bpy.props.EnumProperty(
        name='Language', items=LANGUAGES, default='en',
        description='Language the name and description below are typed in. Switch to enter the next one; '
                    'every language is saved in the .blend')
    text_name: bpy.props.StringProperty(
        name='Name', get=_get_text_name, set=_set_text_name,
        description='Weapon name shown in the inventory and trade screens, in the selected language')
    text_description: bpy.props.StringProperty(
        name='Description', get=_get_text_description, set=_set_text_description,
        description='Weapon description shown in the inventory, in the selected language. Type \\n for a line break')
    setup_template: bpy.props.EnumProperty(
        name='Template', items=SETUP_TEMPLATES, default='TemplatePistol', update=_template_changed,
        description='Base-game weapon to build from. Sets its models, animations, stats and inventory defaults; '
                    'only the pistol replacement workflow has been tested end to end')
    localization_sid: bpy.props.StringProperty(
        name='Text Key Override',
        description='Advanced. Normally the name and description are stored under the weapon\'s own SID '
                    '(sid_items_<SID>_name). Set this to make the game read that key instead (LocalizationSID), '
                    'for example to share the text of another weapon. Empty: the weapon\'s own SID')
    cost: bpy.props.FloatProperty(name='Cost', description='Base price in the trade screens',
                                  default=PISTOL['cost'], min=0.0)
    weight: bpy.props.FloatProperty(name='Weight', description="Weight in kg. Adds to the player's carried load",
                                    default=PISTOL['weight'], min=0.0)
    durability: bpy.props.FloatProperty(name='Durability', description='Starting condition. The weapon loses Durability Loss / Shot of this with every trigger pull', default=PISTOL['durability'], min=0.0)
    durability_per_shot: bpy.props.FloatProperty(name='Durability Loss / Shot', description='Condition lost with every trigger pull. Snipers lose it much faster (UDP 3.3, Viper 0.69, Gauss 12.5)',
                                                 default=PISTOL['durability_per_shot'], min=0.0)

    base_damage: bpy.props.FloatProperty(name='Damage', description='Raw health damage per projectile. Shotguns are high (140-160) because a shot is several pellets', default=PISTOL['base_damage'], min=0.0)
    armor_damage: bpy.props.FloatProperty(name='Armor Damage', description="Damage dealt to the target's armor durability. Most base game weapons leave this at 0", default=PISTOL['armor_damage'], min=0.0)
    armor_piercing: bpy.props.FloatProperty(name='Armor Piercing', description='How well the bullet bypasses armor. Pistols are 1.0, armor-piercing weapons are 3.0 or more', default=PISTOL['armor_piercing'], min=0.0)
    cover_piercing: bpy.props.FloatProperty(name='Cover Piercing', description='Like Armor Piercing, but for shooting through objects such as wood or thin metal', default=PISTOL['cover_piercing'], min=0.0)
    base_bleeding: bpy.props.FloatProperty(name='Bleeding', description='Intensity of the bleeding effect applied to the target', default=PISTOL['base_bleeding'], min=0.0)
    bleeding_chance: bpy.props.FloatProperty(name='Bleeding Chance %', description='Percentage chance that a hit causes bleeding', default=PISTOL['bleeding_chance'],
                                             min=0.0, max=100.0)
    effective_distance: bpy.props.FloatProperty(name='Effective Distance', description='Range where the weapon performs as intended. Written to both the min and max values, because keeping them equal avoids buggy recoil. Pistols are about 1000, snipers 5000+', default=PISTOL['effective_distance'],
                                                min=0.0)
    drop_off_distance: bpy.props.FloatProperty(name='Damage Drop-off Distance', description='Distance at which projectiles start losing damage',
                                               default=PISTOL['drop_off_distance'], min=0.0)
    min_distance_modifier: bpy.props.FloatProperty(name='Min Damage at Range', description='Damage floor at long range, as a fraction of Damage. 0.2 means never less than 20%',
                                                   default=PISTOL['min_distance_modifier'], min=0.0, max=1.0)
    projectile_drop_length: bpy.props.FloatProperty(name='Bullet Drop-off Length', description='Distance over which damage fades from full to the minimum (DistanceDropOffLength)',
                                                    default=PISTOL['projectile_drop_length'], min=0.0)
    fire_loudness: bpy.props.FloatProperty(name='Fire Loudness', description='How loud a shot is to AI detection. Suppressed weapons are about 0.1, shotguns 0.8', default=PISTOL['fire_loudness'], min=0.0)
    base_comfort: bpy.props.FloatProperty(name='Comfort', description='How much noise the player makes while moving with this weapon, used by AI detection. Pistols 0.25, rifles 0.55', default=PISTOL['base_comfort'], min=0.0)
    ui_accuracy: bpy.props.FloatProperty(name='Accuracy', description='Fills the Accuracy bar in the inventory and trade screens (0-1). Display only', default=PISTOL['ui_accuracy'], min=0.0, max=1.0)
    ui_rate_of_fire: bpy.props.FloatProperty(name='Rate of Fire', description='Fills the Rate of Fire bar in the inventory and trade screens (0-1). Display only', default=PISTOL['ui_rate_of_fire'],
                                             min=0.0, max=1.0)
    ui_handling: bpy.props.FloatProperty(name='Handling', description='Fills the Handling (ergonomics) bar in the inventory and trade screens (0-1). Display only', default=PISTOL['ui_handling'], min=0.0, max=1.0)
    ui_damage: bpy.props.FloatProperty(name='Damage', description='Fills the Damage bar in the inventory and trade screens (0-1). Display only', default=PISTOL['ui_damage'], min=0.0, max=1.0)
    ui_range: bpy.props.FloatProperty(name='Range', description='Fills the Range bar in the inventory and trade screens (0-1). Display only', default=PISTOL['ui_range'], min=0.0, max=1.0)

    max_ammo: bpy.props.IntProperty(name='Max Ammo', description="Rounds the weapon holds. Each magazine's own Capacity is set in the magazine list", default=PISTOL['max_ammo'], min=1)
    caliber: bpy.props.EnumProperty(name='Caliber', description='Ammo type the weapon accepts. Also selects the projectile used for every ammo type', items=CALIBERS, default=PISTOL['caliber'])
    fire_interval: bpy.props.FloatProperty(name='Fire Interval', default=PISTOL['fire_interval'], min=0.01,
                                           description='Seconds between shots')
    firing_sound_donor: bpy.props.EnumProperty(
        name='Firing Sound', items=FIRING_SOUND_DONORS, default='TEMPLATE',
        description='Existing game firing sound set; independent of weapon stats and animation templates')
    fire_modes: bpy.props.EnumProperty(
        name='Available Fire Modes', items=FIRE_MODES, options={'ENUM_FLAG'},
        get=_get_fire_modes, set=_set_fire_modes,
        description='Modes the player can switch between. Enable at least one')
    default_fire_mode: bpy.props.EnumProperty(
        name='Default Fire Mode', items=FIRE_MODES,
        get=_get_default_fire_mode, set=_set_default_fire_mode,
        description='Starting fire mode; must be one of the available modes')
    fire_mode_semi: _fire_mode_checkbox(*FIRE_MODES[0][:3])
    fire_mode_burst: _fire_mode_checkbox(*FIRE_MODES[1][:3])
    fire_mode_auto: _fire_mode_checkbox(*FIRE_MODES[2][:3])
    active_fire_mode: bpy.props.EnumProperty(
        name='Fire Mode', items=_active_fire_mode_items,
        get=_get_active_fire_mode, set=_set_active_fire_mode,
        description='Enabled fire mode to inspect; handling values below are shared across modes')
    is_default_fire_mode: bpy.props.BoolProperty(
        name='Default fire mode', get=_get_is_default_fire_mode, set=_set_is_default_fire_mode,
        description='Use this mode when the weapon starts; select another mode and check it to change '
                    'the default. The only default cannot be cleared')
    burst_length: bpy.props.IntProperty(
        name='Burst Length', default=PISTOL['burst_length'], min=2,
        description='Number of shots per burst (FireQueueCount)')
    recoil_radius: bpy.props.FloatProperty(name='Recoil Radius', description='Size of the recoil kick. Larger means more camera movement while firing', default=PISTOL['recoil_radius'], min=0.0)
    recoil_recovery_delay: bpy.props.FloatProperty(
        name='Recoil Recovery Delay', default=0.0, min=0.0,
        description='Seconds before camera recoil starts returning after firing '
                    '(RecoilParams RadiusNormalizationDelay)')
    recoil_recovery_time: bpy.props.FloatProperty(
        name='Recoil Recovery Time', default=0.06, min=0.0,
        description='Seconds for camera recoil to return after firing; increase for a slower recovery '
                    '(RecoilParams RadiusNormalizationInterval). Zero is immediate')
    dispersion_radius: bpy.props.FloatProperty(name='Dispersion Radius', description='Bullet spread (accuracy). Lower is better: Gauss is 83, UDP 152, sawed-off Obrez 758', default=PISTOL['dispersion_radius'],
                                               min=0.0)
    aiming_time: bpy.props.FloatProperty(name='Aiming Time', description='Seconds to raise the sights when aiming down them', default=PISTOL['aiming_time'], min=0.0)
    offset_aiming_time: bpy.props.FloatProperty(name='Offset Aiming Time', description='Seconds to switch to the offset (secondary) sight', default=PISTOL['offset_aiming_time'],
                                                min=0.0)
    lean_aiming_time: bpy.props.FloatProperty(name='Lean Aiming Time', description='Seconds to aim while leaning', default=PISTOL['lean_aiming_time'],
                                              min=0.0)
    lean_restore_time: bpy.props.FloatProperty(name='Lean Restore Time', description='Seconds to return to the normal aim after leaning', default=PISTOL['lean_restore_time'],
                                               min=0.0)
    max_jam_chance: bpy.props.FloatProperty(name='Max Jam Chance', description='Highest chance of a jam, as a percentage, reached as the weapon wears out', default=PISTOL['max_jam_chance'], min=0.0)
    jam_chance_coef: bpy.props.FloatProperty(name='Jam Chance Coefficient', description='Multiplier on how fast the jam chance grows', default=PISTOL['jam_chance_coef'],
                                             min=0.0)
    jam_time: bpy.props.FloatProperty(name='Jam Clear Time', description='Seconds the jam-clearing animation takes', default=PISTOL['jam_time'], min=0.0)
    dead_ammo_min: bpy.props.IntProperty(name='Min Ammo on NPC Corpses', description="Fewest rounds a looted NPC corpse's copy of this weapon holds", default=PISTOL['dead_ammo_min'], min=0)
    dead_ammo_max: bpy.props.IntProperty(name='Max Ammo on NPC Corpses', description="Most rounds a looted NPC corpse's copy of this weapon holds", default=PISTOL['dead_ammo_max'], min=0)

    magazines: bpy.props.CollectionProperty(type=ARSENAL_CfgMagazine)
    active_magazine: bpy.props.IntProperty()
    native_magazine_features: bpy.props.BoolProperty(
        name='Planned Magazine Features (Metadata Only)',
        default=False,
        description='Show future feature intent switches; these only record metadata and do not enable gameplay')
    native_visible_rounds: bpy.props.BoolProperty(
        name='Visible Individual Rounds',
        default=False,
        description='Optional native magazine round visibility; requires authored BulletsSockets and notifies')
    native_ammo_check: bpy.props.BoolProperty(
        name='Ammo Check Action',
        default=False,
        description='Optional native Ammo_Check/inspect authoring metadata')
    native_inspect: bpy.props.BoolProperty(
        name='Inspect Action',
        default=False,
        description='Optional native inspect montage authoring metadata')
    native_emergency_reload: bpy.props.BoolProperty(
        name='Emergency Reload',
        default=False,
        description='Optional tactical versus emergency reload authoring metadata')
    allow_silencer: bpy.props.BoolProperty(name='Allow Silencer', description="Adds the silencer slot (uses the game's EN_Silen_2 silencer)", default=False)
    allow_laser: bpy.props.BoolProperty(name='Allow Laser', description="Adds the laser sight slot (uses the game's EN_Laser_1 laser)", default=False)
    stock_silencer_images: bpy.props.PointerProperty(type=ARSENAL_CfgAttachment)
    stock_laser_images: bpy.props.PointerProperty(type=ARSENAL_CfgAttachment)
    keep_upgrades: bpy.props.BoolProperty(
        name='Use Base Weapon Upgrade Tree', default=True,
        update=weapon_upgrades.tree_changed,
        description='Use the unchanged template upgrades; uncheck to edit a mod-owned tree seeded from the template')
    replace_base_weapon: bpy.props.BoolProperty(
        name='Replace Base Weapon', default=False,
        description='Apply this project to the selected vanilla weapon SID instead of creating a new item. '
                    'Exports current stats, animations, upgrades and attachments using mod-owned assets')


for _field, _factory, _default, _label, _limits in (
    ('enabled', bpy.props.BoolProperty, False, 'Stocks this weapon', {}),
    ('chance', bpy.props.FloatProperty, 0.0, 'Stock chance %', {'min': 0, 'max': 100}),
    ('min_quantity', bpy.props.IntProperty, 0, 'Min quantity', {'min': 0}),
    ('max_quantity', bpy.props.IntProperty, 0, 'Max quantity', {'min': 0}),
    ('min_condition', bpy.props.FloatProperty, 0.0, 'Min condition %', {'min': 0, 'max': 100}),
    ('max_condition', bpy.props.FloatProperty, 0.0, 'Max condition %', {'min': 0, 'max': 100}),
    ('sell_unloaded', bpy.props.BoolProperty, False, 'Sell unloaded', {}),
):
    ARSENAL_WeaponCfg.__annotations__[f'trader_{_field}'] = _trader_property(
        _field, _factory, _default, name=_label, **_limits)

for _collection, _names in (('roles', [name for name, _label in weapon_distribution.ROLES]),
                            ('ranks', weapon_distribution.RANKS)):
    for _name in _names:
        for _field, _factory, _default in (('enabled', bpy.props.BoolProperty, False),
                                           ('percent', bpy.props.FloatProperty, 0.0)):
            _limits = {'min': 0, 'max': 100} if _field == 'percent' else {}
            ARSENAL_WeaponCfg.__annotations__[f'npc_{_name}_{_field}'] = _npc_property(
                _collection, _name, _field, _factory, _default,
                name='%' if _field == 'percent' else _name,
                description='Role % x rank % = nominal selection share within the weapon pool',
                **_limits)


def mod_name(export):
    """The mod folder name: the first part of the Mod Content Path (ModGameData/<Mod> repeats the mod's name)."""
    parts = [part for part in export.unreal_mount.strip().split('/') if part]
    if not parts:
        raise RuntimeError('Set the Mod Name (for example MonkeyMod) in 1. Set Up.')
    return parts[0]


def base_weapon(cfg):
    """The base game weapon the chosen template stands for (e.g. GunUDP_HG)."""
    return PRESETS[cfg.setup_template]['base_weapon']


def weapon_names(scene, export, cfg):
    weapon_id = animation_export.weapon_name(scene)
    if not weapon_id:
        raise RuntimeError("Enter the weapon's English Name first.")
    base = base_weapon(cfg)
    suffix = base.rsplit('_', 1)[1] if '_' in base else 'HG'
    if getattr(cfg, 'replace_base_weapon', False):
        return weapon_id, base
    sid = f'Gun{weapon_id}_{suffix}'
    if any(sid.casefold() == preset['base_weapon'].casefold() for preset in PRESETS.values()):
        raise RuntimeError(f'{sid} is a base-game weapon SID. Enable Replace Base Weapon '
                           'to edit the selected template, or choose a unique English Name.')
    return weapon_id, sid


ACCESSORY_WORDS = re.compile(r'(?i)silen|suppress|laser|scope|muzzle|sight|grip|rail|flash|brake|holo|colim|goloscope')
MAG_QUALIFIER = re.compile(r'(?i)(increased|big|twin|extended|drum|large|long)mag|mag_?(increased|extended|drum)')
MAG_QUALIFIER_NAMES = {'increased': 'Increased', 'big': 'Increased', 'extended': 'Extended', 'large': 'Increased',
                       'long': 'Increased', 'twin': 'Twin', 'drum': 'Drum'}


def detect_magazines(others):
    """Group the extra weapon meshes by name (magazine_full + magazine_empty) into magazine entries.

    Meshes with "mag" in the name are magazines; if none has, every mesh that is not obviously a
    silencer, laser, scope or similar accessory is taken."""
    candidates = [(obj, bones) for obj, bones in others if 'mag' in obj.name.casefold()
                  and not ACCESSORY_WORDS.search(obj.name)]
    if not candidates:
        candidates = [(obj, bones) for obj, bones in others if not ACCESSORY_WORDS.search(obj.name)]
    groups = {}
    for obj, _bones in candidates:
        match = MAG_SUFFIX.search(obj.name)
        key = MAG_SUFFIX.sub('', obj.name) if match else obj.name
        kind = match.group(1).lower() if match else 'full'
        groups.setdefault(key, {})[kind] = obj
    result = []
    ordered = sorted(groups.items(), key=lambda item: (bool(MAG_QUALIFIER.search(item[0])), item[0]))
    used = set()
    for index, (key, kinds) in enumerate(ordered):
        full = kinds.get('full') or kinds.get('empty')
        empty = kinds.get('empty') or full
        qualifier = MAG_QUALIFIER.search(key)
        if index == 0 and not qualifier:
            name = 'Default'
        elif qualifier:
            word = (qualifier.group(1) or qualifier.group(2)).lower()
            name = MAG_QUALIFIER_NAMES.get(word, word.title())
        else:
            name = re.sub(r'[^A-Za-z0-9]', '', key.title()) or f'Extra{index}'
        while name in used:
            name += 'X'
        used.add(name)
        result.append({'name': name, 'full': full, 'empty': empty, 'preinstalled': index == 0})
    return result


def collect_magazines(cfg, others):
    if not cfg.magazines:
        return [dict(entry, capacity=cfg.max_ammo, cost=2500.0, weight=0.1,
                     tactical=1.0, full_reload=1.0) for entry in detect_magazines(others)]
    result = []
    for entry in cfg.magazines:
        if not SAFE_ID.match(entry.name):
            raise RuntimeError(f'Magazine name "{entry.name}" may only contain letters, digits and underscores.')
        existing = entry.use_existing
        if existing and not SAFE_ID.fullmatch(entry.existing_sid.strip()):
            raise RuntimeError(f'Magazine "{entry.name}" needs a valid existing magazine SID.')
        if existing and not SAFE_ID.fullmatch(entry.socket.strip()):
            raise RuntimeError(f'Magazine "{entry.name}" needs a valid socket name.')
        if not existing and (not entry.full_object or not entry.empty_object):
            raise RuntimeError(f'Magazine "{entry.name}" needs both a full and an empty mesh object.')
        extra_weapon_sids = []
        if not existing:
            for value in entry.extra_weapon_sids.split(','):
                sid = value.strip()
                if not sid:
                    continue
                if not SAFE_ID.fullmatch(sid):
                    raise RuntimeError(
                        f'Magazine "{entry.name}" has an invalid extra weapon SID "{sid}". '
                        'Use comma-separated SIDs containing only letters, digits and underscores.')
                if sid not in extra_weapon_sids:
                    extra_weapon_sids.append(sid)
        result.append({
            'settings': entry,
            'existing_sid': entry.existing_sid.strip() if existing else '',
            'extra_weapon_sids': extra_weapon_sids,
            'socket': ('jnt_clip_base' if cfg.setup_template == 'TemplateSMG'
                       else entry.socket.strip()) if existing else '',
            'name': entry.name, 'full': entry.full_object, 'empty': entry.empty_object,
            'preinstalled': entry.preinstalled, 'capacity': entry.capacity, 'cost': entry.cost,
            'weight': entry.weight, 'tactical': entry.tactical_reload, 'full_reload': entry.full_reload})
    return result


def magazine_sid(info, magazine):
    return magazine.get('existing_sid') or f'Gun{info["weapon_id"]}_Mag{magazine["name"]}'


def collect_attachments(cfg, others):
    from . import weapon_references
    result = []
    names = set()
    meshes = {obj for obj, _bones in others}
    for item in cfg.attachments:
        if item.kind not in {key for key, _label, _game, _value in ATTACHMENT_KINDS}:
            raise RuntimeError(f'Attachment "{item.name}" has an unsupported type.')
        if not SAFE_ID.fullmatch(item.name) or item.name.casefold() in names:
            raise RuntimeError('Custom attachment IDs must be unique and contain only letters, digits and underscores.')
        names.add(item.name.casefold())
        if item.use_existing and not SAFE_ID.fullmatch(item.existing_sid.strip()):
            raise RuntimeError(f'Attachment "{item.name}" needs a valid existing attachment SID.')
        mesh_override = item.use_existing and item.override_mesh
        if mesh_override and item.kind not in MESH_OVERRIDE_KINDS:
            raise RuntimeError(f'Attachment "{item.name}": mesh overrides support single-mesh static '
                               'attachments only, not iron sights, magazines or animated attachments.')
        if (not item.use_existing or mesh_override) and item.mesh_object not in meshes:
            raise RuntimeError(f'Attachment "{item.name}" needs a separate mesh weighted to a mapped weapon bone.')
        if not SAFE_ID.fullmatch(item.socket):
            raise RuntimeError(f'Attachment "{item.name}" needs a valid socket name.')
        template = (weapon_references.AUTOMATIC_TEMPLATES.get(item.kind, '')
                    if not item.use_existing else '') or item.template_sid.strip() or (
            'EN_Silen_2' if item.kind == 'silencer' else 'EN_Laser_1' if item.kind == 'laser' else '')
        if not item.use_existing and not SAFE_ID.fullmatch(template):
            raise RuntimeError(f'Attachment "{item.name}" needs a valid base attachment SID for its behaviour.')
        if not item.use_existing:
            weapon_references.validate_donor(item, template)
        if not item.use_existing and item.kind == 'magazine':
            raise RuntimeError('Define custom magazines in the Magazines panel, including full and empty meshes.')
        if not item.use_existing and item.kind in ('grenade_launcher', 'shotgun'):
            raise RuntimeError('Animated underbarrel weapons currently require Reference Existing; '
                               'custom skeletal attachment export is not supported.')
        if not item.use_existing and item.kind == 'iron_sight' and (
                item.front_object not in meshes or not SAFE_ID.fullmatch(item.front_socket)):
            raise RuntimeError(f'Iron sights "{item.name}" need a front mesh and valid front socket.')
        result.append({'name': item.name, 'kind': item.kind, 'settings': item,
                       'technician_only': item.technician_only,
                       'existing_sid': item.existing_sid.strip() if item.use_existing else '',
                       'mesh_override': mesh_override,
                       'preinstalled': item.preinstalled,
                       'object': item.mesh_object, 'socket': item.socket,
                       'template': template})
    sids = [item['existing_sid'] for item in result if item['existing_sid']]
    if len(set(sids)) != len(sids):
        raise RuntimeError('Existing attachment SIDs must be unique.')
    return result


def fill_attachment_list(cfg, rig, objects):
    if cfg.attachments:
        return
    preset = next(value for value in PRESETS.values()
                  if value['mesh'] == rig.get('arsenal_donor_mesh_name'))
    by_name = {re.sub(r'\.\d{3}$', '', obj.name).casefold(): obj for obj in objects}
    kinds = {game: key for key, _label, game, _value in ATTACHMENT_KINDS}
    for option in preset['attachment_options']:
        item = cfg.attachments.add()
        item.name = option['sid']
        item.kind = kinds[option['kind']]
        item.use_existing = option['kind'] != 'IronSight'
        item.existing_sid = item.template_sid = option['sid']
        item.preinstalled = option['preinstalled']
        item.socket = option['socket']
        item.donor_properties = json.dumps(option['properties'])
        mounts = option['mounts']
        if item.kind == 'iron_sight':
            mounts = sorted(mounts, key=lambda mount: 'front' in mount['socket'].casefold())
        for index, mount in enumerate(mounts):
            obj = by_name.get(mount['mesh'].rsplit('/', 1)[-1].casefold())
            if index == 0:
                item.mesh_object = obj
                item.socket = mount['socket']
            elif index == 1 and item.kind == 'iron_sight':
                item.front_object = obj
                item.front_socket = mount['socket']
            if obj:
                obj.hide_set(not item.preinstalled)
        # A single-mesh sight is valid too; export it only once.
        if item.kind == 'iron_sight' and item.front_object is None:
            item.front_object = item.mesh_object
            item.front_socket = item.socket


def compatible_attachment_sids(info):
    """Animation SID replacements for the configured compatible attachments."""
    from . import weapon_references
    cfg = info['cfg']
    custom = info.get('attachments', [])
    kinds = {item['kind'] for item in custom}
    result = []
    if cfg.allow_silencer and 'silencer' not in kinds:
        result.append({'sid': 'EN_Silen_2', 'kind': 'silencer'})
    if cfg.allow_laser and 'laser' not in kinds:
        result.append({'sid': 'EN_Laser_1', 'kind': 'laser'})
    for item in custom:
        entry = {'sid': item['sid'], 'kind': item['kind']}
        if not item.get('existing_sid') and item['kind'] in weapon_references.FRAMEWORK_TEMPLATES:
            entry['permanent'] = True
            entry['framework_template'] = item['template']
        elif item.get('template'):
            entry['source_sid'] = item['template']
        if item.get('technician_only'):
            entry['permanent'] = True
        result.append(entry)
    for companion in weapon_upgrades.slot_companions(info):
        result.append({'sid': companion['sid'], 'kind': companion['kind'], 'permanent': True,
                       'framework_template': companion['template']})
    return result


def build_context(context):
    """Gather everything the generators need from the scene and the export settings."""
    export = context.scene.arsenal_export
    cfg = context.scene.arsenal_cfg
    rig, _backup, bone_joints, _plan = animation_export._build_static_plan(context)
    main, main_bones, others = static_mesh.classify_meshes(rig, context.scene, bone_joints)
    if main is None:
        raise RuntimeError('No weapon mesh is weighted to the mapped weapon bones.')
    output_root = bpy.path.abspath(export.output_folder).strip()
    mesh_name = static_mesh.weapon_mesh_name(main, context.scene)
    category = static_mesh.validate_names(mesh_name, animation_export.static_category(context.scene)).replace(os.sep, '/')
    weapon_id, sid = weapon_names(context.scene, export, cfg)
    general_sid = f'Gun{weapon_id}_Setup' if getattr(cfg, 'replace_base_weapon', False) else sid
    mod_name(export)
    mount = animation_export.mod_mount(export)
    mesh_folder = f'{mount}/_Stalker_2/weapons/{category}/p_{mesh_name}'

    def mesh_path(folder, stem):
        return f"StaticMesh'{folder}/{stem}.{stem}'"

    parts = []
    for bone in sorted(main_bones, key=lambda name: (bone_joints[name] != 'jnt_offset', bone_joints[name])):
        joint = bone_joints[bone]
        stem = static_mesh.static_mesh_stem(mesh_name, joint)
        parts.append((mesh_path(f'{mesh_folder}/AnimMesh', stem), joint))

    magazines = collect_magazines(cfg, others)
    if len({item['name'].casefold() for item in magazines}) != len(magazines):
        raise RuntimeError('Magazine IDs must be unique.')
    if len({magazine_sid({'weapon_id': weapon_id}, item).casefold() for item in magazines}) != len(magazines):
        raise RuntimeError('Magazine SIDs must be unique.')
    attachments = collect_attachments(cfg, others)
    template = static_mesh.template_token(context.scene)
    for magazine in magazines:
        if magazine.get('existing_sid'):
            continue
        for key in ('full', 'empty'):
            obj = magazine[key]
            stem = static_mesh.attachment_stem(mesh_name, obj.name, template)
            magazine[key + '_path'] = mesh_path(f'{mesh_folder}/AnimMesh', stem)
        bones = static_mesh.weighted_bones(magazine['full'], bone_joints)
        magazine['socket'] = bone_joints[max(bones, key=bones.get)] if bones else 'jnt_magazine'
    for item in attachments:
        item['sid'] = item['existing_sid'] or f'Gun{weapon_id}_Attach{item["name"]}'
        if item['existing_sid'] and not item['mesh_override']:
            continue
        stem = static_mesh.attachment_stem(mesh_name, item['object'].name, template)
        item['mesh_path'] = mesh_path(f'{mesh_folder}/AnimMesh', stem)
        if item['kind'] == 'iron_sight':
            obj = item['settings'].front_object
            stem = static_mesh.attachment_stem(mesh_name, obj.name, template)
            item['front_path'] = mesh_path(f'{mesh_folder}/AnimMesh', stem)

    mesh_sids = [attachment_mesh_sid({'weapon_id': weapon_id}, item) for item in attachments
                 if not item['existing_sid'] or item['mesh_override']]
    referenced_sids = {item['existing_sid'].casefold() for item in attachments if item['existing_sid']}
    if (len({sid.casefold() for sid in mesh_sids}) != len(mesh_sids)
            or any(sid.casefold() in referenced_sids for sid in mesh_sids)):
        raise RuntimeError('Attachment mesh prototype SIDs conflict with another attachment; '
                           'change the attachment IDs.')

    animation_dir = animation_folder(context.scene, export, output_root, mount)
    anim_name = animation_export.weapon_name(context.scene)
    # The weapon class folder ("pt", "ar", ...) is the parent of the weapon's own animation folder.
    weapon_class = animation_dir.rstrip('/').split('/')[-2]
    skeletal_mesh = (f"SkeletalMesh'{mount}/_STALKER2/SkeletalMeshes/weapons/{weapon_class}/{anim_name}/"
                     f"SK_{anim_name}.SK_{anim_name}'")
    return {
        'skeletal_mesh': skeletal_mesh,
        'export': export, 'cfg': cfg, 'mod': mod_name(export), 'mount': mount, 'output_root': output_root,
        'weapon_id': weapon_id, 'project_id': animation_export.weapon_name(context.scene, namespaced=False),
        'sid': sid, 'general_sid': general_sid,
        'player_sid': f'{general_sid}_Player', 'mesh_name': mesh_name,
        'mesh_folder': mesh_folder, 'world_mesh': mesh_path(mesh_folder, f'SM_{mesh_name}'),
        'parts': parts, 'magazines': magazines, 'attachments': attachments, 'animation_dir': animation_dir,
        'anim_name': animation_export.weapon_name(context.scene), 'template': template,
    }


def animation_folder(scene, export, output_root, mount):
    """Unreal folder holding the new weapon's animations (where its AnimBP is expected)."""
    from . import export_unreal
    name = animation_export.weapon_name(scene)
    files = export_unreal.find_animation_files(output_root, name)['weapon']
    if files:
        parts = os.path.dirname(files[0]).replace(os.sep, '/').split('/')
        # The AnimBP sits in the weapon's own folder, not in subfolders (AnimSequences/fp/...) holding the sequences.
        lowered = [part.casefold() for part in parts]
        if name.casefold() in lowered:
            parts = parts[:lowered.index(name.casefold()) + 1]
        return f'{mount}/{"/".join(parts)}'
    return f'{mount}/_STALKER2/Animations/Weapons/pt/{name}'


def weapon_prototypes(info):
    cfg = info['cfg']
    writer = Writer()
    replacement = getattr(cfg, 'replace_base_weapon', False)
    writer.begin(info['sid'], '{bpatch}' if replacement else
                 f'{{refurl=@BaseGame/ItemPrototypes/WeaponPrototypes.cfg;refkey={base_weapon(cfg)}}}')
    writer.line('//Base info')
    writer.line(f'SID = {info["sid"]}')
    if cfg.localization_sid.strip() and not replacement:
        writer.line(f'LocalizationSID = {text_key(info)}')
    # Without this the weapon inherits the template's skeletal mesh and the mod's own SK_ asset is never used.
    writer.line(f'MeshPrototypeSID = Gun{info["weapon_id"]}_Skeletal')
    writer.line(f'MeshInWorldPrototypeSID = Gun{info["weapon_id"]}_StaticMesh')
    writer.line()
    writer.line('//Base stats')
    writer.line(f'Cost = {number(cfg.cost)}')
    writer.line(f'Weight = {number(cfg.weight)}')
    writer.line(f'BaseDurability = {number(cfg.durability)}')
    writer.line(f'GeneralWeaponSetup = {info.get("general_sid", info["sid"])}')
    writer.line(f'PlayerWeaponAttributes = {info["player_sid"]}')
    image = image_reference(info, cfg, 'inventory', 'body')
    if image:
        writer.line(f'Icon = {image}')
    parts = {row['settings'].target_part for row in weapon_upgrades.collect(info)}
    if parts:
        patch = '{bpatch}' if replacement else ''
        writer.begin('SectionSettings', patch)
        # Native section indices differ from Blender's saved target_part enum order.
        for index, part in enumerate(('Barrel', 'Handguard', 'Body', 'PistolGrip', 'Stock')):
            if part in parts:
                writer.begin(f'[{index}]', patch)
                writer.line('SectionIsEnabled = true')
                writer.line(f'UpgradeTargetPartType = EUpgradeTargetPartType::{part}')
                writer.end()
        writer.end()
    writer.end()
    return writer.text()


def attach_prototypes(info):
    from . import weapon_references
    rows = weapon_upgrades.collect(info)
    hides = weapon_references.hide_rules(info, rows)
    writer = Writer()

    def fitting_weapons():
        # In game, {bskipref} did not clear this inherited list: a copy of EN_GoloScope_1 listed
        # the donor's weapons from index 1 on. Overwrite every inherited index explicitly.
        writer.begin('FittingWeaponsSIDs', '{bskipref}')
        writer.line(f'[0] = {info["sid"]}')
        for index in range(1, FITTING_WEAPONS_OVERWRITE):
            writer.line(f'[{index}] = empty')
        writer.end()

    def hide_list(sids):
        writer.begin('HideOnAttachPrototypeIDInstalled', '{bskipref}')
        for index, sid in enumerate(sids):
            writer.line(f'[{index}] = {sid}')
        # Scalar inherited arrays merge by index; overwrite the donor's unused tail too.
        for index in range(len(sids), FITTING_WEAPONS_OVERWRITE):
            writer.line(f'[{index}] = empty')
        writer.end()
    for magazine in info['magazines']:
        if magazine.get('existing_sid'):
            continue
        mag_sid = magazine_sid(info, magazine)
        template = 'MagTemplate' if magazine['preinstalled'] else 'BigMagTemplate'
        writer.begin(mag_sid, f'{{refurl=@BaseGame/ItemPrototypes/AttachPrototypes.cfg;refkey={template}}}')
        writer.line(f'SID = {mag_sid}')
        writer.line(f'MeshPrototypeSID = {mag_sid}Full')
        writer.line(f'MeshInWorldPrototypeSID = {mag_sid}Full')
        writer.line(f'Cost = {number(0 if magazine["preinstalled"] else magazine["cost"])}')
        writer.line(f'Weight = {number(0 if magazine["preinstalled"] else magazine["weight"])}')
        settings = magazine.get('settings')
        if not magazine['preinstalled'] and settings and settings.localization_sid.strip():
            writer.line(f'LocalizationSID = {settings.localization_sid.strip()}')
        image = image_reference(info, settings, 'standalone', f'Mag{magazine["name"]}')
        if image and not magazine['preinstalled']:
            writer.line(f'Icon = {image}')
        writer.begin('Magazine')
        writer.line('PhysicsInteractionPrototypeSID = Magazine_Metal_Small')
        writer.line(f'MaxAmmo = {magazine["capacity"]}')
        writer.begin('MeshArray')
        for index, kind in enumerate(('Full', 'Empty')):
            writer.begin(f'[{index}]')
            writer.line(f'MeshPrototypeSID = {mag_sid}{kind}')
            writer.line(f'MagazineMeshType = EMagazineMeshType::{kind}')
            writer.end()
        writer.end()
        writer.line('IsTwinMagazine = false')
        writer.line('BindBulletsToAttach = false')
        writer.line('HasMultipleMeshes = true')
        writer.end()
        if not magazine['preinstalled'] or magazine.get('extra_weapon_sids'):
            writer.begin('FittingWeaponsSIDs')
            weapon_sids = dict.fromkeys([info['sid']] + magazine.get('extra_weapon_sids', []))
            for index, sid in enumerate(weapon_sids):
                writer.line(f'[{index}] = {sid}')
            writer.end()
        writer.end()
        writer.line()
    for item in info.get('attachments', []):
        if item.get('existing_sid'):
            continue
        settings = item['settings']
        framework = item['kind'] in weapon_references.FRAMEWORK_TEMPLATES
        refurl = (weapon_references.FRAMEWORK_REFURL if framework
                  else '@BaseGame/ItemPrototypes/AttachPrototypes.cfg')
        writer.begin(item['sid'], f'{{refurl={refurl};'
                     f'refkey={item["template"]}}}')
        writer.line(f'SID = {item["sid"]}')
        writer.line(f'MeshPrototypeSID = {item["sid"]}')
        writer.line(f'MeshInWorldPrototypeSID = {item["sid"]}')
        if framework or item.get('technician_only'):
            writer.line('bPermanent = true')
        if hides.get(item['sid']):
            hide_list(hides[item['sid']])
        if item['kind'] == 'iron_sight':
            writer.begin('IronSight')
            writer.begin('MeshArray', '{bskipref}')
            mounts = [(item['sid'], item['socket'])]
            if settings.front_object != settings.mesh_object:
                mounts.append((item['sid'] + 'Front', settings.front_socket))
            for index, (mesh_sid, socket) in enumerate(mounts):
                writer.begin(f'[{index}]')
                writer.line(f'MeshPrototypeSID = {mesh_sid}')
                writer.line(f'Socket = {socket}')
                writer.end()
            writer.end()
            writer.end()
        writer.line(f'Cost = {number(settings.cost)}')
        writer.line(f'Weight = {number(settings.weight)}')
        if settings.localization_sid.strip():
            writer.line(f'LocalizationSID = {settings.localization_sid.strip()}')
        image = '' if item.get('technician_only') else image_reference(
            info, settings, 'standalone', f'Attach{item["name"]}')
        if image:
            writer.line(f'Icon = {image}')
        fitting_weapons()
        writer.end()
        writer.line()
    for row in rows:
        for companion in row['companions']:
            # Invisible slot holder: shares the replacement's mesh, hidden while that part is fitted.
            writer.begin(companion['sid'], f'{{refurl={weapon_references.FRAMEWORK_REFURL};'
                         f'refkey={companion["template"]}}}')
            writer.line(f'SID = {companion["sid"]}')
            writer.line(f'MeshPrototypeSID = {companion["mesh_sid"]}')
            writer.line(f'MeshInWorldPrototypeSID = {companion["mesh_sid"]}')
            writer.line('bPermanent = true')
            hide_list(companion['hidden_by'])
            writer.line(f'Cost = {number(0)}')
            writer.line(f'Weight = {number(0)}')
            fitting_weapons()
            writer.end()
            writer.line()
    return writer.text()


def mesh_prototypes(info):
    writer = Writer()

    def entry(sid, path):
        writer.begin(sid, '{refurl=@BaseGame/MeshPrototypes.cfg;refkey=[0]}')
        writer.line(f'SID = {sid}')
        writer.line(f'MeshPath = {path}')
        writer.end()

    for magazine in info['magazines']:
        if magazine.get('existing_sid'):
            continue
        mag_sid = magazine_sid(info, magazine)
        entry(f'{mag_sid}Empty', magazine['empty_path'])
        entry(f'{mag_sid}Full', magazine['full_path'])
    for item in info.get('attachments', []):
        if item.get('existing_sid') and not item.get('mesh_override'):
            continue
        entry(attachment_mesh_sid(info, item), item['mesh_path'])
        if item['kind'] == 'iron_sight' and item['settings'].front_object != item['object']:
            entry(item['sid'] + 'Front', item['front_path'])
    entry(f'Gun{info["weapon_id"]}_StaticMesh', info['world_mesh'])
    skeletal = f'Gun{info["weapon_id"]}_Skeletal'
    writer.begin(skeletal, '{refurl=@BaseGame/MeshPrototypes.cfg;refkey=[0]}')
    writer.line(f'SID = {skeletal}')
    writer.line(f'MeshPath = {info["skeletal_mesh"]}')
    writer.line('MeshType = EMeshSubType::Skeletal')
    writer.end()
    return writer.text()


def attachment_mesh_sid(info, item):
    if item.get('mesh_override'):
        return f'Gun{info["weapon_id"]}_MeshOverride_{item["name"]}'
    return item['sid']


def player_settings(info):
    cfg = info['cfg']
    writer = Writer()
    writer.begin(info['player_sid'],
                 '{refurl=@BaseGame/WeaponData/CharacterWeaponSettingsPrototypes/PlayerWeaponSettingsPrototypes.cfg;'
                 f'refkey={PRESETS[cfg.setup_template]["settings_ref"]}}}')
    writer.line('//Base info')
    writer.line(f'SID = {info["player_sid"]}')
    writer.line('//Durability')
    writer.line(f'DurabilityDamagePerShot = {number(cfg.durability_per_shot)}')
    writer.line('//Damage')
    writer.line(f'ArmorDamage = {number(cfg.armor_damage)}')
    writer.line(f'ArmorPiercing = {number(cfg.armor_piercing)}')
    writer.line(f'CoverPiercing = {number(cfg.cover_piercing)}')
    writer.line(f'BaseDamage = {number(cfg.base_damage)}')
    writer.line(f'BaseBleeding = {number(cfg.base_bleeding)}')
    writer.line(f'ChanceBleedingPerShot = {cfg.bleeding_chance:g}%')
    writer.line('//Effective Distance')
    writer.line(f'EffectiveFireDistanceMin = {number(cfg.effective_distance)}')
    writer.line(f'EffectiveFireDistanceMax = {number(cfg.effective_distance)}')
    writer.line(f'FireDistanceDropOff = {number(cfg.drop_off_distance)}')
    writer.line(f'MinBulletDistanceDamageModifier = {number(cfg.min_distance_modifier)}')
    writer.line('//Shooting')
    writer.line(f'DispersionRadius = {number(cfg.dispersion_radius)}')
    writer.line('//NPC Hearing')
    writer.line(f'BaseComfort = {number(cfg.base_comfort)}')
    writer.line(f'FireLoudness = {number(cfg.fire_loudness)}')
    writer.line('//UI')
    writer.line(f'AccuracyUI = {number(cfg.ui_accuracy)}')
    writer.line(f'RateOfFireUI = {number(cfg.ui_rate_of_fire)}')
    writer.line(f'HandlingUI = {number(cfg.ui_handling)}')
    writer.line(f'DamageUI = {number(cfg.ui_damage)}')
    writer.line(f'RangeUI = {number(cfg.ui_range)}')
    writer.line('//Projectile settings')
    writer.line(f'DistanceDropOffLength = {number(cfg.projectile_drop_length)}')
    writer.end()
    return writer.text()


def player_attributes(info):
    writer = Writer()
    writer.begin(info['player_sid'],
                 '{refurl=@BaseGame/WeaponData/WeaponAttributesPrototypes/PlayerWeaponAttributesPrototypes.cfg;'
                 f'refkey={base_weapon(info["cfg"])}_Player}}')
    writer.line('//Base info')
    writer.line(f'SID = {info["player_sid"]}')
    writer.line(f'DefaultWeaponSettingsSID = {info["player_sid"]}')
    writer.line('//AnimBP')
    anim = info['anim_name']
    writer.line(f"AnimBlueprint = AnimBlueprint'{info['animation_dir']}/AnimBP_{anim}_fp.AnimBP_{anim}_fp'")
    writer.end()
    return writer.text()


def general_setup(info):
    from . import weapon_references

    cfg = info['cfg']
    if not cfg.fire_modes:
        raise RuntimeError('Enable at least one fire mode in Handling & Fire.')
    if cfg.default_fire_mode not in cfg.fire_modes:
        raise RuntimeError('The default fire mode must be enabled in Handling & Fire.')
    preset = PRESETS[cfg.setup_template]
    upgrade_rows = weapon_upgrades.collect(info)
    projectile = 'P' + cfg.caliber[1:]
    writer = Writer()
    general_sid = info.get('general_sid', info['sid'])
    writer.line(f'// Arsenal mesh-free donor: {preset["general_ref"]}')
    writer.begin(general_sid, f'{{refkey={general_sid}_ArsenalMeshFreeBase}}')
    writer.line('//Base info')
    writer.line(f'SID = {general_sid}')
    writer.line()
    writer.line('//Ammo')
    writer.line(f'MaxAmmo = {cfg.max_ammo}')
    writer.line(f'AmmoCaliber = EAmmoCaliber::{cfg.caliber}')
    writer.begin('AmmoTypeProjectiles', '{bskipref}')
    for index, ammo_type in enumerate(preset['ammo_types']):
        writer.begin(f'[{index}]')
        writer.line(f'AmmoType = EAmmoType::{ammo_type}')
        writer.line(f'ProjectilePrototypeSID = {projectile}')
        writer.end()
    writer.end()
    writer.line()
    writer.line('//Aiming')
    writer.line(f'AimingTime = {number(cfg.aiming_time)}')
    writer.line(f'OffsetAimingTime = {number(cfg.offset_aiming_time)}')
    writer.line(f'LeanAimingTime = {number(cfg.lean_aiming_time)}')
    writer.line(f'LeanAimingRestoreTime = {number(cfg.lean_restore_time)}')
    writer.line()
    writer.line('//Shooting')
    writer.line(f'FireInterval = {number(cfg.fire_interval)}')
    writer.line(f'RecoilInterval = {number(cfg.fire_interval)}')
    writer.begin('FireTypes', '{bskipref}')
    for index, mode in enumerate(mode for mode, _label, _description, _value in FIRE_MODES
                                 if mode in cfg.fire_modes):
        writer.line(f'[{index}] = EFireType::{mode}')
    writer.end()
    writer.line(f'DefaultFireType = EFireType::{cfg.default_fire_mode}')
    writer.line(f'FireQueueCount = {cfg.burst_length if "Queue" in cfg.fire_modes else 0}')
    writer.line(f'CameraRecoilPatternPath = {preset["recoil_pattern"]}')
    writer.line(f'CameraRecoilPatternBlendCurve = {preset["recoil_blend"]}')
    writer.begin('RecoilParams')
    writer.line(f'RecoilRadius = {number(cfg.recoil_radius)}')
    writer.line(f'CameraAimRecoilPatternLoopStartKeyIndex = {preset["aim_loop_start"]}')
    writer.line(f'CameraHipRecoilPatternLoopStartKeyIndex = {preset["hip_loop_start"]}')
    writer.begin('ShootingStateParams')
    writer.begin('RadiusNormalizationModifiers')
    writer.line(f'RadiusNormalizationDelay = {number(cfg.recoil_recovery_delay)}')
    writer.line(f'RadiusNormalizationInterval = {number(cfg.recoil_recovery_time)}')
    writer.end()
    writer.end()
    writer.end()
    writer.begin('DispersionParams')
    writer.line(f'FirstShotDispersionRadius = {number(cfg.dispersion_radius)}')
    writer.begin('ShootingStateParams')
    writer.begin('RadiusExtensionModifiers')
    writer.line('PerIterationRadiusExtensionModifier = 0.25')
    writer.line('MaxRadiusExtensionModifier = 0.0')
    writer.line('RadiusExtensionBulletCount = 1')
    writer.end()
    writer.end()
    writer.end()
    writer.line(f'ShootCameraShakePrototypeSID = {preset["camera_shake"]}')
    writer.line('//Jam')
    writer.line(f'MaxJamChance = {number(cfg.max_jam_chance)}')
    writer.begin('WeaponJamParams')
    for index in range(3):
        writer.begin(f'[{index}]')
        writer.line(f'JamChanceCoef = {number(cfg.jam_chance_coef)}')
        writer.line(f'FullJamTime = {number(cfg.jam_time)}')
        writer.end()
    writer.end()

    magazines = info['magazines']
    if magazines:
        writer.line('//Reload')
        writer.begin('WeaponReloadTimePerAttachment')
        for index, magazine in enumerate(magazines):
            writer.begin(f'[{index}]')
            writer.line(f'AttachPrototypeSID = {magazine_sid(info, magazine)}')
            writer.line(f'TacticalReloadTimeMultiplier = {number(magazine["tactical"])}')
            writer.line(f'FullReloadTimeMultiplier = {number(magazine["full_reload"])}')
            if index == 0:
                writer.line('UnloadTime = 0.0')
            writer.end()
        writer.end()
    writer.line('//DeadBody Ammo MaxCount')
    writer.line(f'MinDeadNPCLoadedAmmoCount = {cfg.dead_ammo_min}')
    writer.line(f'MaxDeadNPCLoadedAmmoCount = {max(cfg.dead_ammo_min, cfg.dead_ammo_max)}')
    writer.line()
    writer.line('//Static data')
    writer.begin('WeaponStaticMeshParts', '{bskipref}')
    for index, (path, socket) in enumerate(info['parts']):
        writer.begin(f'[{index}]')
        writer.line(f'MeshPath = {path}')
        writer.line(f'SocketName = {socket}')
        writer.end()
    writer.end()
    writer.line()

    writer.line('//Attachments')
    writer.begin('CompatibleAttachments', '{bskipref}')
    index = 0
    custom_kinds = {item['kind'] for item in info.get('attachments', [])}
    if cfg.allow_silencer and 'silencer' not in custom_kinds:
        writer.begin(f'[{index}]')
        writer.line('AttachPrototypeSID = EN_Silen_2')
        writer.line('Muzzle = SilencerMuzzle')
        writer.line('Socket = SilencerMuzzleSocket')
        writer.line('MeshPrototypeSID = EN_Silen_5')
        image = image_reference(info, cfg.stock_silencer_images, 'inventory', 'StockSilencer')
        writer.line(f'IconPosX = {0 if image else 205}')
        writer.line(f'IconPosY = {0 if image else 9}')
        writer.line('WeaponSpecificIcon = ' + (image or
                    f"Texture2D'{GAME_ICONS}/Integral/T_inv_w_integral_en_silen_5.T_inv_w_integral_en_silen_5'"))
        writer.end()
        index += 1
    laser_upgrade = weapon_upgrades.laser_upgrade(info)
    if cfg.allow_laser and 'laser' not in custom_kinds:
        writer.begin(f'[{index}]')
        writer.line('AttachPrototypeSID = EN_Laser_1')
        image = image_reference(info, cfg.stock_laser_images, 'inventory', 'StockLaser')
        writer.line('WeaponSpecificIcon = ' + (image or
                    f"Texture2D'{GAME_ICONS}/UDP/T_inv_w_udp_en_laser_1.T_inv_w_udp_en_laser_1'"))
        writer.line('Socket = LaserSocket')
        if laser_upgrade:
            writer.begin('RequiredUpgradeIDs')
            writer.line(f'[0] = {laser_upgrade}')
            writer.end()
        writer.line(f'IconPosX = {0 if image else 150}')
        writer.line(f'IconPosY = {0 if image else 30}')
        writer.end()
        index += 1
    for magazine in magazines:
        icon = 'magdefault' if magazine['preinstalled'] else 'magincreased'
        writer.begin(f'[{index}]')
        writer.line(f'AttachPrototypeSID = {magazine_sid(info, magazine)}')
        writer.line(f'Socket = {magazine["socket"]}')
        writer.line('IconPosX = 0')
        writer.line('IconPosY = 0')
        settings = magazine.get('settings')
        image = image_reference(info, settings, 'inventory', f'Mag{magazine["name"]}')
        if not magazine.get('existing_sid') or image:
            writer.line(f"WeaponSpecificIcon = " + (image or
                        f"Texture2D'{GAME_ICONS}/Integral/T_inv_w_integral_{icon}.T_inv_w_integral_{icon}'"))
        writer.end()
        index += 1
    for item in info.get('attachments', []):
        writer.begin(f'[{index}]')
        writer.line(f'AttachPrototypeSID = {item["sid"]}')
        owns_mesh = not item.get('existing_sid') or item.get('mesh_override')
        if owns_mesh:
            mesh_sid = attachment_mesh_sid(info, item)
            writer.line(f'MeshPrototypeSID = {mesh_sid}')
            writer.line(f'MeshInWorldPrototypeSID = {mesh_sid}')
        writer.line(f'Socket = {item["socket"]}')
        settings = item['settings']
        framework = not item.get('existing_sid') and item['kind'] in weapon_references.FRAMEWORK_TEMPLATES
        properties = json.loads(settings.donor_properties) if settings.donor_properties and not framework else {}
        def property_value(key, value):
            if isinstance(value, dict):
                writer.begin(key)
                for child, field in value.items():
                    property_value(child, field)
                writer.end()
            else:
                writer.line(f'{key} = {value}')

        for key, value in properties.items():
            if key in ('AttachPrototypeSID', 'Socket', 'IconPosX', 'IconPosY',
                       'WeaponSpecificIcon', 'RequiredUpgradeIDs', 'BlockingUpgradeIds'):
                continue
            if key in ('MeshPrototypeSID', 'MeshInWorldPrototypeSID') and owns_mesh:
                continue
            property_value(key, value)
        if item['kind'] == 'silencer' and 'Muzzle' not in properties:
            writer.line('Muzzle = SilencerMuzzle')
        _targets, static = weapon_references.hide_targets(
            info, settings.hide_default_mesh, item['name'] + ' replaces')
        if static:
            writer.begin('HideStaticMeshParts', '{bskipref}')
            for hide_index, target in enumerate(static):
                writer.line(f'[{hide_index}] = {target}')
            writer.end()
        writer.line('IconPosX = 0')
        writer.line('IconPosY = 0')
        # Donor overlays depict a different weapon; only layers rendered for this weapon are used.
        image = image_reference(info, item.get('settings'), 'inventory', f'Attach{item["name"]}')
        writer.line(f'WeaponSpecificIcon = {image or ""}')
        for key in ('RequiredUpgradeIDs', 'BlockingUpgradeIds'):
            if not properties.get(key):
                continue
            gates = {}
            for position, donor_sid in properties[key].items():
                if cfg.keep_upgrades:
                    gates[position] = donor_sid
                    continue
                matches = [row for row in upgrade_rows if row['settings'].template_sid == donor_sid]
                if len(matches) > 1:
                    original_name = donor_sid.split('_Upgrade_', 1)[-1]
                    matches = [row for row in matches if row['settings'].name == original_name]
                if len(matches) != 1:
                    raise RuntimeError(f'Attachment "{item["name"]}": {key} needs exactly one custom '
                                       f'upgrade based on "{donor_sid}"; found {len(matches)}.')
                gates[position] = matches[0]['sid']
            property_value(key, gates)
        writer.end()
        index += 1
    for companion in weapon_upgrades.slot_companions(info):
        writer.begin(f'[{index}]')
        writer.line(f'AttachPrototypeSID = {companion["sid"]}')
        writer.line(f'MeshPrototypeSID = {companion["mesh_sid"]}')
        writer.line(f'MeshInWorldPrototypeSID = {companion["mesh_sid"]}')
        writer.line(f'Socket = {companion["socket"]}')
        writer.line('IconPosX = 0')
        writer.line('IconPosY = 0')
        # No picture layer: occupying the slot is what removes the replaced default's layer.
        writer.line('WeaponSpecificIcon = ')
        writer.end()
        index += 1
    writer.end()
    preinstalled = [m for m in magazines if m['preinstalled']]
    installed_attachments = [item for item in info.get('attachments', []) if item.get('preinstalled')]
    if preinstalled or installed_attachments:
        writer.begin('PreinstalledAttachmentsItemPrototypeSIDs', '{bskipref}')
        for index, magazine in enumerate(preinstalled):
            writer.begin(f'[{index}]')
            writer.line(f'AttachSID = {magazine_sid(info, magazine)}')
            writer.line('bHiddenInInventory = true')
            writer.end()
        for index, item in enumerate(installed_attachments, start=len(preinstalled)):
            writer.begin(f'[{index}]')
            writer.line(f'AttachSID = {item["sid"]}')
            hidden = (not item.get('existing_sid') and
                      (item['kind'] in weapon_references.FRAMEWORK_TEMPLATES or
                       item.get('technician_only', False)))
            writer.line(f'bHiddenInInventory = {str(hidden).lower()}')
            writer.end()
        writer.end()
    else:
        writer.begin('PreinstalledAttachmentsItemPrototypeSIDs', '{bskipref}')
        writer.end()
    writer.line('//Upgrades')
    writer.begin('UpgradePrototypeSIDs', '{bskipref}')
    for index, upgrade in enumerate(weapon_upgrades.upgrade_sids(info)):
        writer.line(f'[{index}] = {upgrade}')
    writer.end()
    writer.line('//WWise Events and parameters')
    for text in preset['audio']:
        if text.split(' = ', 1)[0] not in FIRING_AUDIO_FIELDS:
            writer.line(text)
    for text in firing_audio(cfg):
        writer.line(text)
    writer.line('//Visual sockets')
    socket = magazines[0]['socket'] if magazines else 'jnt_magazine'
    writer.line(f'DefaultEjectMagazineSocketName = {socket}')
    writer.line(f'DefaultInsertMagazineSocketName = {socket}')
    writer.end()
    return writer.text()


def text_key(info):
    """SID stem the game reads the name and description from."""
    return info['cfg'].localization_sid.strip() or info.get('general_sid', info['sid'])


def image_reference(info, settings, family, token):
    from .inventory_images import image_asset
    if settings is None or getattr(settings, f'{family}_image', None) is None:
        return ''
    path = image_asset(info, token, family)
    return f"Texture2D'{path}.{path.rsplit('/', 1)[-1]}'"


def localization_entries(info):
    """Name and description entries in the mod text asset's {SID, LanguagesToLocalizedStrings} shape."""
    entries = []
    targets = ([] if getattr(info['cfg'], 'replace_base_weapon', False)
               else [(info['cfg'], text_key(info))])
    targets += [(item['settings'], f'Gun{info["weapon_id"]}_Mag{item["name"]}')
                for item in info.get('magazines', [])
                if item.get('settings') and not item['preinstalled'] and not item.get('existing_sid')]
    targets += [(item['settings'], item['sid']) for item in info.get('attachments', [])
                if not item.get('existing_sid')]
    for settings, sid in targets:
        sid = settings.localization_sid.strip() or sid
        if not SAFE_ID.fullmatch(sid):
            raise RuntimeError(f'Invalid localisation SID: "{sid}".')
        for suffix in ('name', 'description'):
            texts = {f'ELocalizationLanguage::{LANGUAGE_MEMBERS[entry.language]}':
                     getattr(entry, suffix).replace('\\n', '\n')
                     for entry in settings.texts if entry.language in LANGUAGE_MEMBERS
                     and getattr(entry, suffix).strip()}
            if texts:
                entry = {'SID': f'sid_items_{sid}_{suffix}', 'LanguagesToLocalizedStrings': texts}
                previous = next((value for value in entries if value['SID'] == entry['SID']), None)
                if previous and previous != entry:
                    raise RuntimeError(f'Conflicting text for {entry["SID"]}. Use distinct text keys.')
                if previous is None:
                    entries.append(entry)
    entries.extend(weapon_upgrades.localization_entries(info))
    return entries


def localization_json(info):
    entries = localization_entries(info)
    return json.dumps(entries, ensure_ascii=False, indent=2) + '\n' if entries else None


def cfg_files(info):
    """Return {path relative to the output folder: file text}."""
    name = info['weapon_id']
    weapon_distribution.load_defaults(info['cfg'])
    base = os.path.join('GameLite', 'ModGameData', info['mod'])
    files = {
        os.path.join(base, 'ItemPrototypes', f'{name}WeaponPrototypes.cfg'): weapon_prototypes(info),
        os.path.join(base, 'ItemPrototypes', f'{name}AttachPrototypes.cfg'): attach_prototypes(info),
        os.path.join(base, 'MeshPrototypes', f'{name}MeshPrototypes.cfg'): mesh_prototypes(info),
        os.path.join(base, 'WeaponData', 'CharacterWeaponSettingsPrototypes', 'PlayerWeaponSettingsPrototypes',
                     f'{name}PlayerWeaponSettingsPrototypes.cfg'): player_settings(info),
        os.path.join(base, 'WeaponData', 'WeaponAttributesPrototypes', 'PlayerWeaponAttributesPrototypes',
                     f'{name}PlayerWeaponAttributesPrototypes.cfg'): player_attributes(info),
        os.path.join(base, 'WeaponData', 'WeaponGeneralSetupPrototypes',
                     f'{name}WeaponGeneralSetupPrototypes.cfg'): general_setup(info),
    }
    replacement_path = os.path.join('GameLite', 'GameData', 'ItemPrototypes',
                                   f'{info["mod"]}_{info.get("project_id", name)}WeaponReplacement.cfg')
    files[replacement_path] = '// Generated by Arsenal. Base weapon replacement is disabled.\n'
    if getattr(info['cfg'], 'replace_base_weapon', False):
        path = os.path.join(base, 'ItemPrototypes', f'{name}WeaponPrototypes.cfg')
        files[replacement_path] = files[path]
        files[path] = '// Generated by Arsenal. Base weapon replacement; no additional weapon item.\n'
    files.update(weapon_upgrades.files(info))
    files.update(weapon_distribution.files(info))
    references = [item for item in info.get('attachments', []) if item.get('existing_sid')]
    writer = Writer()
    owner = f'{info["mod"]}/{info.get("project_id", name)}/compatibility'
    for item in references:
        writer.begin(item['sid'], '{bpatch}')
        writer.begin('FittingWeaponsSIDs', '{bpatch}')
        # [*] in a patch file overwrites the retail list from [0]; use this weapon's own keys.
        writer.line(f'{next(distribution_compose.patch_keys(owner))} = {info["sid"]}')
        writer.end()
        writer.end()
    files[os.path.join('GameLite', 'GameData', 'ItemPrototypes',
                       f'{info["mod"]}_{info.get("project_id", name)}AttachmentCompatibility.cfg')] = writer.text()
    localization = localization_json(info)
    if localization:
        files[os.path.join('Localization', f'{info["mod"]}-{name}-localization.json')] = localization
    return files


def write_cfg_files(context):
    info = build_context(context)
    if not info['output_root']:
        raise RuntimeError('Choose an output folder.')
    written = []
    for relative, text in cfg_files(info).items():
        path = os.path.join(info['output_root'], relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            with open(path, encoding='utf-8', newline='') as handle:
                current = handle.read() == text
        except FileNotFoundError:
            current = False
        if not current:
            with open(path, 'w', encoding='utf-8', newline='\n') as handle:
                handle.write(text)
        written.append(path)
    return written, info


def export_cfg_files(operator, context):
    """Write the CFG files and the localisation JSON, reporting problems on the operator."""
    written, info = write_cfg_files(context)
    cfg = info['cfg']
    if info.get('distribution_sources'):
        report(operator, {'INFO'}, 'Some NPC pools lack the template weapon; condition and spare ammo '
               'use that same template weapon in matching rank/difficulty reference loadouts.')
    if cfg.fire_modes & {'Automatic', 'Queue'} and not has_automatic_audio(cfg):
        report(operator, {'WARNING'}, 'This sound preset has no automatic-fire loop/break events; '
               'automatic/burst fire may play only its first shot. The one-shot sound was not changed.')
    from .inventory_images import stock_attachments
    for kind, _sid, settings in stock_attachments(cfg):
        if cfg.inventory_image and not settings.inventory_image:
            report(operator, {'WARNING'}, f'Stock {kind} has no aligned inventory layer; the donor overlay '
                   'and offsets can change the whole weapon icon scale. Render or select its image layer.')
    for item in info.get('attachments', []):
        if cfg.inventory_image and item.get('existing_sid') and not item['settings'].inventory_image:
            report(operator, {'WARNING'}, f'Referenced attachment "{item["name"]}" has no inventory layer, so it '
                   'will not appear on the weapon icon. Render or select its image layer.')
    if not info['magazines']:
        report(operator, {'WARNING'}, 'No separate magazine meshes found; magazine entries were skipped.')
    if cfg.replace_base_weapon:
        return written, info
    if not localization_entries(info):
        report(operator, {'WARNING'}, 'No weapon name entered; the game will show the raw SID.')
    elif not any(entry.language == 'en' and entry.name.strip() for entry in info['cfg'].texts):
        report(operator, {'WARNING'}, 'No English name entered; other languages fall back to English.')
    return written, info

class ARSENAL_OT_CfgApplyTemplate(bpy.types.Operator):
    bl_idname = 'object.arsenal_cfg_apply_template'
    bl_label = 'Reset Stats to Template'
    bl_description = 'Overwrite all weapon stats with the values of the chosen template weapon'

    def execute(self, context):
        apply_preset(context.scene.arsenal_cfg)
        return {'FINISHED'}


class ARSENAL_OT_CfgMagazineAdd(bpy.types.Operator):
    bl_idname = 'object.arsenal_cfg_magazine_add'
    bl_label = 'Add Magazine'
    bl_description = 'Add a magazine configuration; assign its full/empty meshes, capacity and optional text/images'

    def execute(self, context):
        cfg = context.scene.arsenal_cfg
        entry = cfg.magazines.add()
        entry.preinstalled = len(cfg.magazines) == 1
        entry.name = 'Default' if entry.preinstalled else f'Extra{len(cfg.magazines)}'
        cfg.active_magazine = len(cfg.magazines) - 1
        return {'FINISHED'}


class ARSENAL_OT_CfgMagazineRemove(bpy.types.Operator):
    bl_idname = 'object.arsenal_cfg_magazine_remove'
    bl_label = 'Remove Magazine'
    bl_description = 'Remove the selected magazine configuration, not its mesh objects or previously exported files'

    def execute(self, context):
        cfg = context.scene.arsenal_cfg
        if 0 <= cfg.active_magazine < len(cfg.magazines):
            cfg.magazines.remove(cfg.active_magazine)
            cfg.active_magazine = max(0, cfg.active_magazine - 1)
        return {'FINISHED'}


def fill_magazine_list(cfg, others):
    """Replace the magazine list with the magazines found among the extra meshes; returns how many."""
    cfg.magazines.clear()
    for found in detect_magazines(others):
        entry = cfg.magazines.add()
        entry.name = found['name']
        entry.full_object = found['full']
        entry.empty_object = found['empty']
        entry.preinstalled = found['preinstalled']
        entry.capacity = cfg.max_ammo
        if cfg.setup_template == 'TemplateSMG':
            entry.socket = 'jnt_clip_base'
    cfg.active_magazine = 0
    return len(cfg.magazines)


class ARSENAL_OT_CfgMagazineDetect(bpy.types.Operator):
    bl_idname = 'object.arsenal_cfg_magazine_detect'
    bl_label = 'Detect Magazines'
    bl_description = ('Replace the magazine list and its text/image settings using detected full/empty meshes; '
                      'the first detected magazine is marked preinstalled')

    def execute(self, context):
        try:
            rig, _backup, bone_joints, _plan = animation_export._build_static_plan(context)
            _main, _bones, others = static_mesh.classify_meshes(rig, context.scene, bone_joints)
        except Exception as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        count = fill_magazine_list(context.scene.arsenal_cfg, others)
        self.report({'INFO'}, f'Found {count} magazine(s).')
        return {'FINISHED'}


class ARSENAL_UL_CfgMagazines(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        layout.label(text=item.name, icon='MESH_CYLINDER')
        if getattr(item, 'use_existing', False):
            layout.label(text=item.existing_sid or 'Existing SID required')
        if getattr(item, 'preinstalled', False):
            layout.label(text='Preinstalled')


class ARSENAL_PT_CustomWeaponPanel(bpy.types.Panel):
    bl_label = '4. Create Your Custom Weapon'
    bl_idname = 'ARSENAL_PT_CustomWeaponPanel'
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'STALKER 2'
    bl_order = 4

    def draw(self, context):
        col = self.layout.column(align=True)
        col.label(text='Now add or edit your weapon,')
        col.label(text='and make your animation changes.')
        col.separator()
        col.label(text='Then set up its game stats below.')
        col.label(text='Export All writes the CFG files too.')


class _CfgSubPanel:
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'STALKER 2'
    bl_parent_id = 'ARSENAL_PT_CustomWeaponPanel'
    bl_options = {'DEFAULT_CLOSED'}

    def props(self, context, names):
        cfg = context.scene.arsenal_cfg
        col = self.layout.column(align=True)
        for name in names:
            col.prop(cfg, name)


class ARSENAL_OT_CfgClearText(bpy.types.Operator):
    bl_idname = 'object.arsenal_cfg_clear_text'
    bl_label = 'Clear Language'
    bl_description = ('Clear this item\'s name and description in the selected language; other languages remain; '
                      'does not remove translations already imported into ZoneKit')
    magazine_index: bpy.props.IntProperty(default=-1)
    attachment_index: bpy.props.IntProperty(default=-1)
    upgrade_index: bpy.props.IntProperty(default=-1)

    def execute(self, context):
        cfg = context.scene.arsenal_cfg
        if self.magazine_index >= 0:
            cfg = cfg.magazines[self.magazine_index]
        elif self.attachment_index >= 0:
            cfg = cfg.attachments[self.attachment_index]
        elif self.upgrade_index >= 0:
            cfg = cfg.upgrades[self.upgrade_index]
        for index, entry in enumerate(cfg.texts):
            if entry.language == cfg.text_language:
                cfg.texts.remove(index)
                break
        return {'FINISHED'}


def draw_localization(layout, settings, magazine_index=-1, attachment_index=-1, upgrade_index=-1, *, advanced=True):
    row = layout.row(align=True)
    row.prop(settings, 'text_language', text='')
    clear = row.operator('object.arsenal_cfg_clear_text', text='', icon='X')
    clear.magazine_index, clear.attachment_index = magazine_index, attachment_index
    clear.upgrade_index = upgrade_index
    layout.prop(settings, 'text_name')
    layout.prop(settings, 'text_description')
    if upgrade_index < 0 and advanced:
        layout.prop(settings, 'localization_sid')
    done = [entry.language for entry in settings.texts if entry.name.strip() or entry.description.strip()]
    if done:
        layout.label(text='Entered: ' + ', '.join(done))


class ARSENAL_OT_CfgAttachmentEdit(bpy.types.Operator):
    bl_idname = 'object.arsenal_cfg_attachment_edit'
    bl_label = 'Edit Custom Attachment'
    bl_description = 'Add or remove an attachment configuration without deleting its mesh objects'
    bl_options = {'REGISTER', 'UNDO'}
    remove: bpy.props.BoolProperty()

    @classmethod
    def description(cls, context, properties):
        if properties.remove:
            return ('Remove the selected attachment settings, not its mesh or exported files. '
                    'Installation upgrades are kept for review under Unlinked Attachment Upgrades.')
        return 'Add an attachment: reference an existing game item or assign a custom mesh and base behaviour'

    def execute(self, context):
        cfg = context.scene.arsenal_cfg
        if self.remove:
            if not 0 <= cfg.active_attachment < len(cfg.attachments):
                report(self, {'ERROR'}, 'Select a custom attachment to remove.')
                return {'CANCELLED'}
            from . import weapon_references
            attachment = cfg.attachments[cfg.active_attachment]
            removed = weapon_references.aliases(attachment)
            weapon_id = animation_export.weapon_name(context.scene)
            records = [{'settings': item, 'sid': item.existing_sid.strip() if item.use_existing
                        else f'Gun{weapon_id}_Attach{item.name}'} for item in cfg.attachments]
            local_values = [item.hide_default_mesh for item in cfg.attachments]
            local_values.extend(item.replace_default_mesh for item in cfg.upgrades)
            local_values.extend(item.attachments for item in cfg.upgrades if not item.allow_external)
            legacy_removed = set()
            for value in local_values:
                for ref in (ref.strip() for ref in value.split(',')):
                    matches = weapon_references.attachment_matches(records, ref, legacy=True)
                    if len(matches) == 1 and matches[0]['settings'] == attachment:
                        legacy_removed.add(ref)
            cfg.attachments.remove(cfg.active_attachment)
            for item in cfg.attachments:
                item.hide_default_mesh = ', '.join(
                    ref.strip() for ref in item.hide_default_mesh.split(',')
                    if ref.strip() and ref.strip() not in removed | legacy_removed)
            for item in cfg.upgrades:
                removed_refs = removed if item.allow_external else removed | legacy_removed
                removed_installation = any(value.strip() in removed_refs for value in item.attachments.split(','))
                for field in ('attachments', 'replace_default_mesh'):
                    field_refs = removed | legacy_removed if field == 'replace_default_mesh' else removed_refs
                    setattr(item, field, ', '.join(
                        ref.strip() for ref in getattr(item, field).split(',')
                        if ref.strip() and ref.strip() not in field_refs))
                if removed_installation and not item.attachments.strip():
                    item.has_mesh = True
            cfg.active_attachment = max(0, cfg.active_attachment - 1)
        else:
            item = cfg.attachments.add()
            used = {entry.name for entry in cfg.attachments if entry != item}
            index = 1
            while f'Attachment{index}' in used:
                index += 1
            item.name = f'Attachment{index}'
            cfg.active_attachment = len(cfg.attachments) - 1
        return {'FINISHED'}


class ARSENAL_OT_CfgUpgradeEdit(bpy.types.Operator):
    bl_idname = 'object.arsenal_cfg_upgrade_edit'
    bl_label = 'Edit Custom Upgrade Tree'
    bl_description = 'Edit only this weapon\'s custom upgrade settings; shared base-game upgrades are never modified'
    bl_options = {'REGISTER', 'UNDO'}
    upgrade_index: bpy.props.IntProperty(default=-1)
    confirm_removal: bpy.props.BoolProperty(default=False, options={'SKIP_SAVE'})
    action: bpy.props.EnumProperty(items=[
        ('ADD', 'Add Upgrade', 'Add a new upgrade based on the selected upgrade'),
        ('REMOVE', 'Remove Upgrade', 'Remove the selected upgrade; repair references to its ID afterwards'),
        ('RESET', 'Reset Tree to Template', 'Replace the custom tree, text and images with current template defaults'),
        ('ADD_EFFECT', 'Add Effect', 'Add an effect to the selected upgrade'),
        ('REMOVE_EFFECT', 'Remove Effect', 'Remove the selected effect from this upgrade'),
        ('CLEAR_IMAGE', 'Clear Image', 'Use the donor upgrade illustration instead of the selected image'),
        ('MOVE_FREE', 'Move to Free Position', 'Move this upgrade to the nearest unused technician-screen position'),
        ('ARRANGE', 'Arrange All', 'Keep valid slots and move overflow to free slots, using other weapon parts when needed'),
        ('PLACE', 'Place in Slot', 'Move the selected upgrade to this visible technician slot'),
    ])
    column: bpy.props.IntProperty(min=0, max=2)
    row: bpy.props.EnumProperty(items=[(value, value, '') for value in ('Top', 'Down')])

    @classmethod
    def description(cls, context, properties):
        return {
            'ADD': 'Create a gameplay upgrade without a mesh, then set its name, effects, price and requirements',
            'REMOVE': 'Remove the selected custom upgrade; update any prerequisites or exclusions referring to its ID',
            'RESET': 'Replace the custom tree, text and image assignments with current template defaults',
            'ADD_EFFECT': 'Add a base-game effect or a mod-owned numerical effect to this upgrade',
            'REMOVE_EFFECT': 'Remove the selected effect from this upgrade without modifying the base game',
            'CLEAR_IMAGE': 'Clear this upgrade illustration assignment and use the donor image on the next export',
            'MOVE_FREE': 'Move this upgrade to the nearest unused Column/Position in its weapon part so its dot '
                         'no longer overlaps another upgrade',
            'ARRANGE': 'Arrange all exported upgrades and modules into three-column grids. Overflow can move '
                       'to another weapon part. Effects, costs and relationships are kept; moved connectors are cleared',
            'PLACE': 'Move the selected upgrade to this slot; occupied slots remain visible but cannot be chosen',
        }[properties.action]

    def invoke(self, context, event):
        if self.action in ('RESET', 'ARRANGE') or (self.action == 'REMOVE' and self.confirm_removal):
            return context.window_manager.invoke_confirm(self, event)
        return self.execute(context)

    def execute(self, context):
        cfg = context.scene.arsenal_cfg
        index = self.upgrade_index if self.upgrade_index >= 0 else cfg.active_upgrade
        if self.action == 'ADD':
            donors = PRESETS[cfg.setup_template]['upgrades']
            template = (cfg.upgrades[index].template_sid if 0 <= index < len(cfg.upgrades)
                        else donors[0] if donors else '')
            if not template:
                report(self, {'ERROR'}, 'This weapon template has no technician upgrade donors.')
                return {'CANCELLED'}
            try:
                upgrade_editor.enable_upgrades(cfg)
            except RuntimeError as error:
                report(self, {'ERROR'}, str(error))
                return {'CANCELLED'}
        if cfg.keep_upgrades:
            report(self, {'ERROR'}, 'Uncheck Use Base Weapon Upgrade Tree before editing a custom tree.')
            return {'CANCELLED'}
        if self.action == 'RESET':
            weapon_upgrades.seed_tree(cfg)
        elif self.action == 'ARRANGE':
            try:
                count = weapon_upgrades.arrange_layout(cfg, upgrade_editor.layout_items(cfg))
            except RuntimeError as error:
                report(self, {'ERROR'}, str(error))
                return {'CANCELLED'}
            report(self, {'INFO'}, f'Arranged {count} upgrades; effects and requirements preserved.')
        elif self.action == 'ADD':
            used = {item.name for item in cfg.upgrades}
            index = 1
            while f'Upgrade{index}' in used:
                index += 1
            try:
                part, column, vertical = weapon_upgrades.free_layout_position(
                    upgrade_editor.layout_items(cfg), 'Barrel', False)
            except RuntimeError as error:
                report(self, {'ERROR'}, str(error))
                return {'CANCELLED'}
            item = cfg.upgrades.add()
            item.name, item.template_sid = f'Upgrade{index}', template
            item.target_part, item.horizontal, item.vertical = part, column, vertical
            cfg.active_upgrade = len(cfg.upgrades) - 1
            cfg.editor_tab = 'UPGRADES'
        elif not 0 <= index < len(cfg.upgrades):
            report(self, {'ERROR'}, 'Select a custom upgrade first.')
            return {'CANCELLED'}
        elif self.action == 'REMOVE':
            from . import weapon_references
            removed = cfg.upgrades[index]
            removed_refs = weapon_references.aliases(removed)
            cfg.upgrades.remove(index)
            for item in cfg.upgrades:
                for attr in ('required', 'blocking', 'interchangeable'):
                    values = [value.strip() for value in getattr(item, attr).split(',') if value.strip()]
                    setattr(item, attr, ', '.join(value for value in values if value not in removed_refs))
            cfg.active_upgrade = max(0, cfg.active_upgrade - 1)
        else:
            item = cfg.upgrades[index]
            if self.action == 'ADD_EFFECT':
                effect = item.effects.add()
                weapon_upgrades.effect_changed(effect, context)
                effect.custom = True
                item.active_effect = len(item.effects) - 1
            elif self.action == 'REMOVE_EFFECT':
                if not 0 <= item.active_effect < len(item.effects):
                    report(self, {'ERROR'}, 'Select an effect first.')
                    return {'CANCELLED'}
                item.effects.remove(item.active_effect)
                item.active_effect = max(0, item.active_effect - 1)
            elif self.action == 'CLEAR_IMAGE':
                from .inventory_images import assign_image
                assign_image(item, 'image', None)
            elif self.action == 'MOVE_FREE':
                others = [other for other in upgrade_editor.layout_items(cfg) if other != item]
                try:
                    column, vertical = weapon_upgrades.free_position(
                        others, item.target_part, item.modification, item.horizontal)
                except RuntimeError as error:
                    report(self, {'ERROR'}, str(error))
                    return {'CANCELLED'}
                item.horizontal, item.vertical = column, vertical
                item.connection_lines = ''
            elif self.action == 'PLACE':
                others = [other for other in upgrade_editor.layout_items(cfg) if other != item]
                position = SimpleNamespace(target_part=item.target_part, modification=item.modification,
                                           horizontal=self.column, vertical=self.row, name='', template_sid='')
                if any(first is position or second is position for first, second
                       in weapon_upgrades.layout_conflicts(cfg, [*others, position])):
                    report(self, {'ERROR'}, 'This slot is occupied. Choose a free slot or use Arrange All.')
                    return {'CANCELLED'}
                item.horizontal, item.vertical = self.column, self.row
                item.connection_lines = ''
        return {'FINISHED'}


class ARSENAL_UL_CfgUpgradeEffects(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        kind = weapon_upgrades.effect_type(item)
        label = weapon_upgrades.EFFECT_HELP[kind][0]
        if kind not in weapon_upgrades.NON_NUMERIC:
            suffix = '%' if item.percent else ''
            value = (f'{item.value_min:+g} to {item.value_max:+g}' if item.use_range else f'{item.value:+g}')
            label += f'  {value}{suffix}'
        layout.label(text=label)


class ARSENAL_UL_CfgReferenceChoices(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        layout.prop(item, 'selected', text=item.name)

    def filter_items(self, context, data, propname):
        flags = bpy.types.UI_UL_list.filter_items_by_name(
            self.filter_name, self.bitflag_filter_item, getattr(data, propname),
            reverse=self.use_filter_invert)
        return flags, []


class ARSENAL_OT_CfgReferences(bpy.types.Operator):
    bl_idname = 'object.arsenal_cfg_references'
    bl_label = 'Choose Parts or Upgrades'
    bl_description = 'Choose the parts or upgrades used by this setting'
    bl_options = {'REGISTER', 'UNDO'}
    attachment_index: bpy.props.IntProperty(default=-1)
    upgrade_index: bpy.props.IntProperty(default=-1)
    field: bpy.props.StringProperty()
    replace_links: bpy.props.BoolProperty(default=False, options={'SKIP_SAVE'})
    choices: bpy.props.CollectionProperty(type=ARSENAL_CfgReferenceChoice)
    active: bpy.props.IntProperty()
    external: bpy.props.StringProperty(
        name='Manual / External IDs',
        description='Advanced comma-separated IDs; unresolved existing entries are retained here, never discarded')

    @classmethod
    def description(cls, context, properties):
        if properties.field == 'attachments' and properties.replace_links:
            return ('Choose the attachment this upgrade should install instead of its saved installation links. '
                    'Its effects, price and other settings are kept.')
        return {
            'hide_default_mesh': 'Choose the parts that disappear when this attachment is fitted. '
                                 'You can select more than one, such as a barrel and handguard.',
            'replace_default_mesh': 'Choose the parts that disappear when this upgrade is installed. '
                                    'You can select more than one.',
            'required': 'Choose upgrades that must be installed before this upgrade becomes available.',
            'blocking': 'Choose upgrades that block installation. For swappable parts use '
                        'Shares installation slot with instead.',
            'interchangeable': 'Choose upgrades that share an installation slot with this upgrade.',
            'attachments': 'Choose the attachments this upgrade installs on the weapon.',
        }.get(properties.field, cls.bl_description)

    def owner(self, cfg):
        if self.upgrade_index >= 0:
            if self.attachment_index >= 0 or self.upgrade_index >= len(cfg.upgrades):
                raise RuntimeError('Select one valid upgrade first.')
            if self.field not in ('required', 'blocking', 'interchangeable', 'attachments', 'replace_default_mesh'):
                raise RuntimeError('Invalid upgrade reference field.')
            return cfg.upgrades[self.upgrade_index]
        if self.field != 'hide_default_mesh' or not 0 <= self.attachment_index < len(cfg.attachments):
            raise RuntimeError('Invalid attachment reference field.')
        return cfg.attachments[self.attachment_index]

    def invoke(self, context, event):
        from . import weapon_references as refs
        cfg = context.scene.arsenal_cfg
        try:
            owner = self.owner(cfg)
        except RuntimeError as exc:
            report(self, {'ERROR'}, str(exc))
            return {'CANCELLED'}
        old = ([] if self.replace_links else
               [value.strip() for value in getattr(owner, self.field).split(',') if value.strip()])
        dependency = self.field in ('required', 'blocking', 'interchangeable')
        hide = self.field in ('hide_default_mesh', 'replace_default_mesh')
        items = cfg.upgrades if dependency else cfg.attachments
        weapon_id = animation_export.weapon_name(context.scene)
        hide_selected = {}
        if hide:
            records = [{'settings': item, 'sid': item.existing_sid.strip() if item.use_existing
                        else f'Gun{weapon_id}_Attach{item.name}'} for item in items]
            for value in old:
                matches = refs.attachment_matches(records, value, legacy=True)
                if len(matches) == 1:
                    hide_selected[value] = matches[0]['settings']
        self.choices.clear()
        consumed = set()
        for item in items:
            if item == owner or (hide and item.use_existing):
                continue
            aliases = refs.aliases(item)
            if not dependency:
                sid = item.existing_sid.strip() if item.use_existing else f'Gun{weapon_id}_Attach{item.name}'
                aliases.add(sid)
                template = item.template_sid.strip()
                if template and sum(other.template_sid.strip() == template for other in items) == 1:
                    aliases.add(template)
            if hide:
                aliases.update(value for value, target in hide_selected.items() if target == item)
            elif self.field == 'attachments' and not owner.allow_external:
                aliases.update(value for value in old if refs.legacy_attachment_reference(item, value))
            selected = set(old) & aliases
            choice = self.choices.add()
            choice.name, choice.value = upgrade_editor.display_name(item), refs.token(item)
            choice.selected = bool(selected)
            consumed.update(selected)
        if dependency:
            for row in weapon_upgrades.DEFAULTS['templates'].get(cfg.setup_template, ()):
                choice = self.choices.add()
                choice.name = 'Base: ' + row['sid'].split('_Upgrade_', 1)[-1].replace('_', ' ')
                choice.value = row['sid']
                choice.selected = row['sid'] in old
                consumed.add(row['sid'])
        self.external = ', '.join(ref for ref in old if ref not in consumed)
        return context.window_manager.invoke_props_dialog(self, width=560)

    def draw(self, context):
        self.layout.template_list('ARSENAL_UL_CfgReferenceChoices', '', self, 'choices',
                                  self, 'active', rows=10)
        if context.scene.arsenal_cfg.advanced_editing:
            self.layout.prop(self, 'external')
            self.layout.label(text='Manual external attachment IDs require Allow External Attachment SIDs.', icon='INFO')
        elif self.external:
            self.layout.label(text='Additional saved references are preserved. Review them in Advanced Editing.', icon='INFO')

    def execute(self, context):
        from . import weapon_references as refs
        try:
            values = [choice.value for choice in self.choices if choice.selected]
            values.extend(refs.split(self.external, self.field))
            refs.split(', '.join(values), self.field)
            if self.replace_links and self.field == 'attachments' and not values:
                raise RuntimeError('Choose at least one attachment, or cancel to keep the saved installation.')
            setattr(self.owner(context.scene.arsenal_cfg), self.field, ', '.join(values))
            if self.replace_links and self.field == 'attachments':
                upgrade_editor.select_upgrade(context.scene.arsenal_cfg, self.upgrade_index)
        except (RuntimeError, IndexError) as exc:
            report(self, {'ERROR'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


def draw_references(layout, cfg, item, field, label, *, attachment_index=-1, upgrade_index=-1):
    from . import weapon_references as refs
    names = {alias: upgrade_editor.display_name(other) for other in (*cfg.attachments, *cfg.upgrades)
             for alias in refs.aliases(other)}
    selected = ', '.join(names.get(value.strip(), value.strip() if cfg.advanced_editing else 'Existing item')
                         for value in getattr(item, field).split(',') if value.strip()) or 'None'
    row = layout.row(align=True)
    row.label(text=f'{label}: {selected}')
    button = row.operator('object.arsenal_cfg_references', text='Select...', icon='DOWNARROW_HLT')
    button.attachment_index, button.upgrade_index = attachment_index, upgrade_index
    button.field = field
    button.replace_links = False


from . import weapon_references as _references
_DONOR_CHOICES = tuple((sid, f'{sid} ({kind})', f'Inherits native {kind} behaviour', index)
                      for index, (sid, kind) in enumerate(sorted(_references.DONORS.items())))


def _donor_choices(self, context):
    if context is None:
        return []
    cfg = context.scene.arsenal_cfg
    index = cfg.active_attachment if self.attachment_index < 0 else self.attachment_index
    if not 0 <= index < len(cfg.attachments):
        return []
    item = cfg.attachments[index]
    if item.kind in _references.FRAMEWORK_TEMPLATES:
        return []
    game = next(game for key, _label, game, _number in ATTACHMENT_KINDS if key == item.kind)
    return [choice for choice in _DONOR_CHOICES if _references.DONORS[choice[0]] == game
            or item.kind == 'internal']


class ARSENAL_OT_CfgDonor(bpy.types.Operator):
    bl_idname = 'object.arsenal_cfg_donor'
    bl_label = 'Select Behaviour Donor'
    bl_description = 'Choose a verified native behaviour donor matching the attachment Type'
    bl_options = {'REGISTER', 'UNDO'}
    bl_property = 'donor'
    attachment_index: bpy.props.IntProperty(default=-1)
    donor: bpy.props.EnumProperty(items=_donor_choices)

    def invoke(self, context, event):
        if self.attachment_index < 0:
            self.attachment_index = context.scene.arsenal_cfg.active_attachment
        if not 0 <= self.attachment_index < len(context.scene.arsenal_cfg.attachments):
            report(self, {'ERROR'}, 'Select a custom attachment first.')
            return {'CANCELLED'}
        item = context.scene.arsenal_cfg.attachments[self.attachment_index]
        if item.kind in _references.FRAMEWORK_TEMPLATES:
            report(self, {'INFO'}, 'This Type selects its PP Weapon Framework template automatically.')
            return {'CANCELLED'}
        choices = _donor_choices(self, context)
        if not choices:
            report(self, {'ERROR'}, 'No verified donors for this Type. Use Ammo & Magazines for '
                   'magazines, or explicitly supply an external behaviour SID.')
            return {'CANCELLED'}
        current = context.scene.arsenal_cfg.attachments[self.attachment_index].template_sid
        self.donor = current if any(choice[0] == current for choice in choices) else choices[0][0]
        context.window_manager.invoke_search_popup(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        cfg = context.scene.arsenal_cfg
        index = cfg.active_attachment if self.attachment_index < 0 else self.attachment_index
        if not 0 <= index < len(cfg.attachments) or not self.donor:
            report(self, {'ERROR'}, 'Select a custom attachment and a behaviour donor first.')
            return {'CANCELLED'}
        item = cfg.attachments[index]
        try:
            _references.validate_donor(item, self.donor)
        except RuntimeError as exc:
            report(self, {'ERROR'}, str(exc))
            return {'CANCELLED'}
        item.template_sid = self.donor
        return {'FINISHED'}


def draw_upgrades(layout, context):
    upgrade_editor.draw_upgrade(layout, context)


class ARSENAL_PT_CfgText(_CfgSubPanel, bpy.types.Panel):
    bl_label = 'Name & Description'
    bl_options = set()
    bl_order = 0

    def draw(self, context):
        cfg = context.scene.arsenal_cfg
        layout = self.layout
        if cfg.replace_base_weapon:
            layout.label(text='Original weapon name and description are retained.', icon='INFO')
            layout.label(text='The English name in Set Up still names this project and its assets.')
            return
        row = layout.row(align=True)
        row.prop(cfg, 'text_language', text='')
        clear = row.operator('object.arsenal_cfg_clear_text', text='', icon='X')
        clear.magazine_index, clear.attachment_index, clear.upgrade_index = -1, -1, -1
        col = layout.column(align=True)
        col.prop(cfg, 'text_name')
        col.prop(cfg, 'text_description')
        done = [entry.language for entry in cfg.texts if entry.name.strip() or entry.description.strip()]
        if done:
            layout.label(text='Entered: ' + ', '.join(code for code, _label, _desc in LANGUAGES if code in done))
        else:
            layout.label(text='Pick a language, then type a name and description.')
        if 'en' not in done:
            layout.label(text='Other languages fall back to English if no text is provided.', icon='INFO')
        layout.prop(cfg, 'localization_sid')


class ARSENAL_OT_CfgCopySID(bpy.types.Operator):
    bl_idname = 'object.arsenal_cfg_copy_sid'
    bl_label = 'Copy SID'
    bl_description = 'Copy the exact exported item SID for use in another mod or Blender project'

    sid: bpy.props.StringProperty()

    def execute(self, context):
        if not SAFE_ID.fullmatch(self.sid):
            report(self, {'ERROR'}, 'Cannot copy an empty or invalid item SID.')
            return {'CANCELLED'}
        context.window_manager.clipboard = self.sid
        report(self, {'INFO'}, f'Copied SID: {self.sid}')
        return {'FINISHED'}


def draw_item_sid(layout, label, sid):
    row = layout.row(align=True)
    row.label(text=f'{label}: {sid}')
    row.operator('object.arsenal_cfg_copy_sid', text='', icon='COPYDOWN').sid = sid


class ARSENAL_PT_CfgIdentity(_CfgSubPanel, bpy.types.Panel):
    bl_label = 'Weapon'
    bl_order = 1

    def draw(self, context):
        export = context.scene.arsenal_export
        cfg = context.scene.arsenal_cfg
        self.props(context, ('replace_base_weapon', 'cost', 'weight', 'durability', 'durability_per_shot'))
        if cfg.replace_base_weapon:
            self.layout.label(text=f'Replaces {base_weapon(cfg)}; no new weapon item.', icon='INFO')
        try:
            weapon_id, sid = weapon_names(context.scene, export, cfg)
            box = self.layout.box()
            draw_item_sid(box, 'Weapon SID', sid)
            box.label(text=f'Mod: {mod_name(export)}')
        except RuntimeError as error:
            self.layout.label(text=str(error), icon='ERROR')
        from . import inventory_images
        if context.scene.arsenal_inventory.source_scene is None:
            inventory_images.draw_images(self.layout, context)


class ARSENAL_PT_CfgDamage(_CfgSubPanel, bpy.types.Panel):
    bl_label = 'Damage & Range'
    bl_order = 2

    def draw(self, context):
        self.props(context, ('base_damage', 'armor_damage', 'armor_piercing', 'cover_piercing', 'base_bleeding',
                             'bleeding_chance', 'effective_distance', 'drop_off_distance',
                             'min_distance_modifier', 'projectile_drop_length', 'fire_loudness', 'base_comfort'))
        self.layout.label(text='Inventory stat bars (0-1)')
        self.props(context, ('ui_accuracy', 'ui_rate_of_fire', 'ui_handling', 'ui_damage', 'ui_range'))


class ARSENAL_PT_CfgHandling(_CfgSubPanel, bpy.types.Panel):
    bl_label = 'Handling & Fire'
    bl_order = 3

    def draw(self, context):
        cfg = context.scene.arsenal_cfg
        self.layout.label(text='Available Fire Modes')
        row = self.layout.row(align=True)
        for prop, mode in (('fire_mode_semi', 'SemiAutomatic'), ('fire_mode_burst', 'Queue'),
                           ('fire_mode_auto', 'Automatic')):
            checkbox = row.row(align=True)
            checkbox.enabled = len(cfg.fire_modes) > 1 or mode not in cfg.fire_modes
            checkbox.prop(cfg, prop)
        self.layout.separator()
        self.layout.label(text='Fire Mode Settings')
        self.layout.prop(cfg, 'active_fire_mode', text='')
        self.layout.prop(cfg, 'is_default_fire_mode')
        if cfg.active_fire_mode == 'Queue':
            self.layout.prop(cfg, 'burst_length')
        self.layout.prop(cfg, 'firing_sound_donor')
        if cfg.fire_modes & {'Automatic', 'Queue'} and not has_automatic_audio(cfg):
            self.layout.label(text='Select an automatic-capable firing sound (e.g. APB).', icon='ERROR')
        self.layout.label(text='Handling values are shared across fire modes')
        self.props(context, ('fire_interval', 'recoil_radius', 'recoil_recovery_delay', 'recoil_recovery_time',
                             'dispersion_radius', 'aiming_time',
                             'offset_aiming_time', 'lean_aiming_time', 'lean_restore_time',
                             'max_jam_chance', 'jam_chance_coef', 'jam_time'))


class ARSENAL_PT_CfgAmmo(_CfgSubPanel, bpy.types.Panel):
    bl_label = 'Ammo & Magazines'
    bl_order = 4

    def draw(self, context):
        cfg = context.scene.arsenal_cfg
        layout = self.layout
        self.props(context, ('max_ammo', 'caliber', 'dead_ammo_min', 'dead_ammo_max'))
        layout.label(text='Magazines (empty list = detect automatically)')
        row = layout.row()
        row.template_list('ARSENAL_UL_CfgMagazines', '', cfg, 'magazines', cfg, 'active_magazine', rows=3)
        side = row.column(align=True)
        side.operator('object.arsenal_cfg_magazine_add', icon='ADD', text='')
        side.operator('object.arsenal_cfg_magazine_remove', icon='REMOVE', text='')
        layout.operator('object.arsenal_cfg_magazine_detect', icon='VIEWZOOM')
        if 0 <= cfg.active_magazine < len(cfg.magazines):
            item = cfg.magazines[cfg.active_magazine]
            col = layout.column(align=True)
            col.prop(item, 'name')
            col.prop(item, 'use_existing')
            weapon_id = animation_export.weapon_name(context.scene)
            if item.use_existing:
                sid = item.existing_sid.strip()
            elif weapon_id and SAFE_ID.fullmatch(item.name):
                sid = magazine_sid({'weapon_id': weapon_id}, {'name': item.name})
            else:
                sid = ''
            if sid and SAFE_ID.fullmatch(sid):
                draw_item_sid(layout, 'Magazine SID', sid)
            else:
                layout.label(
                    text='Enter a valid existing SID.' if item.use_existing
                    else 'Set the English weapon name and a valid magazine ID to see its SID.',
                    icon='ERROR')
            if item.use_existing:
                col.prop(item, 'existing_sid')
                col.prop(item, 'socket')
            else:
                for name in ('full_object', 'empty_object', 'capacity'):
                    col.prop(item, name)
                col.prop(item, 'extra_weapon_sids')
            col.prop(item, 'preinstalled')
            if not item.use_existing and not item.preinstalled:
                col.prop(item, 'cost')
                col.prop(item, 'weight')
            for name in ('tactical_reload', 'full_reload'):
                col.prop(item, name)
            if item.use_existing:
                layout.label(text='Defined by the owning mod; it must support this weapon.')
                col.prop(item, 'full_object', text='Preview Full Mesh')
            elif not item.preinstalled:
                box = layout.box()
                box.label(text='Magazine Name & Description')
                draw_localization(box, item, magazine_index=cfg.active_magazine)
            from . import inventory_images
            inventory_images.draw_images(layout, context, cfg.active_magazine)


class ARSENAL_PT_CfgAttachments(_CfgSubPanel, bpy.types.Panel):
    bl_label = 'Attachments & Upgrades'
    bl_order = 5

    def draw(self, context):
        upgrade_editor.draw(self.layout, context)


class ARSENAL_PT_CfgTraders(_CfgSubPanel, bpy.types.Panel):
    bl_label = 'Trader Inventories'
    bl_parent_id = 'ARSENAL_PT_CfgAttachments'
    bl_order = 6

    @classmethod
    def poll(cls, context):
        return context.scene.arsenal_cfg.editor_tab == 'ECONOMY'

    def draw(self, context):
        cfg = context.scene.arsenal_cfg
        layout = self.layout
        if cfg.replace_base_weapon:
            layout.label(text='Base weapon stock is unchanged; custom attachments only.', icon='INFO')
        layout.prop(cfg, 'stock_custom_attachments')
        layout.prop(cfg, 'distribution_trader', text='')
        layout.prop(cfg, 'trader_enabled', text='Stock Custom Attachments' if cfg.replace_base_weapon
                    else 'Stocks this weapon')
        col = layout.column()
        col.enabled = cfg.trader_enabled
        col.prop(cfg, 'trader_chance')
        if not cfg.replace_base_weapon:
            for minimum, maximum in (('min_quantity', 'max_quantity'), ('min_condition', 'max_condition')):
                row = col.row(align=True)
                row.prop(cfg, f'trader_{minimum}')
                row.prop(cfg, f'trader_{maximum}')
            col.prop(cfg, 'trader_sell_unloaded')
        activation = weapon_distribution.trader_activation(cfg)
        if activation != 1:
            col.label(text=f'Existing stock-pool chance: {activation * 100:g}%', icon='INFO')
        if not cfg.replace_base_weapon:
            col.label(text=f'Effective stock chance: {cfg.trader_chance * activation:g}%')
        if cfg.stock_custom_attachments:
            col.label(text=f'Custom attachment chance: {cfg.trader_chance * activation / 2:g}%')
        if cfg.trader_min_quantity > cfg.trader_max_quantity:
            col.label(text='Minimum quantity exceeds maximum.', icon='ERROR')
        if cfg.trader_min_condition > cfg.trader_max_condition:
            col.label(text='Minimum condition exceeds maximum.', icon='ERROR')


class ARSENAL_PT_CfgNPCs(_CfgSubPanel, bpy.types.Panel):
    bl_label = 'NPC Inventories'
    bl_parent_id = 'ARSENAL_PT_CfgAttachments'
    bl_order = 7

    @classmethod
    def poll(cls, context):
        return context.scene.arsenal_cfg.editor_tab == 'ECONOMY'

    def draw(self, context):
        cfg = context.scene.arsenal_cfg
        layout = self.layout
        if cfg.replace_base_weapon:
            layout.label(text='Uses existing base weapon NPC distribution.', icon='INFO')
            return
        layout.prop(cfg, 'distribution_faction', text='')
        split = layout.split(factor=0.5)
        roles = weapon_distribution.available_roles(cfg.distribution_faction)
        for title, names in (('Roles', weapon_distribution.ROLES),
                             ('Ranks', [(rank, rank) for rank in weapon_distribution.RANKS])):
            col = split.column()
            col.label(text=title)
            for name, label in names:
                row = col.row(align=True)
                row.enabled = title == 'Ranks' or name in roles
                row.prop(cfg, f'npc_{name}_enabled', text=label)
                value = row.row(align=True)
                value.enabled = getattr(cfg, f'npc_{name}_enabled')
                value.prop(cfg, f'npc_{name}_percent', text='%')
        layout.label(text='Role % x rank % = weapon-pool share.', icon='INFO')
        layout.label(text='Template percentages approximate role/rank/difficulty pools.')
        layout.label(text=f'Slot: {weapon_distribution.slot(cfg)}; condition/ammo follow template.')


CLASSES = (
    ARSENAL_CfgText,
    ARSENAL_CfgReferenceChoice,
    ARSENAL_CfgMagazine,
    ARSENAL_CfgAttachment,
    ARSENAL_CfgUpgradeEffect,
    ARSENAL_CfgUpgrade,
    ARSENAL_AttachmentWizard,
    ARSENAL_CfgTrader,
    ARSENAL_CfgDistributionWeight,
    ARSENAL_CfgFaction,
    ARSENAL_WeaponCfg,
    *upgrade_editor.CLASSES,
    ARSENAL_OT_CfgClearText,
    ARSENAL_OT_CfgCopySID,
    ARSENAL_OT_CfgAttachmentEdit,
    ARSENAL_OT_CfgUpgradeEdit,
    ARSENAL_OT_CfgReferences,
    ARSENAL_OT_CfgDonor,
    ARSENAL_UL_CfgReferenceChoices,
    ARSENAL_UL_CfgUpgradeEffects,
    ARSENAL_PT_CustomWeaponPanel,
    ARSENAL_PT_CfgText,
    ARSENAL_OT_CfgApplyTemplate,
    ARSENAL_OT_CfgMagazineAdd,
    ARSENAL_OT_CfgMagazineRemove,
    ARSENAL_OT_CfgMagazineDetect,
    ARSENAL_UL_CfgMagazines,
    ARSENAL_PT_CfgIdentity,
    ARSENAL_PT_CfgDamage,
    ARSENAL_PT_CfgHandling,
    ARSENAL_PT_CfgAmmo,
    ARSENAL_PT_CfgAttachments,
    ARSENAL_PT_CfgTraders,
    ARSENAL_PT_CfgNPCs,
)
