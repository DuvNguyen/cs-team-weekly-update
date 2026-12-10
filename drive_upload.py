# drive_upload.py — put a Word report into the shared Drive folder. Used by the SEO report and the AM report.
import datetime as dt
import logging

from fastapi import HTTPException

import auth_web, pipeline

FOLDER_ID = "1AcfFoJOgUQ7nZ72NHSKIH0T0ShtiXfx1"      # "report_drive_folder_id" in config.json overrides it
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
FOLDER_TYPE = "application/vnd.google-apps.folder"
VIETNAM = dt.timezone(dt.timedelta(hours=7))      # the team's "today", wherever the server runs
log = logging.getLogger("drive_upload")


def today() -> str:
    return dt.datetime.now(VIETNAM).date().isoformat()


def _find(files, query: str) -> list:
    return files.list(q=f"{query} and trashed = false", fields="files(id)",
                      supportsAllDrives=True, includeItemsFromAllDrives=True).execute()["files"]


def _day_folder(files) -> str:
    """Today's folder inside the report folder, made on the first upload of the day."""
    parent, name = _folder_id(), today()
    found = _find(files, f"'{parent}' in parents and name = '{name}' and mimeType = '{FOLDER_TYPE}'")
    if found:
        return found[0]["id"]
    return files.create(body={"name": name, "mimeType": FOLDER_TYPE, "parents": [parent]},
                        fields="id", supportsAllDrives=True).execute()["id"]


def client(user: dict):
    """The signed-in user's Google Drive client."""
    if pipeline.DEMO:
        raise HTTPException(400, "Drive upload is off in demo mode.")
    return pipeline.services(pipeline.load_config(), user["email"])["drive"]


def _folder_id() -> str:
    try:
        return pipeline.load_config().get("report_drive_folder_id") or FOLDER_ID
    except FileNotFoundError:
        return FOLDER_ID


def save(drive, name: str, media, tag: str, value: str) -> dict:
    """Put the file in today's folder; update it if one tagged tag=value is already there. Returns {url, name, folder, updated}."""
    try:
        files = drive.files()
        folder = _day_folder(files)
        found = _find(files, f"'{folder}' in parents and appProperties has {{ key='{tag}' and value='{value}' }}")
        common = {"media_body": media, "fields": "id, webViewLink", "supportsAllDrives": True}
        if found:
            saved = files.update(fileId=found[0]["id"], body={"name": name}, **common).execute()
        else:
            saved = files.create(body={"name": name, "parents": [folder], "appProperties": {tag: value}}, **common).execute()
    except auth_web.NotSignedIn:
        raise
    except Exception as e:
        log.warning("Drive upload failed: %s", e)
        raise HTTPException(502, "Could not upload to Google Drive. Check that this account can edit the report folder, then try again.")
    return {"url": saved["webViewLink"], "name": name, "folder": today(), "updated": bool(found)}
