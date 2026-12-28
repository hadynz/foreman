"""Read a deployed store without migrating or changing it."""
from factory.config import Settings
from factory.modules import browser_enabled

print("on" if browser_enabled(Settings.from_env().data_dir) else "off")
