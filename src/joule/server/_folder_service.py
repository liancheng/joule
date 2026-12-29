import asyncio as A
from collections.abc import Callable
from functools import cached_property, partial
from pathlib import Path

from lsprotocol import types as L

from joule.analysis.imports import ImportIndex
from joule.config import Config

from ._progress import ProgressReporter


class FolderService:
    folder: L.WorkspaceFolder
    index: ImportIndex | None

    _config: Config

    # File events that arrive before the index exists.
    _pending_events: list[L.FileEvent]

    def __init__(self, folder: L.WorkspaceFolder, config: Config):
        self.index = None
        self.folder = folder
        self._config = config
        self._pending_events = []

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
        loop = A.get_running_loop()
        token = f"joule/import-index/{self.folder.uri}"
        last_percentage: int | None = None

        def on_progress(done: int, total: int) -> None:
            nonlocal last_percentage
            percentage = done * 100 // total if total > 0 else 100

            if percentage == last_percentage:
                return

            last_percentage = percentage
            message = f"{done}/{total} files"
            report = L.WorkDoneProgressReport(message=message, percentage=percentage)
            loop.call_soon_threadsafe(reporter.report, token, report)

        await reporter.create_async(token)

        reporter.begin(
            token,
            L.WorkDoneProgressBegin(
                title=f"Indexing {self.folder.name}",
                message="Discovering sources",
                percentage=0,
            ),
        )

        try:
            build: Callable = partial(
                ImportIndex.build_in_parallel if parallel else ImportIndex.build,
                root=self.root,
                config=self._config.sources,
                on_progress=on_progress,
            )

            self.index = await A.to_thread(build)

            for event in self._pending_events:
                # Apply pending events arrived while building the index.
                self.on_file_event(event)

            self._pending_events.clear()

        finally:
            # The thread building the index queues progress report callbacks on the
            # event loop through `call_soon_threadsafe`. But `to_thread` can complete
            # without yielding to the event loop. Yielding once with `sleep(0)` allows
            # queued callbackes to run in order.
            await A.sleep(0)
            reporter.end(token, L.WorkDoneProgressEnd())

    def on_file_event(self, event: L.FileEvent):
        match self.index:
            case None:
                self._pending_events.append(event)
            case index:
                path = Path.from_uri(event.uri)

                if (
                    path.is_relative_to(self.opened_root)
                    and self.opened_root != self.root
                ):
                    # Converts symlinked paths to their real paths, since source
                    # discovery and import resolution do not follow symplinks.
                    path = self.root.joinpath(path.relative_to(self.opened_root))

                match event.type:
                    case L.FileChangeType.Created:
                        index.on_file_created(path)
                    case L.FileChangeType.Changed:
                        index.on_file_changed(path)
                    case L.FileChangeType.Deleted:
                        index.on_file_deleted(path)

    @property
    def ready(self) -> bool:
        return self.index is not None
