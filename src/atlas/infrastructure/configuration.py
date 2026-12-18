"""Load and validate deployment YAML."""

import os
import re
from pathlib import Path

from atlas.core.config import AtlasConfig

_VARIABLE = re.compile(r"\$\{([A-Z_][A-Z_0-9]*)\}")


def load_config(path: Path) -> AtlasConfig:
    import yaml

    def resolve(value):
        if isinstance(value, dict):
            return {key: resolve(item) for key, item in value.items()}
        if isinstance(value, list):
            return [resolve(item) for item in value]
        if isinstance(value, str):

            def replace(match):
                name = match[1]
                if name not in os.environ:
                    raise ValueError(f"Missing environment variable {name!r}")
                return os.environ[name]

            return _VARIABLE.sub(replace, value)
        return value

    with path.open(encoding="utf-8") as stream:
        return AtlasConfig.model_validate(resolve(yaml.safe_load(stream)))
