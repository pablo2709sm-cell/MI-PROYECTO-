"""Lectura directa de OneDrive en la nube mediante Microsoft Graph.

Usa el flujo "device code": la app muestra un código, tú lo ingresas en
https://microsoft.com/devicelogin con tu cuenta y el token se guarda en
DATA_DIR/msal_token_cache.json (se renueva solo).
"""
from __future__ import annotations

import threading
from typing import Iterator
from urllib.parse import quote

import msal
import requests

from ..parsers import file_kind
from . import RemoteFile

GRAPH = "https://graph.microsoft.com/v1.0"
SCOPES = ["Files.Read"]


class OneDriveAuth:
    """Maneja login y token. Es un singleton por proceso."""

    _instance: "OneDriveAuth | None" = None
    _lock = threading.Lock()

    def __init__(self, settings):
        if not settings.ms_client_id:
            raise RuntimeError("Falta MS_CLIENT_ID en .env (ver README: registrar la app en Azure)")
        self.settings = settings
        self.cache = msal.SerializableTokenCache()
        if settings.token_cache_path.exists():
            self.cache.deserialize(settings.token_cache_path.read_text())
        self.app = msal.PublicClientApplication(
            settings.ms_client_id,
            authority=f"https://login.microsoftonline.com/{settings.ms_tenant}",
            token_cache=self.cache,
        )
        self.pending_flow: dict | None = None
        self.last_error: str | None = None

    @classmethod
    def get(cls, settings) -> "OneDriveAuth":
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls(settings)
            return cls._instance

    def _save(self) -> None:
        if self.cache.has_state_changed:
            self.settings.token_cache_path.write_text(self.cache.serialize())

    def account(self) -> dict | None:
        accounts = self.app.get_accounts()
        return accounts[0] if accounts else None

    def token(self) -> str:
        acc = self.account()
        result = self.app.acquire_token_silent(SCOPES, account=acc) if acc else None
        self._save()
        if not result or "access_token" not in result:
            raise PermissionError("OneDrive no está conectado. Usa 'Conectar OneDrive' en la app.")
        return result["access_token"]

    def start_device_login(self) -> dict:
        flow = self.app.initiate_device_flow(scopes=SCOPES)
        if "user_code" not in flow:
            raise RuntimeError(flow.get("error_description", "No se pudo iniciar el login"))
        self.pending_flow = flow
        self.last_error = None

        def _wait():
            result = self.app.acquire_token_by_device_flow(flow)
            self._save()
            if "access_token" not in result:
                self.last_error = result.get("error_description", "Login fallido")
            self.pending_flow = None

        threading.Thread(target=_wait, daemon=True).start()
        return {
            "user_code": flow["user_code"],
            "verification_uri": flow["verification_uri"],
            "message": flow.get("message"),
        }

    def status(self) -> dict:
        acc = self.account()
        return {
            "conectado": acc is not None,
            "cuenta": acc.get("username") if acc else None,
            "login_en_curso": self.pending_flow is not None,
            "codigo": self.pending_flow.get("user_code") if self.pending_flow else None,
            "url": self.pending_flow.get("verification_uri") if self.pending_flow else None,
            "error": self.last_error,
        }

    def logout(self) -> None:
        for acc in self.app.get_accounts():
            self.app.remove_account(acc)
        self._save()


class OneDriveSource:
    nombre = "onedrive"

    def __init__(self, settings):
        self.settings = settings
        self.auth = OneDriveAuth.get(settings)
        self.http = requests.Session()

    def _get(self, url: str, **kw) -> requests.Response:
        r = self.http.get(url, headers={"Authorization": f"Bearer {self.auth.token()}"}, timeout=60, **kw)
        if r.status_code == 404:
            raise FileNotFoundError(f"No se encontró la carpeta '{self.settings.onedrive_folder}' en OneDrive")
        r.raise_for_status()
        return r

    def _children(self, url: str, prefix: str) -> Iterator[RemoteFile]:
        while url:
            data = self._get(url).json()
            for item in data.get("value", []):
                name = item["name"]
                if "folder" in item:
                    yield from self._children(f"{GRAPH}/me/drive/items/{item['id']}/children", f"{prefix}{name}/")
                elif "file" in item and file_kind(name):
                    yield RemoteFile(
                        clave=f"onedrive:{item['id']}",
                        nombre=name,
                        modificado=item.get("cTag") or item.get("lastModifiedDateTime", ""),
                    )
            url = data.get("@odata.nextLink")

    def list_files(self) -> Iterator[RemoteFile]:
        folder = quote(self.settings.onedrive_folder)
        yield from self._children(f"{GRAPH}/me/drive/root:/{folder}:/children?$top=200", "")

    def read(self, f: RemoteFile) -> bytes:
        item_id = f.clave.removeprefix("onedrive:")
        return self._get(f"{GRAPH}/me/drive/items/{item_id}/content").content
