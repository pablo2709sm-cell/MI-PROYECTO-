"""Orígenes de archivos de factura."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator, Protocol


@dataclass
class RemoteFile:
    clave: str  # identificador estable (ruta relativa o id de OneDrive)
    nombre: str
    modificado: str  # marca de cambio (fecha / eTag)


class Source(Protocol):
    nombre: str

    def list_files(self) -> Iterator[RemoteFile]: ...

    def read(self, f: RemoteFile) -> bytes: ...


def get_source(settings) -> Source:
    if settings.source_mode == "onedrive":
        from .onedrive import OneDriveSource

        return OneDriveSource(settings)
    from .local import LocalFolderSource

    return LocalFolderSource(settings.local_folder)
