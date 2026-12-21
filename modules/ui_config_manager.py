"""
UI Config Manager - JSON configuration persistence for FastRack.
"""


from shared_json_store import UnreadableJSON, read_json, write_json
from shared_logging import get_logger
from ui_pipeline_categories import APP_VERSION, DEFAULT_CONFIG_PATH

logger = get_logger("pipeline")


class ConfigManager:
    """Manages configuration settings for FastRack."""

    def __init__(self, config_path=DEFAULT_CONFIG_PATH):
        self.config_path = config_path
        self.config = self._load_config()

    def _load_config(self):
        """Load configuration from file or create default if not exists.

        A damaged file is kept as config.json.corrupt-<time> and replaced by
        the default. An unreadable one (locked) gives the default for this
        session, which is never saved over it: the file holds every tool's
        own arguments and environment variables.
        """
        try:
            loaded = read_json(self.config_path, default=None, valid=lambda d: isinstance(d, dict))
        except UnreadableJSON as e:
            logger.error(f"Error loading config: {e}")
            return self._create_default_config(save=False)
        if loaded is None:
            return self._create_default_config()
        return loaded

    def _create_default_config(self, save=True):
        """Create default configuration."""
        config = {
            "version": APP_VERSION,
            "last_main_tab": "creative",
            "last_category": "AUDIO",
            "scripts": {}
        }

        if save:
            self._save_config(config)
        return config

    def _save_config(self, config=None):
        """Save configuration to file."""
        if config is None:
            config = self.config

        try:
            write_json(self.config_path, config, indent=4)
            return True
        except Exception as e:
            logger.error(f"Error saving config: {e}")
            return False

    def get_script_config(self, category_key, script_key):
        """Get configuration for a specific script."""
        script_id = f"{category_key}_{script_key}"
        if script_id not in self.config.get("scripts", {}):
            self.config.setdefault("scripts", {})[script_id] = {
                "args": [],
                "env_vars": {},
                "last_run": None
            }
            self._save_config()
        return self.config["scripts"][script_id]

    def update_script_config(self, category_key, script_key, new_config):
        """Update configuration for a specific script."""
        script_id = f"{category_key}_{script_key}"
        self.config.setdefault("scripts", {})[script_id] = new_config
        return self._save_config()
