import sys
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parent.parent
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

import app as backend_app  # noqa: E402


def test_verified_hashed_asset_rules():
    manifest = {"assets/OverviewView-CdiFhXPY.js", "assets/index-wvtdoJ01.css"}

    assert backend_app._is_verified_hashed_asset("assets/OverviewView-CdiFhXPY.js", manifest) is True
    assert backend_app._is_verified_hashed_asset("/assets/index-wvtdoJ01.css", manifest) is True

    # Unhashed or non-manifest files must NOT receive immutable caching
    assert backend_app._is_verified_hashed_asset("assets/logo.png", manifest) is False
    assert backend_app._is_verified_hashed_asset("assets/Unknown-AbCdEf12.js", manifest) is False
    assert backend_app._is_verified_hashed_asset("index.html", manifest) is False
    assert backend_app._is_verified_hashed_asset("assets/data-12345678.json", manifest) is False


def test_hashed_asset_fallback_without_manifest():
    assert backend_app._is_verified_hashed_asset("assets/chunk-AbCd1234.js") is True
    assert backend_app._is_verified_hashed_asset("assets/sidebar-waves.png") is False
    assert backend_app._is_verified_hashed_asset("assets/favicon.ico") is False
