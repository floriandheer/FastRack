"""
Settings that belong to one category, shown in that category's own
settings window (gear button under the category's tools, or right-click
the category button in the hub).

To give a category a setting, add a SettingField to CATEGORY_SETTINGS under
the category's hub key (upper case). Values are stored by RackSettings in
rack_config.json, in a section named after the category in lower case:
``{"photo": {"affinity_template": "..."}}``. An empty value means "use the
default"; ``default`` computes what that default is, for display.
"""

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

FILE = "file"
FOLDER = "folder"
TEXT = "text"


@dataclass(frozen=True)
class SettingField:
    key: str
    label: str
    kind: str = TEXT
    help: str = ""
    filetypes: Tuple[Tuple[str, str], ...] = ()
    # RackSettings -> the value used when the setting is left empty.
    default: Optional[Callable[[object], str]] = None


CATEGORY_SETTINGS: Dict[str, List[SettingField]] = {
    "PHOTO": [
        SettingField(
            key="affinity_template",
            label="Affinity template",
            kind=FILE,
            help=("Master document that \"Edit in Affinity\" copies into a project's _aff "
                  "folder, one per picture. Its photo must be a linked image."),
            filetypes=(("Affinity documents", "*.af"), ("All files", "*.*")),
            default=lambda s: s.default_affinity_template(),
        ),
    ],
}


def fields_for(category_key: str) -> List[SettingField]:
    """The settings a category offers; empty when it has none."""
    return CATEGORY_SETTINGS.get((category_key or "").upper(), [])


def has_settings(category_key: str) -> bool:
    return bool(fields_for(category_key))
