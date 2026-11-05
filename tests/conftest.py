import sys
from pathlib import Path

import pytest

# Ensure project root is in sys.path for all pytest runs
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(scope="session")
def train_db():
    train = ROOT / "data" / "train"
    if not (train / "data").is_dir():
        pytest.skip("data/train is missing")
    cache = ROOT / "outputs" / "plan_cache" / "train"
    built: dict[str, Path] = {}

    def get(biz: str) -> Path:
        if biz not in built:
            from src.agent.data_layer import prepare_split

            built.update(prepare_split(train, cache, [biz], workers=1))
        return built[biz]

    return get
