"""
Pipeline Categories — single source of truth.

The ``CATEGORIES`` dict below carries everything the rest of the codebase needs
to know about a category and its subtypes:

  Category-level fields:
      color                — hex used in UI accents and chips
      emoji                — single-char display icon
      display_name         — human label for menus / headers
      description          — one-line description shown in some menus
      work_path_key        — argument for settings.get_work_path() / None
      category_scripts     — script entries shown at the category level in menus
      subtypes             — {key: subtype_dict}; empty for Data / Sandbox

  Script-level fields (entries inside category_scripts / subtype.scripts):
      key, name, module|url, description, icon
      context              — "project" if the tool runs against a selected
                             project (it is hidden from the category Tools panel
                             and surfaced in the project detail Actions section).
                             Omit for category-level / global tools.
      project_types        — optional list of project_type values to restrict a
                             project-context tool further. Empty/missing means
                             "any project under this category".
      platforms            — optional list of sys.platform values: the tool
                             only shows on those (e.g. ["win32"] when it
                             needs a Windows program). Omit for everywhere.
      show_in_tools        — False keeps a tool out of the sidebar Tools
                             panel (it's reached elsewhere, e.g. from a
                             Data Manager app card). Defaults to True.
      direct_run           — True when a click on its name runs it with the
                             last choices (--auto-run); its window is the
                             icon next to the name.
      job                  — a project-context tool that runs without a
                             window, in the bar at the bottom of the hub.
                             True, or "window" when it also has one: a
                             right-click opens it (--window). Such a tool
                             reports with shared_job.py. Without
                             a hub it opens its window or a console.
      applies_when         — optional predicate name (see PROJECT_ACTION_PREDICATES
                             in project_commands). Evaluated against the
                             resolved project folder; the action is hidden when
                             it returns False. Use for distinctions the project
                             schema doesn't capture (e.g. wordpress vs static).

  Subtype-level fields (keys that may be present on each subtype):
      display_name, emoji, description, scripts (menu items),
      tools_header (show the subtype's tools under its own header in the hub),
      title, tree_template, folder_prefix, project_type,
      legacy_project_types, autocomplete_category,
      work_path_category, software_defaults_args, software_chips,
      extra_fields, supports_personal, supports_sandbox,
      creates_specs_file, extension,
      workflow (the project's steps in order; the Selected Project panel
      shows which are done, read from the folder, and offers the next one
      as its main button - see project_workflow.py for the step fields)

  Note: the importer's regex patterns (ProjectImporter.PATTERNS) are NOT
  derived from this file — each subtype's parsing logic has multi-pattern
  procedural quirks for legacy folder names that don't fit one regex.

A subtype is "creative" (= shows up in the New Project flow) iff it has a
non-None ``tree_template``. Adding a category or subtype is a one-place edit.
Everything else (registries, color tables, regex tables, archive routing,
menu trees) is derived by the helpers at the bottom of this file.
"""

import os
from typing import Dict, List, Optional, Any, Tuple, Iterable

# ============================================================================
# DATA
# ============================================================================

def _confirm(key, name):
    return {"key": key, "name": name, "icon": "✓", "action": "confirm",
            "done_when": "manual", "allow_tick": True}


def _output(key, name, prerequisite, *folders, extensions="output", optional=False):
    return {"key": key, "name": name, "icon": "📁", "action": "open_folder",
            "folder": folders[0], "done_when": "output_files", "folders": folders,
            "extensions": extensions, "requires": (prerequisite,), "optional": optional}


