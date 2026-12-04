import os
import sys
from contextlib import contextmanager, suppress
from pathlib import Path
from textwrap import dedent
from typing import Any, override
from unittest import mock

import lsprotocol.types as L
import neovim as V
from lsprotocol import converters

from tests import FakeWorkspaceTestCase
from tests.dsl import FakeDocument

# The time that a test waits for Joule, in milliseconds.
TIMEOUT_MS = 20_000


class NeovimTestCase(FakeWorkspaceTestCase):
    nvim: V.Nvim

    @override
    def setUp(self):
        super().setUp()

        with self._ephermeral_nvim_home():
            self.nvim = V.attach(
                session_type="child",
                argv=["nvim", "--embed", "--headless", "--clean", "-n", "-i", "NONE"],
            )

        # Use the `joule` script of the virtual environment that runs the tests.
        joule_exec = Path(sys.executable).with_name("joule")
        self.nvim.exec_lua(
            dedent(
                """\
                vim.opt.runtimepath:prepend(...)
                joule_itest = require("joule_itest")
                """
            ),
            Path(__file__).with_name("nvim").as_posix(),
        )
        self.nvim.lua.joule_itest.setup([joule_exec.as_posix(), "serve"])

        self.addCleanup(self.stop_nvim)

    @contextmanager
    def _ephermeral_nvim_home(self):
        home = self.sandbox_root.joinpath(".nvim")
        env = {
            f"XDG_{name}_HOME": home.joinpath(name.lower()).as_posix()
            for name in ("CONFIG", "DATA", "STATE", "CACHE")
        }

        with mock.patch.dict(os.environ, env):
            yield

    def stop_nvim(self):
        # `pynvim.Nvim.quit()` sends `qa!` to Neovim running as a subprocess. This
        # causes an `EOFError` due to the broken pipe.
        with suppress(EOFError):
            self.nvim.quit()

        self.nvim.close()

    def edit(self, doc: FakeDocument) -> int:
        """Opens `doc`, and waits until Joule attached and indexed the workspace."""
        __tracebackhide__ = True

        self.nvim.command(f"edit {doc.path.as_posix()}")
        bufnr = self.nvim.current.buffer.number

        attached = self.nvim.lua.joule_itest.wait_attached(bufnr, TIMEOUT_MS)
        self.assertTrue(attached, f"Joule did not attach to {doc.path.name}")

        indexed = self.nvim.lua.joule_itest.wait_indexed(TIMEOUT_MS)
        self.assertTrue(indexed, f"Joule did not index {self.root}")

        return bufnr

    def request(self, nvim: V.Nvim, bufnr: int, method: str, params: Any) -> Any:
        """Sends an LSP request through the client of Neovim, and returns the result.

        An error response or a timeout raises `pynvim.NvimError`.
        """
        converter = converters.get_converter()
        return nvim.lua.joule_itest.request(
            bufnr, method, converter.unstructure(params), TIMEOUT_MS
        )

    def definition(
        self,
        bufnr: int,
        doc: FakeDocument,
        at: L.Position,
    ) -> list[L.Location]:
        params = L.TextDocumentPositionParams(L.TextDocumentIdentifier(doc.uri), at)
        result = self.request(self.nvim, bufnr, L.TEXT_DOCUMENT_DEFINITION, params)
        locations = converters.get_converter().structure(result or [], list[L.Location])

        # Neovim and Joule can encode the same file URI differently.
        return [L.Location(Path.from_uri(x.uri).as_uri(), x.range) for x in locations]
