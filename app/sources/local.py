"""Carpeta local, normalmente la carpeta de OneDrive sincronizada en el PC."""
from __future__ import annotations

from pathlib import Path
from typing import Iterator

from ..parsers import file_kind
from . import RemoteFile


class LocalFolderSource:
    nombre = "local"

    def __init__(self, folder: Path):
        self.folder = Path(folder)

    def list_files(self) -> Iterator[RemoteFile]:
        if not self.folder.exists():
            raise FileNotFoundError(f"No existe la carpeta {self.folder}")
        for path in sorted(self.folder.rglob("*")):
            if path.is_file() and file_kind(path.name) and not path.name.startswith("~$"):
                st = path.stat()
                yield RemoteFile(
                    clave=f"local:{path.relative_to(self.folder).as_posix()}",
                    nombre=path.name,
                    modificado=f"{st.st_mtime_ns}-{st.st_size}",
                )

    def read(self, f: RemoteFile) -> bytes:
        return (self.folder / f.clave.removeprefix("local:")).read_bytes()
