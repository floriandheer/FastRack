"""Interpret current and historical FastRack folder names without touching disk."""
import re
from typing import Dict, Optional


class ProjectFolderParser:
    # Regex patterns for parsing folder names
    PATTERNS = {
        "GD": r'^(\d{4}-\d{2}-\d{2})_([^_]+)_(.+)$',
        "FX": r'^(\d{4}-\d{2}-\d{2})_(?:FX|CG)_([^_]+)_(.+)$',
        "Physical": r'^(\d{4}-\d{2}-\d{2})_3DPrint_([^_]+)_(.+)$',
        "Godot": r'^(\d{4}-\d{2}-\d{2})_Godot_([^_]+)_(.+)$',
        "TD": r'^(\d{4}-\d{2}-\d{2})_TD_([^_]+)_(.+)$',
        "Resolume": r'^(\d{4}-\d{2}-\d{2})_RS_([^_]+)_(.+)$',
        "Audio": r'^(\d{4}-\d{2}-\d{2})_([^_]+)_(.+)$',
        "Photo": r'^(\d{4}-\d{2}-\d{2})_([^_]+)_(.+)$'
    }

    @classmethod
    def _parse_audio_folder(cls, folder_name: str, is_personal: bool) -> Optional[Dict]:
        """Parse Audio folders.

        YYYY-MM-DD_PR_[Client_]Project   production
        YYYY-MM-DD_DJ_Name               DJ set / recording
        YYYY-MM-DD_[Client_]Project      older production folders without a tag
        """
        m = re.match(r'^(\d{4}-\d{2}-\d{2})_(.+)$', folder_name)
        if not m:
            return None
        date, rest = m.groups()

        ptype = "Audio-Production"
        tag = re.match(r'^(PR|DJ)_(.+)$', rest)
        if tag:
            ptype = "Audio-DJ" if tag.group(1) == "DJ" else "Audio-Production"
            rest = tag.group(2)

        if ptype == "Audio-DJ" or is_personal or "_" not in rest:
            client, project = "Personal", rest
        else:
            client, project = rest.split("_", 1)

        return {
            "date": date,
            "client": client,
            "project": project,
            "type": ptype,
            "is_personal": is_personal or client == "Personal",
        }

    @classmethod
    def _parse_folder_name(cls, folder_name: str, category: str) -> Optional[Dict]:
        """
        Parse folder name to extract project information.

        Args:
            folder_name: Folder name to parse
            category: Category from SCAN_DIRECTORIES

        Returns:
            Dictionary with date, client, project, type or None if not parseable
        """
        # Check if this is a personal or sandbox project
        is_personal = "_Personal" in category
        is_sandbox = "_Sandbox" in category

        # Extract physical subtype (Order, Product, Project) if present
        physical_subtype = ""
        if category.startswith("Physical_") and not is_personal:
            physical_subtype = category.split("_", 1)[1]  # "Order", "Product", "Project"

        base_category = category.replace("_Personal", "").replace("_Sandbox", "")
        # Normalize Physical subtypes back to "Physical" for pattern matching
        if base_category.startswith("Physical"):
            base_category = "Physical"

        # Visual: Try VJ pattern first, then VFX (CG_), then GD pattern
        if base_category == "Visual":
            # VJ pattern with client: YYYY-MM-DD_VJ_Client_Project
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_VJ_([^_]+)_(.+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal" if is_personal else match.group(2),
                    "project": match.group(3),
                    "type": "VJ",
                    "is_personal": is_personal
                }
            # VJ pattern without client: YYYY-MM-DD_VJ_Project
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_VJ_(.+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal",
                    "project": match.group(2),
                    "type": "VJ",
                    "is_personal": True
                }
            # FX pattern: YYYY-MM-DD_FX_Client_Project (also matches legacy _CG_)
            match = re.match(cls.PATTERNS["FX"], folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal" if is_personal else match.group(2),
                    "project": match.group(3),
                    "type": "FX",
                    "is_personal": is_personal
                }
            # FX/CG pattern without client: YYYY-MM-DD_FX_Project (for personal projects)
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_(?:FX|CG)_(.+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal",
                    "project": match.group(2),
                    "type": "FX",
                    "is_personal": True
                }
            # PG pattern with client: YYYY-MM-DD_PG_Client_Project
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_PG_([^_]+)_(.+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal" if is_personal else match.group(2),
                    "project": match.group(3),
                    "type": "PG",
                    "is_personal": is_personal
                }
            # PG pattern without client: YYYY-MM-DD_PG_Project
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_PG_(.+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal",
                    "project": match.group(2),
                    "type": "PG",
                    "is_personal": True
                }
            # GD pattern with explicit prefix and client: YYYY-MM-DD_GD_Client_Project
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_GD_([^_]+)_(.+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal" if is_personal else match.group(2),
                    "project": match.group(3),
                    "type": "GD",
                    "is_personal": is_personal
                }
            # GD pattern with explicit prefix, no client: YYYY-MM-DD_GD_Project
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_GD_(.+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal",
                    "project": match.group(2),
                    "type": "GD",
                    "is_personal": True
                }
            # GD pattern (legacy, no type prefix): YYYY-MM-DD_Client_Project
            match = re.match(cls.PATTERNS["GD"], folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal" if is_personal else match.group(2),
                    "project": match.group(3),
                    "type": "GD",
                    "is_personal": is_personal
                }

        # Physical: 3DPrint, Order, or Technical pattern
        elif base_category == "Physical":
            # New WC order pattern: YYYY-MM-DD_ClientCamel_OrderNumber
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_([A-Za-z][A-Za-z0-9]*)_(\d+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": match.group(2),
                    "project": f"Order_{match.group(3)}",
                    "type": "Physical",
                    "is_personal": False,
                    "physical_subtype": physical_subtype or "Order",
                    "woo_order_number": match.group(3),
                }
            # Renamed WC order pattern (via the app's Rename action):
            # YYYY-MM-DD_ClientCamel_FriendlyName_OrderNumber. Must come
            # after the strict 3-segment pattern above so unrenamed
            # canonical folders keep matching that one first.
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_([A-Za-z][A-Za-z0-9]*)_(.+)_(\d+)$', folder_name)
            if match and physical_subtype in ("Order", ""):
                return {
                    "date": match.group(1),
                    "client": match.group(2),
                    "project": match.group(3),
                    "type": "Physical",
                    "is_personal": False,
                    "physical_subtype": physical_subtype or "Order",
                    "woo_order_number": match.group(4),
                }
            # Legacy WC order pattern: Order_{order_number}_{customer_name}
            match = re.match(r'^Order_(\d+)_(.+)$', folder_name)
            if match:
                return {
                    "date": "",
                    "client": match.group(2),
                    "project": f"Order_{match.group(1)}",
                    "type": "Physical",
                    "is_personal": False,
                    "physical_subtype": physical_subtype or "Order",
                    "woo_order_number": match.group(1),
                }
            # Tagged folders: YYYY-MM-DD_<3DPrint|CNC|Technical|Arch>_[Client_]Project
            # Product folders use "alles3d" as implicit client; personal folders
            # have no client, so everything after the tag is the project name.
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_\s*(3DPrint|CNC|Technical|Arch)_(.+)$', folder_name)
            if match:
                date, kind, rest = match.groups()
                if physical_subtype == "Product":
                    client, project, personal = "alles3d", rest, False
                elif is_personal or "_" not in rest:
                    client, project, personal = "Personal", rest, True
                else:
                    client, project = rest.split("_", 1)
                    personal = False
                return {
                    "date": date,
                    "client": client,
                    "project": project,
                    "type": "Physical",
                    "is_personal": personal,
                    "physical_subtype": physical_subtype,
                    "physical_kind": kind,
                }

        # RealTime: Try various patterns
        elif base_category == "RealTime":
            # Full FX/CG pattern: YYYY-MM-DD_FX_Client_Project (also matches legacy _CG_)
            match = re.match(cls.PATTERNS["FX"], folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal" if is_personal else match.group(2),
                    "project": match.group(3),
                    "type": "RealTime",
                    "is_personal": is_personal
                }
            # Simple FX/CG pattern: YYYY-MM-DD_FX_ProjectName (no client)
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_(?:FX|CG)_(.+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal",
                    "project": match.group(2),
                    "type": "RealTime",
                    "is_personal": True
                }
            # Godot_ pattern
            match = re.match(cls.PATTERNS["Godot"], folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal" if is_personal else match.group(2),
                    "project": match.group(3),
                    "type": "Godot",
                    "is_personal": is_personal
                }
            # TD_ pattern
            match = re.match(cls.PATTERNS["TD"], folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal" if is_personal else match.group(2),
                    "project": match.group(3),
                    "type": "TD",
                    "is_personal": is_personal
                }
            # RS_ (Resolume) pattern
            match = re.match(cls.PATTERNS["Resolume"], folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal" if is_personal else match.group(2),
                    "project": match.group(3),
                    "type": "Resolume",
                    "is_personal": is_personal
                }
            # Simple: YYYY-MM-DD_ProjectName (no client)
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_(.+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal",
                    "project": match.group(2),
                    "type": "RealTime",
                    "is_personal": True
                }

        # Audio: production (PR) and DJ projects
        elif base_category.startswith("Audio"):
            return cls._parse_audio_folder(folder_name, is_personal)

        # Photo: Date_Location_Activity
        elif base_category == "Photo":
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_([^_]+)_(.+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal" if is_personal else "Photo",
                    "project": match.group(3),
                    "location": match.group(2),
                    "type": "Photo",
                    "is_personal": is_personal
                }
            # Fallback: no location separator found
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_(.+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal" if is_personal else "Photo",
                    "project": match.group(2),
                    "location": "",
                    "type": "Photo",
                    "is_personal": is_personal
                }

        # Web: Date_Client_Project (client) or just ProjectName (personal)
        elif base_category == "Web":
            # Client project: YYYY-MM-DD_Client_Project
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_([^_]+)_(.+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal" if is_personal else match.group(2),
                    "project": match.group(3),
                    "type": "Web",
                    "is_personal": is_personal
                }
            # Date_Project (no client)
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_(.+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal" if is_personal else "Web",
                    "project": match.group(2),
                    "type": "Web",
                    "is_personal": is_personal
                }
            # No date - personal project (just folder name)
            if is_personal:
                from datetime import date
                return {
                    "date": date.today().isoformat(),
                    "client": "Personal",
                    "project": folder_name,
                    "type": "Web",
                    "is_personal": True
                }

        return None
