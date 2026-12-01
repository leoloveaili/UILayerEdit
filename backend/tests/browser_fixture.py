"""Isolated browser contract fixture. No model requests go to a provider."""
import os
from pathlib import Path
from tempfile import mkdtemp

from backend.app import create_app
from backend.tests.test_w01 import Fixture

storage = Path(os.environ.get("GAMEUI_FIXTURE_DIR") or mkdtemp(prefix="gameui-browser-fixture-"))
app = create_app(storage, Fixture())