CATEGORIES: Dict[str, Dict[str, Any]] = {
    "Visual": {
        "color": "#f97316",
        "emoji": "🎬",
        "display_name": "Visual",
        "description": "Visual effects, graphics and animation tools",
        "work_path_key": "Visual",
        "category_scripts": [
            {
                "key": "add_txt_to_metadata",
                "name": "Add Text to Image Metadata",
                "module": "PipelineScript_Visual_AddTxtToMetadata",
                "description": "Add text from matching .txt files to JPEG image metadata",
                "icon": "🏷",
            },
        ],
        "subtypes": {
            "GD": {
                "display_name": "Graphic Design",
                "emoji": "🖼️",
                "title": "Graphic Design Folder Structure",
                "tree_template": "visual_gd_structure.txt",
                "folder_prefix": "GD",
                "project_type": "Visual-Graphic Design",
                "workflow": [
                    _confirm("prepare", "Prepare design"),
                    _output("delivery", "Add delivery files", "prepare", "Outgoing"),
                ],
                "legacy_project_types": ["GD"],
                "autocomplete_category": "Visual",
                "work_path_category": "Visual",
                "software_defaults_args": ("Visual", "GD"),
                "software_chips": [
                    ("Houdini", "houdini", "20.5"),
                    ("Blender", "blender", "4.4"),
                    ("Fusion", "fusion", "19"),
                ],
                "extra_fields": [],
                "supports_personal": True,
                "supports_sandbox": True,
                "creates_specs_file": True,
                "extension": None,
                "scripts": [],
            },
            "FX": {
                "display_name": "Visual Effects",
                "emoji": "🎬",
                "title": "FX Folder Structure",
                "tree_template": "visual_fx_structure.txt",
                "folder_prefix": "FX",
                "project_type": "Visual-Visual Effects",
                "workflow": [
                    _confirm("prepare", "Prepare shot work"),
                    _output("delivery", "Add delivery files", "prepare", "Outgoing"),
                ],
                "legacy_project_types": ["FX", "VFX", "Visual-Computer Graphics"],
                "autocomplete_category": "Visual",
                "work_path_category": "Visual",
                "software_defaults_args": ("Visual", "FX"),
                "software_chips": [
                    ("Houdini", "houdini", "20.5"),
                    ("Blender", "blender", "4.4"),
                    ("Fusion", "fusion", "19"),
                ],
                "extra_fields": [],
                "supports_personal": True,
                "supports_sandbox": True,
                "creates_specs_file": True,
                "extension": None,
                "scripts": [],
            },
            "VJ": {
                "display_name": "Live Video",
                "emoji": "💫",
                "title": "Live Video Folder Structure",
                "tree_template": "visual_vj_structure.txt",
                "folder_prefix": "VJ",
                "project_type": "Visual-Live Video",
                "workflow": [
                    _confirm("prepare", "Prepare compositions"),
                    _output("delivery", "Add exports or final renders", "prepare",
                            "_Exports", "_Renders/Final"),
                ],
                "legacy_project_types": ["VJ", "Visual-VJ"],
                "autocomplete_category": "Visual",
                "work_path_category": "Visual",
                "software_defaults_args": ("Visual", "VJ"),
                "software_chips": [
                    ("Resolume", "resolume", "Arena 7"),
                    ("After Effects", "after_effects", "2024"),
                    ("TouchDesigner", "touchdesigner", ""),
                ],
                "extra_fields": [],
                "supports_personal": True,
                "supports_sandbox": True,
                "creates_specs_file": True,
                "extension": None,
                "scripts": [],
            },
            "PG": {
                "display_name": "Photogrammetry",
                "emoji": "📸",
                "title": "Photogrammetry Folder Structure",
                "tree_template": "visual_pg_structure.txt",
                "folder_prefix": "PG",
                "project_type": "Visual-Photogrammetry",
                "workflow": [
                    _confirm("prepare", "Prepare processed assets"),
                    _output("delivery", "Add delivery files", "prepare", "Outgoing"),
                ],
                "legacy_project_types": ["PG"],
                "autocomplete_category": "Visual",
                "work_path_category": "Visual",
                "software_defaults_args": ("Visual", "PG"),
                "software_chips": [
                    ("RealityCapture", "reality_capture", ""),
                    ("Houdini", "houdini", "20.5"),
                    ("Blender", "blender", "4.4"),
                ],
                "extra_fields": [],
                "supports_personal": True,
                "supports_sandbox": True,
                "creates_specs_file": True,
                "extension": None,
                "scripts": [],
            },
        },
    },
    "RealTime": {
        "color": "#06b6d4",
        "emoji": "⚡",
        "display_name": "Realtime",
        "description": "Real-time processing and performance tools",
        "work_path_key": "RealTime",
        "category_scripts": [
            {
                "key": "resolume_sync",
                "platforms": ["win32"],
                "name": "Resolume Sync",
                "module": "PipelineScript_RealTime_ResolumeSync",
                "description": "Push/pull Resolume Avenue folder between local PC and NAS",
                "icon": "🎛️",
            },
        ],
        "subtypes": {
            "Godot": {
                "display_name": "Godot",
                "emoji": "🔵",
                "title": "Godot Folder Structure",
                "tree_template": "realtime_godot_structure.txt",
                "folder_prefix": "Godot",
                "project_type": "Godot",
                "workflow": [
                    _confirm("prepare", "Prepare the project"),
                    _output("delivery", "Add a build or delivery", "prepare",
                            "Production/Exports/Builds", "_Delivery"),
                ],
                "legacy_project_types": [],
                "autocomplete_category": "RealTime",
                "work_path_category": "RealTime",
                "software_defaults_args": ("RealTime", "Godot"),
                "software_chips": [("Godot", "godot", "4.3")],
                "extra_fields": [
                    {
                        "kind": "combobox", "name": "platform", "label": "Platform",
                        "choices": ["PC/Desktop", "Mobile", "Web", "Console", "Multi-platform"],
                        "default_key": "platform", "default_fallback": "PC/Desktop",
                        "metadata_key": "platform", "width": 12,
                    },
                    {
                        "kind": "combobox", "name": "renderer", "label": "Renderer",
                        "choices": ["Forward+", "Mobile", "Compatibility"],
                        "default_key": "renderer", "default_fallback": "Forward+",
                        "metadata_key": "renderer", "width": 12,
                    },
                ],
                "supports_personal": True,
                "supports_sandbox": True,
                "creates_specs_file": True,
                "extension": None,
                "scripts": [],
            },
            "TD": {
                "display_name": "TouchDesigner",
                "emoji": "🔗",
                "title": "TouchDesigner Folder Structure",
                "tree_template": "realtime_touchdesigner_structure.txt",
                "folder_prefix": "TD",
                "project_type": "TD",
                "workflow": [
                    _confirm("prepare", "Prepare the network"),
                    _output("delivery", "Add exports or delivery", "prepare",
                            "Production/Exports", "_Delivery"),
                ],
                "legacy_project_types": [],
                "autocomplete_category": "RealTime",
                "work_path_category": "RealTime",
                "software_defaults_args": ("RealTime", "TD"),
                "software_chips": [
                    ("TouchDesigner", "touchdesigner", "2023.11760"),
                    ("Python", "python", "3.11"),
                ],
                "extra_fields": [
                    {
                        "kind": "combobox", "name": "resolution", "label": "Resolution",
                        "choices": ["1920x1080", "2560x1440", "3840x2160", "1280x720"],
                        "default_key": "resolution", "default_fallback": "1920x1080",
                        "metadata_key": "resolution", "width": 12,
                    },
                ],
                "supports_personal": True,
                "supports_sandbox": True,
                "creates_specs_file": True,
                "extension": None,
                "scripts": [],
            },
            "Resolume": {
                "display_name": "Resolume",
                "emoji": "🎞️",
                "title": "Resolume Folder Structure",
                "tree_template": "realtime_resolume_structure.txt",
                "folder_prefix": "RS",
                "project_type": "Resolume",
                "workflow": [
                    _confirm("prepare", "Prepare the project"),
                    dict(_confirm("verify", "Verify the setup"), requires=("prepare",)),
                ],
                "legacy_project_types": [],
                "autocomplete_category": "RealTime",
                "work_path_category": "RealTime",
                "software_defaults_args": ("RealTime", "Resolume"),
                "software_chips": [
                    ("Resolume", "resolume", "Arena 7"),
                    ("Houdini", "houdini", "20.5"),
                    ("Blender", "blender", "4.4"),
                    ("Affinity", "affinity", ""),
                ],
                "extra_fields": [],
                "supports_personal": True,
                "supports_sandbox": True,
                "creates_specs_file": True,
                "extension": None,
                "scripts": [],
            },
        },
    },
    "Audio": {
        "color": "#9333ea",
        "emoji": "🎵",
        "display_name": "Audio",
        "description": "Audio processing tools for DJs and producers",
        "work_path_key": "Audio",
        "category_scripts": [],
        "subtypes": {
            "DJ": {
                "display_name": "DJ",
                "emoji": "🎧",
                "title": "DJ Set Folder Structure",
                "tree_template": "audio_dj_structure.txt",
                "folder_prefix": "DJ",
                "project_type": "Audio-DJ",
                "legacy_project_types": [],
                "autocomplete_category": "Audio",
                "work_path_category": "Audio",
                "software_defaults_args": ("Audio",),
                "software_chips": [
                    ("Ableton", "ableton", "12"),
                    ("Traktor", "traktor", "4"),
                ],
                "extra_fields": [],
                "supports_personal": True,
                "supports_sandbox": True,
                "creates_specs_file": False,
                "extension": None,
                "scripts": [
                    {
                        "key": "sync_playlists",
                        "name": "Traktor Music Sync",
                        "module": "PipelineScript_Audio_TraktorSync",
                        "description": "Export iTunes playlists to Traktor DJ library, then import that library on another machine",
                        "icon": "💻",
                        "direct_run": True,
                        "mode_switch": True,
                    },
                    {
                        "key": "traktor_playlist_sync",
                        "name": "Traktor Playlist Sync",
                        "module": "PipelineScript_Audio_TraktorPlaylistSync",
                        "description": "Export native Traktor playlists/smart lists to a USB-ready file, then import and auto-merge on another machine",
                        "icon": "🗂️",
                        "direct_run": True,
                        "mode_switch": True,
                    },
                    {
                        "key": "traktor_drive_sync",
                        "name": "Traktor Drive Sync",
                        "module": "PipelineScript_Audio_TraktorDriveSync",
                        "description": "One button: copy music, XML and Traktor playlists to a drive, and import them on another machine with paths adjusted there",
                        "icon": "💾",
                        "direct_run": True,
                        "mode_switch": True,
                    },
                    {
                        "key": "poweramp_sync",
                        "name": "Sync to PowerAmp",
                        "module": "PipelineScript_Audio_PowerAmpSync",
                        "description": "Sync the MusicBee playlists and their music to PowerAmp on the phone",
                        "icon": "📱",
                        "direct_run": True,
                    },
                    {
                        "key": "traktor_stems",
                        "name": "Traktor Stems",
                        "module": "PipelineScript_Audio_TraktorStems",
                        "description": "Create stems for a playlist, re-link stems to their tracks, or clean up stem links and stem files - all in one place",
                        "icon": "🎚️",
                    },
                    {
                        "key": "import_recording",
                        "name": "Import Recording",
                        "module": "PipelineScript_Audio_ImportRecording",
                        "description": "Move a set from Audio/_REC into a new or existing DJ project, and publish it to HYPHEN-V in the same step",
                        "icon": "🎙️",
                    },
                    # The same two tools for the selected DJ project.
                    {
                        "key": "import_recording_here",
                        "name": "Import Recording",
                        "module": "PipelineScript_Audio_ImportRecording",
                        "description": "Move a set from Audio/_REC into this DJ project",
                        "icon": "🎙️",
                        "context": "project",
                        "project_types": ["Audio-DJ"],
                    },
                    {
                        "key": "publish_hyphenv",
                        "name": "Publish to HYPHEN-V",
                        "module": "PipelineScript_Business_Channels",
                        "script_args": ["--channel", "hyphenv"],
                        "description": "Link this project's _publish folder into the hyphen-v site (Business > Channels > HYPHEN-V)",
                        "icon": "🎧",
                        "context": "project",
                        "project_types": ["Audio-DJ"],
                    },
                ],
                "workflow": [
                    {"key": "record", "name": "Import the recording", "icon": "🎙️",
                     "action": "import_recording_here", "done_when": "dj_recording"},
                    {"key": "web_audio", "name": "Prepare web audio", "icon": "🎧",
                     "action": "open_folder", "folder": "_publish", "done_when": "dj_web_audio",
                     "requires": ("record",), "optional": True},
                    {"key": "publish", "name": "Link to HYPHEN-V", "icon": "🔗",
                     "action": "publish_hyphenv", "done_when": "hyphenv_published",
                     "requires": ("web_audio",), "verify_requires": True, "optional": True},
                ],
            },
            "PROD": {
                "display_name": "Production",
                "emoji": "🎛️",
                "title": "Audio Production Folder Structure",
                "tree_template": "audio_production_structure.txt",
                "folder_prefix": "PR",
                "project_type": "Audio-Production",
                "workflow": [
                    _confirm("mix", "Finish the mix"),
                    _output("delivery", "Add finished audio or delivery files", "mix",
                            "Finished", "Outgoing", extensions="audio"),
                ],
                "legacy_project_types": ["Audio"],
                "autocomplete_category": "Audio",
                "work_path_category": "Audio",
                "software_defaults_args": ("Audio",),
                "software_chips": [
                    ("Ableton", "ableton", "12"),
                    ("Reaper", "reaper", "7"),
                ],
                "extra_fields": [],
                "supports_personal": True,
                "supports_sandbox": True,
                "creates_specs_file": True,
                "extension": None,
                "scripts": [],
            },
        },
    },
    "Physical": {
        "color": "#ec4899",
        "emoji": "🔧",
        "display_name": "Physical",
        "description": "Physical workflow automation",
        "work_path_key": "Physical",
        "category_scripts": [],
        # Kinds of physical project, named by the tag in the folder name
        # (YYYY-MM-DD_<tag>_...) -> how they show on cards. They all share the
        # "Physical" project_type; only the label, icon and shade differ.
        "kinds": {
            "3DPrint": {"badge": "3D", "name": "3D Print", "icon": "🖨️"},
            "CNC": {"badge": "CNC", "name": "CNC", "icon": "⚙️"},
            "Technical": {"badge": "TECH", "name": "Technical", "icon": "🔩"},
            "Arch": {"badge": "ARCH", "name": "Architecture", "icon": "🏛️"},
        },
        "subtypes": {
            "Physical": {
                "display_name": "3D Print / Physical",
                "emoji": "🖨️",
                "title": "3D Printing Folder Structure",
                "tree_template": "physical_3dprint_structure.txt",
                "folder_prefix": "3DPrint",
                "project_type": "Physical",
                "legacy_project_types": [],
                "autocomplete_category": "Physical",
                "work_path_category": "Physical",
                "software_defaults_args": ("Physical",),
                "software_chips": [
                    ("Houdini", "houdini", "20.5"),
                    ("Blender", "blender", "4.4"),
                    ("FreeCAD", "freecad", ""),
                    ("Alibre", "alibre", ""),
                    ("Affinity", "affinity", ""),
                ],
                "extra_fields": [],
                "supports_personal": False,
                "supports_sandbox": False,
                "creates_specs_file": True,
                "extension": "folder_structure_extensions.physical:PhysicalExtension",
                "scripts": [
                    {
                        "key": "publish_photos_to_webshop",
                        "name": "Publish Photos to Webshop",
                        "module": "PipelineScript_Business_Channels",
                        "script_args": ["--channel", "webshop"],
                        "description": "Link Documentation/Product_Photo/Publish into the alles3d site (Business > Channels > Webshop): no copy, the project stays the original",
                        "icon": "🔗",
                        "context": "project",
                        "project_types": ["Physical"],
                        "applies_when": "physical_product",
                    },
                ],
                # Products have a separate photo publication path. Orders may
                # arrive with print files, and invoices can be filed at any time.
                "workflow": [
                    {"key": "model", "name": "Model", "icon": "📐",
                     "action": "open_folder", "folder": "Production",
                     "done_when": "physical_modelled", "optional_when": "physical_order",
                     "defer_when_optional": True,
                     "superseded_by": "outgoing"},
                    {"key": "outgoing", "name": "Print files to Outgoing", "icon": "🖨️",
                     "action": "open_folder", "folder": "Outgoing",
                     "done_when": "physical_outgoing", "requires": ("model",),
                     "requires_when": "!physical_order"},
                    {"key": "photos", "name": "Pick product photos", "icon": "📸",
                     "action": "open_folder", "folder": "Production/Documentation/Product_Photo",
                     "done_when": "product_photos_picked", "applies_when": "physical_product"},
                    {"key": "webshop", "name": "Link to webshop", "icon": "🔗",
                     "action": "publish_photos_to_webshop", "done_when": "webshop_published",
                     "applies_when": "physical_product", "requires": ("photos",),
                     "verify_requires": True},
                    {"key": "invoice", "name": "Invoice", "icon": "💳",
                     "action": "invoice", "done_when": "invoice_filed",
                     "applies_when": "client_work", "allow_tick": True, "available_archived": True},
                ],
            },
        },
    },
    "Photo": {
        "color": "#10b981",
        "emoji": "📷",
        "display_name": "Photo",
        "description": "Photography workflow automation",
        "work_path_key": "Photo",
        "category_scripts": [
            {
                "key": "import_from_card",
                "name": "Import from card",
                "module": "PipelineScript_Photo_ImportFromCard",
                "description": "Copy new shots from the camera card into the project: JPGs in the project folder, RAW (.NEF) in RAW",
                "icon": "📥",
                "context": "project",
            },
            {
                "key": "open_root_darktable",
                "name": "Open in Darktable",
                "module": "PipelineScript_Photo_OpenRootDarktable",
                "description": "Import the project's RAW folder (or, without one, the root folder) into Darktable and show it in the lighttable",
                "icon": "🎞️",
                "context": "project",
                "job": True,
            },
            {
                "key": "open_export",
                "name": "Open export in XnView MP",
                "module": "PipelineScript_Photo_OpenExport",
                "description": "Open the first picture of the project's _export folder in XnView MP",
                "icon": "🖼️",
                "context": "project",
                "job": True,
            },
            {
                "key": "edit_in_affinity",
                "name": "Edit in Affinity",
                "module": "PipelineScript_Photo_EditInAffinity",
                "description": "Put chosen pictures into the FD_StandardInsta Affinity template (one copy per picture in _aff) and open them; click Update in the Resource Manager, rescale, export",
                "icon": "🎨",
                "context": "project",
                "job": True,
            },
            {
                "key": "delete_rejected",
                "name": "Delete rejected photos",
                "module": "PipelineScript_Photo_DeleteRejected",
                "description": "Delete the photos you rejected in Darktable (the red cross): the RAW file, the JPG and everything else with the same name",
                "icon": "🗑️",
                "context": "project",
            },
            {
                "key": "raw_cleanup",
                "name": "RAW Cleanup",
                "module": "PipelineScript_Photo_RawCleanup",
                "description": "Delete orphaned RAW files that have no matching JPG in the same folder",
                "icon": "🧹",
                "context": "project",
            },
        ],
        "subtypes": {
            "Photo": {
                "display_name": "Photography",
                "emoji": "📸",
                "title": "Photo Folder Structure",
                "tree_template": "photo_structure.txt",
                "folder_prefix": None,
                "project_type": "Photo",
                "legacy_project_types": [],
                "autocomplete_category": None,
                "work_path_category": "Photo",
                "software_defaults_args": None,
                "software_chips": [],
                "extra_fields": [],
                "supports_personal": True,
                "supports_sandbox": True,
                "creates_specs_file": False,
                "extension": "folder_structure_extensions.photo:PhotoExtension",
                "scripts": [],
                "workflow": [
                    {"key": "import", "name": "Import from card", "icon": "📥",
                     "action": "import_from_card", "done_when": "photo_imported"},
                    {"key": "develop", "name": "Develop in Darktable", "icon": "🎞️",
                     "action": "open_root_darktable", "done_when": "photo_in_darktable",
                     "requires": ("import",), "optional": True, "allow_tick": True,
                     "superseded_by": "export"},
                    {"key": "export", "name": "Export to _export", "icon": "🎞️",
                     "action": "open_root_darktable", "done_when": "photo_exported",
                     "requires": ("import",)},
                    {"key": "invoice", "name": "Invoice", "icon": "💳",
                     "action": "invoice", "done_when": "invoice_filed",
                     "applies_when": "client_work", "allow_tick": True, "available_archived": True},
                ],
            },
        },
    },
    "Web": {
        "color": "#3b82f6",
        "emoji": "🌐",
        "display_name": "Web",
        "description": "Web development and publishing tools",
        "work_path_key": "Web",
        "category_scripts": [
            {
                "key": "backup_laragon",
                "platforms": ["win32"],
                "name": "Laragon Workspace Manager",
                "module": "PipelineScript_Web_LaragonWorkspace",
                "description": "Manage Laragon project junctions to work drive",
                "icon": "🔗",
            },
            {
                "key": "vitepress_dev",
                "name": "Dev Server",
                "module": "PipelineScript_Web_DevServer",
                "description": "Run `npm run docs:dev` in 02_Development and open the site in the browser",
                "icon": "▶️",
                "context": "project",
                "job": True,
                "applies_when": "vitepress",
            },
            {
                "key": "vitepress_build",
                "name": "Build",
                "module": "PipelineScript_Web_DevServer",
                "description": "Run `npm run docs:build` in 02_Development",
                "icon": "📦",
                "context": "project",
                "job": True,
                "applies_when": "vitepress",
                "script_args": ["--build"],
            },
            {
                "key": "publish_static",
                "name": "Publish",
                "module": "PipelineScript_Web_PublishStatic",
                "description": "Upload Staatic exports to FTP, sync DokuWiki, and verify dated backups",
                "icon": "🚀",
                "context": "project",
                "job": "window",
            },
            {
                "key": "website_backups",
                "name": "Backup Manager",
                "module": "PipelineScript_Web_Backups",
                "description": "Create, check and restore local website backups as separate copies",
                "icon": "🗂",
                "context": "project",
            },
            {
                "key": "devbackup_wordpress",
                "platforms": ["win32"],
                "name": "WP Backup",
                "module": "PipelineScript_Web_DevBackup",
                "description": "Backup/restore WordPress dev sites (files + DB) and Laragon environment",
                "icon": "💾",
                "context": "project",
                "applies_when": "wordpress",
            },
        ],
        "subtypes": {
            "Web": {
                "display_name": "Web Development",
                "emoji": "🌐",
                "title": "Web Folder Structure",
                "tree_template": "web_structure.txt",
                "folder_prefix": None,
                "project_type": "Web",
                "workflow": [
                    _confirm("prepare", "Prepare the site"),
                    dict(_confirm("verify", "Verify the site locally"), requires=("prepare",)),
                    _output("export", "Add a static export", "verify", "Publish",
                            extensions="html", optional=True),
                ],
                "legacy_project_types": [],
                "autocomplete_category": "Web",
                "work_path_category": "Web",
                "software_defaults_args": ("Web",),
                "software_chips": [
                    ("Wordpress", "wordpress", "6.7"),
                    ("Bricks", "bricks", "1.12"),
                    ("Vitepress", "vitepress", "1.6"),
                    ("Polygonjs", "polygonjs", "1.8"),
                ],
                "extra_fields": [
                    {
                        "kind": "text", "name": "website", "label": "Website URL",
                        "default_key": "website", "default_fallback": "",
                        "metadata_key": "website_url", "width": 30,
                    },
                ],
                "supports_personal": True,
                "supports_sandbox": True,
                "creates_specs_file": True,
                "extension": None,
                "scripts": [],
            },
        },
    },
    # The Overview board (qml_hub/overview.py): what you are working on,
    # across every category. No tools and no folder of its own.
    "Overview": {
        "color": "#6366f1",
        "emoji": "🧭",
        "display_name": "Overview",
        "description": "What you are working on, across every category: the projects you "
                       "starred and, automatically, the ones you worked on lately",
        "work_path_key": None,
        "category_scripts": [],
        "subtypes": {},
    },
    "Business": {
        "color": "#22c55e",
        "emoji": "💼",
        "display_name": "Business",
        "description": "Business and financial management tools",
        "work_path_key": None,
        "category_scripts": [
            {
                "key": "contacts",
                "name": "Contacts",
                "module": "PipelineScript_Business_Contacts",
                "description": "Customer directory — shares the contacts table with the Invoice Manager",
                "icon": "👤",
            },
        ],
        "subtypes": {
            # Where finished work leaves a project (shared_channels): one
            # window, opened on the channel clicked.
            "Channels": {
                "display_name": "Channels",
                "emoji": "📣",
                "description": "Publish finished work from projects to the websites and socials",
                "tools_header": True,
                "scripts": [
                    {
                        "key": f"channel_{key}",
                        "name": name,
                        "module": "PipelineScript_Business_Channels",
                        "description": description,
                        "icon": icon,
                        "script_args": ["--channel", key],
                    }
                    for key, name, icon, description in (
                        ("webshop", "Webshop", "🛒", "Product photos from Physical products on the alles3d site"),
                        ("portfolio", "Portfolio", "🖼️", "Renders from Visual projects on floriandheer.com"),
                        ("hyphenv", "HYPHEN-V", "🎧", "DJ sets on hyphen-v.com"),
                        ("social", "Social post", "📱", "Post images from photo shoots, ready to post"),
                    )
                ],
            },
            # Tools-only group (no tree_template / project_type): shown as its
            # own headed section in the Business tools list.
            "Inventory": {
                "display_name": "Inventory",
                "emoji": "📦",
                "description": "Stock and possessions tracking",
                "tools_header": True,
                "scripts": [
                    {
                        "key": "homebox",
                        "name": "Homebox",
                        "url": "http://169.254.132.127:3100/home",
                        "description": "Personal inventory management",
                        "icon": "📦",
                    },
                    {
                        "key": "inventree",
                        "name": "InvenTree",
                        "url": "http://169.254.132.127:8080/web/home",
                        "description": "Work inventory management",
                        "icon": "🏭",
                    },
                ],
            },
        },
    },
    "Data": {
        "color": "#ef4444",
        "emoji": "🗄️",
        "display_name": "Data Manager",
        "description": "Sync, back up and tidy personal libraries across devices",
        "work_path_key": None,
        "category_scripts": [
            {
                "key": "backup_musicbee",
                "show_in_tools": False,
                "name": "Sync to Cloud",
                "module": "PipelineScript_Audio_Backup",
                "description": "Backup MusicBee library to OneDrive, only transferring changed or new files",
                "icon": "☁️",
            },
            {
                "key": "musicbee_cleanup",
                "show_in_tools": False,
                "name": "MusicBee Cleanup",
                "module": "PipelineScript_Audio_MusicBeeCleanup",
                "description": "Fix dead and duplicate MusicBee playlist entries; report missing and duplicate library files",
                "icon": "🧹",
            },
            {
                "key": "open_syncthing",
                "show_in_tools": False,
                "name": "Syncthing",
                "module": "PipelineScript_Data_OpenSyncthing",
                "job": True,
                "description": "Open the Syncthing web UI, starting Syncthing in the background if it isn't running",
                "icon": "🔁",
            },
            {
                "key": "print_notes",
                "platforms": ["win32"],
                "show_in_tools": False,
                "name": "Print Notes",
                "module": "PipelineScript_Data_PrintNotes",
                "description": "Pick notes from the Obsidian vault (to-do lists) and print them on the receipt printer",
                "icon": "🧾",
            },
            {
                "key": "format_genres",
                "show_in_tools": False,
                "name": "Format Genres",
                "module": "PipelineScript_Audio_FormatGenres",
                "description": "Normalize clipboard genre strings to '; '-separated; auto-formats while open",
                "icon": "🏷",
            },
            {
                "key": "format_titles",
                "show_in_tools": False,
                "name": "Format Titles",
                "module": "PipelineScript_Audio_FormatTitles",
                "description": "Fix clipboard track/album titles to iTunes-style title case",
                "icon": "🔠",
            },
            {
                "key": "global_cleanup",
                "name": "Global Cleanup",
                "module": "PipelineScript_Global_Cleanup",
                "description": "Clean up temporary files and folders",
                "icon": "🧹",
            },
            {
                "key": "software_sync",
                "platforms": ["win32"],
                "show_in_tools": False,       # on the Software page
                "name": "Software Config Sync",
                "module": "PipelineScript_Global_SoftwareSync",
                "description": "Auto-detect software versions, back up/restore configs to NAS, and migrate configs to new versions",
                "icon": "🔄",
            },
            {
                "key": "software_launcher",
                "platforms": ["win32"],
                "show_in_tools": False,       # on the Software page
                "name": "Software Launcher",
                "module": "PipelineScript_Global_SoftwareLauncher",
                "description": "Download, update, and launch portable software tools from GitHub releases",
                "icon": "🚀",
            },
            {
                "key": "display_profiles",
                "platforms": ["win32"],
                "name": "Display Profiles",
                "module": "PipelineScript_Global_DisplayProfiles",
                "description": "See each monitor's calibration profile and age, save new Spyder calibrations under dated names, and switch back to older ones",
                "icon": "🖥",
            },
        ],
        # The software whose data runs through the sync pipeline. This only
        # seeds the Data Manager's data map on first run (shared_data_map);
        # after that the user edits the map in the UI and it lives in
        # <appdata>/data_map.json. Each entry lists the tools that move
        # that software's data between devices/instances.
        # A tool is referenced by (category, subtype or None, script key),
        # so it can live in any category (e.g. the Traktor and PowerAmp syncs
        # are under Audio > DJ). Sync helpers (Syncthing) are tools, not apps.
        # "launch" names the workstation_apps catalog entry the card's
        # header starts when clicked.
        "apps": [
            {
                "key": "musicbee",
                "launch": "MusicBee",
                "name": "MusicBee",
                "icon": "🐝",
                "description": "Music library and playlists",
                "tools": [
                    ("Data", None, "backup_musicbee"),
                    ("Audio", "DJ", "poweramp_sync"),
                    ("Data", None, "musicbee_cleanup"),
                    ("Data", None, "format_genres"),
                    ("Data", None, "format_titles"),
                ],
            },
            {
                "key": "obsidian",
                "launch": "Obsidian",
                "name": "Obsidian",
                "icon": "📓",
                "description": "Notes vault, synced with Syncthing",
                "tools": [
                    ("Data", None, "print_notes"),
                    ("Data", None, "open_syncthing"),
                ],
            },
            {
                "key": "traktor",
                "launch": "Traktor Pro",
                "name": "Traktor",
                "icon": "🎧",
                "description": "DJ collection, playlists and drives",
                "tools": [
                    ("Audio", "DJ", "sync_playlists"),
                    ("Audio", "DJ", "traktor_playlist_sync"),
                    ("Audio", "DJ", "traktor_drive_sync"),
                ],
            },
            {
                "key": "resolume",
                "launch": "Resolume",
                "name": "Resolume",
                "icon": "🎛️",
                "description": "Avenue folder between PC and NAS",
                # What the app works from rather than a collection of yours:
                # the data map's "Software setups" group (default: Collections).
                "group": "software",
                "tools": [
                    ("RealTime", None, "resolume_sync"),
                ],
            },
            {
                "key": "calibre",
                "launch": "Calibre",
                "name": "Calibre",
                "icon": "📚",
                "description": "E-book library",
                "tools": [],
            },
            {
                "key": "kiosk",
                "launch": "Kiosk",
                "name": "Kiosk",
                "icon": "🗃️",
                "description": "Asset library for DCC apps",
                "tools": [],
            },
        ],
        "subtypes": {},
    },
    "Sandbox": {
        "color": "#d29922",
        "emoji": "✍️",
        "display_name": "Sandbox",
        "description": "Quick, throwaway tools — capture an idea, draft, or note",
        # Resolved via a special case in ui_pipeline_categories._resolve_folder_path
        # (I:\_Sandbox), not the generic per-category work path.
        "work_path_key": None,
        "category_scripts": [
            {
                "key": "quick_write",
                "name": "Quick Write",
                "module": "PipelineScript_Write_QuickWrite",
                "job": True,
                "description": "Create a new dated document in I:\\_Sandbox\\Write and open it in LibreOffice Writer",
                "icon": "📝",
            },
            {
                "key": "open_obsidian",
                "name": "Obsidian",
                "module": "PipelineScript_Write_OpenObsidian",
                "job": True,
                "description": "Launch Obsidian (reopens your last vault)",
                "icon": "📓",
            },
            {
                "key": "receipts",
                "platforms": ["win32"],
                "name": "Receipts",
                "module": "PipelineScript_Sandbox_Receipts",
                "description": "Print fun receipts on the Epson ticket printer (Grondwet, Drankenhandel Bontinck, ...)",
                "icon": "🧾",
            },
        ],
        "subtypes": {},
    },
}


