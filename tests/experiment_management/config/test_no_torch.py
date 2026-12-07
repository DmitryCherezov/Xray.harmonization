"""Пакет конфига не импортирует torch, lightning и ``utils`` (решение 2)."""

import json
import subprocess
import sys
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parents[3]

SCRIPT = """
import json, sys
from pathlib import Path
from experiment_management.config import ConfigParser
import experiment_management.config.blocks
import experiment_management.config.machine
config = ConfigParser().parse(Path(sys.argv[1]))
config.expand_runs()
banned = ("torch", "lightning", "pytorch_lightning", "torchvision", "utils")
loaded = sorted(m for m in sys.modules if m.split(".")[0] in banned)
print(json.dumps(loaded))
"""


def test_config_package_does_not_import_torch_lightning_or_utils():
    example = CODE_ROOT / "tests" / "fixtures" / "configs" / "valid" / "a1_e1_pean_tiny.yaml"
    result = subprocess.run(
        [sys.executable, "-c", SCRIPT, str(example)],
        cwd=CODE_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout.strip().splitlines()[-1]) == []
