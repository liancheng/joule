from pathlib import Path
from urllib.parse import urlparse

import lsprotocol.types as L
from pygls.lsp.server import LanguageServer

from joule.analysis.scopes import analyze_source
from joule.config import Config
from joule.features import (
    DefinitionProvider,
    DocumentSymbolProvider,
    FoldingRangeProvider,
    ReferencesProvider,
)
from joule.maybe import maybe, optional
from joule.server import WorkspaceDocumentStore
from joule.server._progress import NoopProgressReporter, ProgressReporter
from joule.workspace import analyze_document

from ._folder_service import FolderService


class JouleLanguageServer(LanguageServer):
    services: dict[str, FolderService]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.services = {}

    def find_service(self, uri: str) -> FolderService | None:
        if urlparse(uri).scheme != "file":
            return None
        else:
            matches = {
                root: service
                for service in self.services.values()
                for root in {service.root, service.opened_root}
                if Path.from_uri(uri).is_relative_to(root)
            }

            return matches.get(max(matches, default=None))


server = JouleLanguageServer("joule", "v0.0.1")


async def load_config(ls: JouleLanguageServer) -> Config:
    items = [L.ConfigurationItem(section=field) for field in Config.model_fields]
    params = L.ConfigurationParams(items)
    values = await ls.workspace_configuration_async(params)

    return Config(
        **{
            section: config
            for section, config in zip(Config.model_fields.keys(), values)
            if config is not None
        }
    )


@server.feature(L.INITIALIZED)
async def initialized(ls: JouleLanguageServer, _: L.InitializedParams):
    config = await load_config(ls)
    folders: dict[str, L.WorkspaceFolder] = ls.workspace.folders
    reporter: ProgressReporter = (
        ls.work_done_progress if supports_progress(ls) else NoopProgressReporter()
    )

    ls.services = {
        uri: FolderService(folder, config, reporter) for uri, folder in folders.items()
    }

    # Watch the files before the build starts. Thus the services can queue the
    # changes that occur during the build.
    await watch_files(ls)

    for service in ls.services.values():
        await service.start()


def supports_progress(ls: LanguageServer) -> bool:
    return (
        optional(
            _
            for _ in maybe(ls.client_capabilities.window)
            for _ in maybe(_.work_done_progress)
        )
        or False
    )


async def watch_files(ls: LanguageServer):
    supported = (
        optional(
            _
            for _ in maybe(ls.client_capabilities.workspace)
            for _ in maybe(_.did_change_watched_files)
            for _ in maybe(_.dynamic_registration)
        )
        or False
    )

    if supported:
        # Watch all files, not only sources. Files such as `.json` files are also
        # import targets.
        watcher = L.FileSystemWatcher(glob_pattern="**/*")
        options = L.DidChangeWatchedFilesRegistrationOptions(watchers=[watcher])
        registration = L.Registration(
            id="joule/watch-files",
            method=L.WORKSPACE_DID_CHANGE_WATCHED_FILES,
            register_options=options,
        )

        await ls.client_register_capability_async(L.RegistrationParams([registration]))


@server.feature(L.WORKSPACE_DID_CHANGE_WATCHED_FILES)
def did_change_watched_files(
    ls: JouleLanguageServer,
    params: L.DidChangeWatchedFilesParams,
):
    # A synchronous handler runs on the event loop without a break. Thus the events
    # change the index in the sequence that the client sends them.
    for change in params.changes:
        for service in maybe(ls.find_service(change.uri)):
            service.on_file_event(change)


@server.feature(L.TEXT_DOCUMENT_DOCUMENT_SYMBOL)
async def document_symbol(ls: JouleLanguageServer, params: L.DocumentSymbolParams):
    uri = params.text_document.uri
    doc = ls.workspace.get_text_document(uri)
    return [
        symbol
        for doc in maybe(analyze_source(doc.uri, doc.source))
        for symbol in DocumentSymbolProvider().serve(doc)
    ]


@server.feature(L.TEXT_DOCUMENT_DEFINITION)
async def definition(ls: JouleLanguageServer, params: L.DefinitionParams):
    uri = params.text_document.uri
    doc = ls.workspace.get_text_document(uri)
    store = WorkspaceDocumentStore(ls.workspace)

    return [
        location
        for doc in maybe(analyze_document(doc.uri, doc.source))
        for service in maybe(ls.find_service(uri))
        for index in maybe(service.index)
        for location in DefinitionProvider(store, index).serve(doc, params.position)
    ]


@server.feature(L.TEXT_DOCUMENT_REFERENCES)
async def references(ls: JouleLanguageServer, params: L.ReferenceParams):
    uri = params.text_document.uri
    doc = ls.workspace.get_text_document(uri)
    return [
        location
        for doc in maybe(analyze_document(doc.uri, doc.source))
        for location in ReferencesProvider().serve(doc, params.position)
    ]


@server.feature(L.TEXT_DOCUMENT_FOLDING_RANGE)
async def folding_range(ls: JouleLanguageServer, params: L.FoldingRangeParams):
    uri = params.text_document.uri
    doc = ls.workspace.get_text_document(uri)
    return [
        location
        for doc in maybe(analyze_document(doc.uri, doc.source))
        for location in FoldingRangeProvider().serve(doc)
    ]