# Tools that were in another place before: old reference -> new one, both as saved in the data map and in "Run again"
# ([CATEGORY, SUBTYPE or None, key]).
MOVED_TOOLS = {
    ("DATA", None, "poweramp_sync"): ("AUDIO", "DJ", "poweramp_sync"),
    ("PHOTO", None, "open_export_irfanview"): ("PHOTO", None, "open_export"),
}


# ============================================================================
# DERIVED HELPERS
# ============================================================================

def current_tool_ref(ref):
    """A saved reference to a tool, with the place that tool has now."""
    return list(MOVED_TOOLS.get(tuple(ref), ref)) if isinstance(ref, (list, tuple)) and all(isinstance(r, (str, type(None))) for r in ref) else ref


# Categories that own at least one folder-creator subtype
_CREATIVE_KEYS = ("Visual", "RealTime", "Audio", "Physical", "Photo", "Web")


def category(name: str) -> Optional[Dict[str, Any]]:
    """Return the raw category dict, or None if unknown."""
    return CATEGORIES.get(name)


def all_category_keys() -> List[str]:
    return list(CATEGORIES.keys())


def creative_categories() -> List[str]:
    """Categories that show up in the New Project flow."""
    return list(_CREATIVE_KEYS)


def is_creative_category(name: str) -> bool:
    return name in _CREATIVE_KEYS


