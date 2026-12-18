import os
import sys
from contextlib import suppress
from pathlib import Path
from typing import Any, TypeVar, override
from unittest import mock

import pynvim as V
from lsprotocol.converters import get_converter

from tests import FakeWorkspaceTestCase
from tests.dsl import Provisionable

# The time that a test waits for Joule, in milliseconds.
TIMEOUT_MS = 20_000

T = TypeVar("T")


class NeovimTestCase(FakeWorkspaceTestCase):
    nvim: V.Nvim
    itest: V.api.nvim.LuaFuncs

    @override
    def setUp(self):
        super().setUp()

        # Sets up an ephemeral Neovim home.
        home = self.sandbox_root.joinpath(".nvim")
        env = {
            f"XDG_{name}_HOME": home.joinpath(name.lower()).as_posix()
            for name in ("CONFIG", "DATA", "STATE", "CACHE")
        }

        # Launches a headless Neovim instance with `itest.lua` loaded as `itest`.
        with mock.patch.dict(os.environ, env):
            runtimepath = Path(__file__).parent.as_posix()
            nvim_argv = ["nvim", "--embed", "--headless", "--clean", "-n", "-i", "NONE"]
            nvim_argv.extend(["-c", f"set runtimepath^={runtimepath}"])
            nvim_argv.extend(["-c", "lua itest = require('itest')"])

            self.nvim = V.attach(session_type="child", argv=nvim_argv)
            self.itest = self.nvim.lua.itest

            joule_bin = Path(sys.executable).with_name("joule").as_posix()
            self.itest.setup(joule_bin)

        def stop():
            # Ignores the `EOFError` caused by the broken pipe when the child `nvim` quits.
            with suppress(EOFError):
                self.nvim.quit()
            self.nvim.close()

        self.addCleanup(stop)

    def request(self, method: str, params: Any, result_type: type[T], default: T) -> T:
        conv = get_converter()
        result = self.itest.request(method, conv.unstructure(params), TIMEOUT_MS)
        return conv.structure(result or default, result_type)

    def index_workspace(self, *entries: Provisionable):
        # Provisions a fake workspace root marker.
        self.provision(self.dir(".git/"), *entries)

        self.nvim.command(f"cd {self.root}")
        self.nvim.command("enew")
        self.nvim.command("set filetype=jsonnet")

        self.assertTrue(
            self.itest.wait_attached(TIMEOUT_MS),
            "Joule did not attach.",
        )

        self.assertTrue(
            self.itest.wait_indexed(TIMEOUT_MS),
            f"Joule did not index {self.root}",
        )
