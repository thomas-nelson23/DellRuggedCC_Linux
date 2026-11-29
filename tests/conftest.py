import os
import sys
import tempfile
from pathlib import Path

# The hardware modules read DRCC_SYSFS_ROOT at import time, so point them at a
# fake tree before anything from the package is imported.
_tmp = Path(tempfile.mkdtemp(prefix="drcc-test-"))
os.environ["DRCC_SYSFS_ROOT"] = str(_tmp)
os.environ["XDG_STATE_HOME"] = os.environ["XDG_CONFIG_HOME"] = str(_tmp / "home")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from dellruggedcc import mock  # noqa: E402


@pytest.fixture(autouse=True)
def fake_hw():
    """A fresh fake Latitude 7230 for every test."""
    import shutil

    for child in _tmp.iterdir():
        shutil.rmtree(child) if child.is_dir() else child.unlink()
    mock.build(_tmp)
    return _tmp