def is_creative_subtype(category_name: str, subtype: str) -> bool:
    """A subtype is creative iff it has a tree_template wired up."""
    cat = CATEGORIES.get(category_name)
    if not cat:
        return False
    sub = cat.get("subtypes", {}).get(subtype)
    return bool(sub and sub.get("tree_template"))


def get_subtypes(category_name: str) -> List[str]:
    """All subtype keys for a category (including non-creative ones)."""
    cat = CATEGORIES.get(category_name)
    return list(cat.get("subtypes", {}).keys()) if cat else []


def get_creative_subtypes(category_name: str) -> List[str]:
    """Subtype keys that have a folder template wired up."""
    cat = CATEGORIES.get(category_name)
    if not cat:
        return []
    return [k for k, v in cat["subtypes"].items() if v.get("tree_template")]


def has_multiple_creative_subtypes(category_name: str) -> bool:
    return len(get_creative_subtypes(category_name)) > 1


def subtype_manifest(category_name: str, subtype: str) -> Optional[Dict[str, Any]]:
    """Return a flat manifest dict for the folder-creator (subtype + category injected).

    The dict carries both subtype-level fields and the parent category key
    under ``category``, matching the shape that GenericFolderStructureCreator
    expects.
    """
    cat = CATEGORIES.get(category_name)
    if not cat:
        return None
    sub = cat.get("subtypes", {}).get(subtype)
    if not sub:
        return None
    merged = dict(sub)
    merged["key"] = subtype
    merged["category"] = category_name
    merged["icon"] = sub.get("emoji", "")
    return merged


