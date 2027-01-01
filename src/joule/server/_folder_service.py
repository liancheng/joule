import asyncio as A
from collections.abc import Callable
from functools import cached_property, partial
from pathlib import Path

from lsprotocol import types as L

from joule.analysis.imports import ImportIndex
from joule.config import SourcesConfig

from ._progress import ProgressReporter, indexing_progress


class FolderService:
    folder: L.WorkspaceFolder
    index: ImportIndex | None

    _config: SourcesConfig

    # File events arrived while building the index.
    _pending_events: list[L.FileEvent]

    def __init__(self, folder: L.WorkspaceFolder, config: SourcesConfig):
        self.index = None
        self.folder = folder
        self._config = config
        self._pending_events = []

    @cached_property
    def progress_token(self) -> str:
        return f"joule/import-index/{self.folder.uri}"

    @cached_property
    def opened_root(self) -> Path:
        """The unresolved absolute root path editors sent for this workspace folder,

        Symlinks are not resolved, so that Joule works with symlinked workspace folders.
        """
        return Path.from_uri(self.folder.uri).absolute()

    @cached_property
    def root(self) -> Path:
        """The resolved absolute root path of this workspace folder."""
        return self.opened_root.resolve()

    async def start(self, parallel: bool, reporter: ProgressReporter) -> None:
        title = f"Indexing {self.folder.name}"

        async with indexing_progress(
            reporter, self.progress_token, title
        ) as on_progress:
            build: Callable = partial(
                ImportIndex.build_in_parallel if parallel else ImportIndex.build,
                root=self.root,
                config=self._config,
                on_progress=on_progress,
            )

            self.index = await A.to_thread(build)

            for event in self._pending_events:
                # Apply pending events arrived while building the index.
                self.on_file_event(event)

            self._pending_events.clear()

    def on_file_event(self, event: L.FileEvent):
        if self.index is None:
            self._pending_events.append(event)
        else:
            path = Path.from_uri(event.uri)

            if path.is_relative_to(self.opened_root) and self.opened_root != self.root:
                # Converts symlinked paths to their real paths, since source discovery
                # and import resolution do not follow symplinks.
                path = self.root.joinpath(path.relative_to(self.opened_root))

            match event.type:
                case L.FileChangeType.Created:
                    self.index.on_file_created(path)
                case L.FileChangeType.Changed:
                    self.index.on_file_changed(path)
                case L.FileChangeType.Deleted:
                    self.index.on_file_deleted(path)

    @property
    def ready(self) -> bool:
        return self.index is not None
