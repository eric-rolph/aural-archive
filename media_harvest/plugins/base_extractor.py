import abc
import importlib
import pkgutil
from pathlib import Path

class BaseExtractor(abc.ABC):
    """Abstract base class for all extraction plugins."""

    @classmethod
    def can_handle(cls, url: str) -> bool:
        """Return True if this extractor can handle the given URL scheme."""
        return False

    @abc.abstractmethod
    def extract(self, url: str, output_dir: str) -> dict:
        """Perform the extraction logic and return the result manifest."""
        pass

    @staticmethod
    def get_plugin(url: str):
        """Find the best-matching plugin for the given URL."""
        plugins_dir = Path(__file__).parent
        for (_, name, _) in pkgutil.iter_modules([str(plugins_dir)]):
            if name == "base_extractor": continue
            mod = importlib.import_module(f".{name}", package="media_harvest.plugins")
            for attr in dir(mod):
                cls = getattr(mod, attr)
                if isinstance(cls, type) and issubclass(cls, BaseExtractor) and cls != BaseExtractor:
                    if cls.can_handle(url):
                        return cls()
        return None