def subtype_display_name(subtype: str) -> str:
    """Look up the display name for a subtype by key (across all categories)."""
    for cat in CATEGORIES.values():
        sub = cat.get("subtypes", {}).get(subtype)
        if sub:
            return sub.get("display_name", subtype)
    return subtype


def category_color(name: str) -> str:
    cat = CATEGORIES.get(name)
    return cat["color"] if cat else "#6b7280"


def category_emoji(name: str) -> str:
    cat = CATEGORIES.get(name)
    return cat["emoji"] if cat else ""


def category_display_name(name: str) -> str:
    cat = CATEGORIES.get(name)
    return cat["display_name"] if cat else name


# ---- project_type lookups (with legacy alias support) ----

def _shade_for_subtype(base_hex: str, position: int, count: int) -> str:
    """Spread a category's subtypes around its colour so each one is recognisable.

    Subtype ``position`` of ``count`` gets its hue rotated by up to +-32 degrees
    (and alternating lightness), staying in the category's colour family.
    A single-subtype category keeps its colour unchanged.
    """
    if count <= 1:
        return base_hex
    import colorsys
    r, g, b = (int(base_hex[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, l, sat = colorsys.rgb_to_hls(r, g, b)
    step = min(36.0, 64.0 / (count - 1))
    h = (h + (position - (count - 1) / 2) * step / 360.0) % 1.0
    l = min(0.7, max(0.3, l + (0.05 if position % 2 else -0.05)))

    def luminance(rgb):
        lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    # Cards put white text on this colour: darken until the contrast is readable
    rgb = colorsys.hls_to_rgb(h, l, sat)
    while l > 0.2 and 1.05 / (luminance(rgb) + 0.05) < 4.5:
        l -= 0.02
        rgb = colorsys.hls_to_rgb(h, l, sat)
    return "#{:02x}{:02x}{:02x}".format(*(round(c * 255) for c in rgb))


def _build_project_type_index() -> Dict[str, Dict[str, Any]]:
    """Map project_type strings (canonical + legacy aliases) to display info.

    ``color`` is the subtype colour (a shade of the category colour when the
    category has several subtypes, or the subtype's own ``color`` if set);
    ``badge`` is the short tag (e.g. "DJ", "PR") shown on cards when the
    category has several subtypes.
    """
    index: Dict[str, Dict[str, Any]] = {}
    for cat_name, cat in CATEGORIES.items():
        typed = [(k, v) for k, v in cat.get("subtypes", {}).items() if v.get("project_type")]
        for position, (sub_key, sub) in enumerate(typed):
            pt = sub.get("project_type")
            multi = len(typed) > 1
            entry = {
                "icon": sub.get("emoji", ""),
                "name": sub.get("display_name", sub_key),
                "color": sub.get("color") or _shade_for_subtype(cat["color"], position, len(typed)),
                "badge": (sub.get("folder_prefix") or sub_key) if multi else "",
                "category_color": cat["color"],
                "category": cat_name,
                "subtype": sub_key,
                "canonical": pt,
            }
            index[pt] = entry
            for alias in sub.get("legacy_project_types", []):
                # Aliases point at the same display info as their canonical
                index[alias] = entry
    # Also accept the bare category name as a project_type fallback
    for cat_name, cat in CATEGORIES.items():
        if cat_name not in index:
            index[cat_name] = {
                "icon": cat["emoji"],
                "name": cat["display_name"],
                "color": cat["color"],
                "badge": "",
                "category_color": cat["color"],
                "category": cat_name,
                "subtype": None,
                "canonical": cat_name,
            }
    return index


_PROJECT_TYPE_INDEX = _build_project_type_index()


def kind_style(category: str, kind: str) -> Optional[Dict[str, str]]:
    """{badge, name, icon, color} for a project kind within a category (e.g.
    Physical/CNC), or None when the category defines no such kind."""
    cat = CATEGORIES.get(category) or {}
    kinds = list(cat.get("kinds", {}))
    if kind not in kinds:
        return None
    return {
        **cat["kinds"][kind],
        "color": _shade_for_subtype(cat["color"], kinds.index(kind), len(kinds)),
    }


def project_type_info(project_type: str) -> Dict[str, Any]:
    """Return {icon, name, color, category, subtype, canonical} for any
    project_type string (canonical or legacy alias). Falls back to a generic
    entry for unknown types."""
    return _PROJECT_TYPE_INDEX.get(project_type, {
        "icon": "📁",
        "name": project_type,
        "color": "#6b7280",
        "category": None,
        "subtype": None,
        "canonical": project_type,
    })


def archive_category(project_type: str) -> Optional[str]:
    """Map any project_type (canonical or legacy) to its category name."""
    info = _PROJECT_TYPE_INDEX.get(project_type)
    return info["category"] if info else None


def all_creative_subtype_pairs() -> List[Tuple[str, str]]:
    """All (category, subtype) pairs that have a folder template."""
    pairs: List[Tuple[str, str]] = []
    for cat_name, cat in CATEGORIES.items():
        for sub_key, sub in cat.get("subtypes", {}).items():
            if sub.get("tree_template"):
                pairs.append((cat_name, sub_key))
    return pairs


def all_legacy_aliases() -> Dict[str, str]:
    """{legacy_project_type → canonical_project_type}."""
    out: Dict[str, str] = {}
    for cat in CATEGORIES.values():
        for sub in cat.get("subtypes", {}).values():
            pt = sub.get("project_type")
            if not pt:
                continue
            for alias in sub.get("legacy_project_types", []):
                out[alias] = pt
    return out


# ---- user overrides (Rack Settings > Pipeline) ----
#
# The values above are what FastRack ships with. pipeline_layout holds the
# user's renames / icons / colours; they are applied onto CATEGORIES here so
# everything derived from it (menus, colour tables, project_type_info) shows
# them. The shipped values stay available through category_default().

_LABEL_FIELDS = ("display_name", "emoji", "color")
_SHIPPED: Dict[str, Dict[str, str]] = {
    name: {f: cat[f] for f in _LABEL_FIELDS} for name, cat in CATEGORIES.items()
}


def category_default(name: str, field: str) -> str:
    """The shipped display_name / emoji / color of a category."""
    return _SHIPPED.get(name, {}).get(field, "")


def apply_label_overrides(overrides: Dict[str, Dict[str, str]]) -> None:
    """Set every category's display_name / emoji / color to its shipped
    value, then apply ``overrides`` ({category: {field: value}}), and
    rebuild the project_type index that copies them."""
    global _PROJECT_TYPE_INDEX
    for name, cat in CATEGORIES.items():
        cat.update(_SHIPPED[name])
        for field, value in (overrides.get(name) or {}).items():
            if field in _LABEL_FIELDS and value:
                cat[field] = value
    _PROJECT_TYPE_INDEX = _build_project_type_index()


def _apply_saved_overrides() -> None:
    try:
        import pipeline_layout
        apply_label_overrides(pipeline_layout.label_overrides(pipeline_layout.current_layout()))
    except Exception:  # a broken layout file must never stop FastRack starting
        import logging
        logging.getLogger("pipeline").exception("Could not apply the pipeline layout")


_apply_saved_overrides()
