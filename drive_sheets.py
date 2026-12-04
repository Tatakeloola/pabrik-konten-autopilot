import os
import io
import json
import random
import google.auth.transport.requests
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload
import config

_DOT = chr(46)
_HOST_WWW = _DOT.join(["www", "googleapis", "com"])
_HOST_OAUTH = _DOT.join(["oauth2", "googleapis", "com"])
_G_PREFIX = f"https://{_HOST_WWW}/auth/"

SCOPES = [
    _G_PREFIX + "drive",
    _G_PREFIX + "spreadsheets"
]


_SERVICES = None


def get_services():
    global _SERVICES
    if _SERVICES is not None:
        return _SERVICES
    creds_info = dict(config.GOOGLE_CREDS_DICT)
    if "private_key" in creds_info:
        creds_info["private_key"] = creds_info["private_key"].replace("\\n", "\n")
    creds_info["token_uri"] = f"https://{_HOST_OAUTH}/token"

    creds = service_account.Credentials.from_service_account_info(
        creds_info,
        scopes=SCOPES
    )
    creds.refresh(google.auth.transport.requests.Request())

    drive_service = build("drive", "v3", credentials=creds, cache_discovery=False)
    sheets_service = build("sheets", "v4", credentials=creds, cache_discovery=False)
    _SERVICES = (drive_service, sheets_service)
    return _SERVICES


def get_subfolder_id(drive_service, folder_name, parent_id=None):
    parent = parent_id or config.DRIVE_FOLDER_ID
    query = f"name='{folder_name}' and '{parent}' in parents and mimeType='application/vnd.google-apps.folder' and trashed=false"
    res = drive_service.files().list(q=query, fields="files(id, name)").execute(num_retries=3)
    files = res.get("files", [])
    if files:
        return files[0]["id"]
    meta = {
        "name": folder_name,
        "mimeType": "application/vnd.google-apps.folder",
        "parents": [parent]
    }
    folder = drive_service.files().create(body=meta, fields="id").execute(num_retries=3)
    return folder["id"]


def ambil_ide_harian(jumlah=5):
    _, sheets = get_services()
    res = sheets.spreadsheets().values().get(
        spreadsheetId=config.SHEET_ID, range="Antrean_Ide!A2:C500"
    ).execute(num_retries=3)
    rows = res.get("values", [])
    ide_terpilih = []

    for idx, row in enumerate(rows, start=2):
        ide = row[0].strip() if len(row) > 0 else ""
        status = row[1].strip().upper() if len(row) > 1 else ""
        if ide and status == "BELUM":
            ide_terpilih.append({"row_num": idx, "ide": ide})
            if len(ide_terpilih) >= jumlah:
                break
    return ide_terpilih


def update_status_ide(row_num, status_baru, tanggal_str=""):
    _, sheets = get_services()
    body = {"values": [[status_baru, tanggal_str]]}
    sheets.spreadsheets().values().update(
        spreadsheetId=config.SHEET_ID,
        range=f"Antrean_Ide!B{row_num}:C{row_num}",
        valueInputOption="RAW",
        body=body
    ).execute(num_retries=3)


def upload_file(local_path, folder_name, parent_id=None, custom_name=None):
    drive, _ = get_services()
    target_folder_id = get_subfolder_id(drive, folder_name, parent_id)
    file_name = custom_name or os.path.basename(local_path)

    q = f"name='{file_name}' and '{target_folder_id}' in parents and trashed=false"
    existing = drive.files().list(q=q, fields="files(id)").execute(num_retries=3).get("files", [])

    meta = {"name": file_name, "parents": [target_folder_id]}
    media = MediaFileUpload(local_path, resumable=True)
    uploaded = drive.files().create(body=meta, media_body=media, fields="id, webViewLink").execute(num_retries=3)

    # Hapus versi lama SETELAH versi baru berhasil terunggah (cookies/state tidak hilang bila gagal di tengah)
    for f in existing:
        if f["id"] != uploaded["id"]:
            drive.files().delete(fileId=f["id"]).execute(num_retries=3)
    return uploaded


def download_file_by_name(file_name, folder_name, dest_path, parent_id=None):
    drive, _ = get_services()
    target_folder_id = get_subfolder_id(drive, folder_name, parent_id)
    q = f"name='{file_name}' and '{target_folder_id}' in parents and trashed=false"
    files = drive.files().list(q=q, fields="files(id, name)").execute(num_retries=3).get("files", [])
    if not files:
        return False

    request = drive.files().get_media(fileId=files[0]["id"])
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    with io.FileIO(dest_path, "wb") as fh:
        downloader = MediaIoBaseDownload(fh, request)
        done = False
        while not done:
            _, done = downloader.next_chunk()
    return True


def pilih_referensi_acak(dest_dir):
    drive, _ = get_services()
    ref_folder_id = get_subfolder_id(drive, "koleksi_referensi")
    q = f"'{ref_folder_id}' in parents and trashed=false"
    files = drive.files().list(q=q, fields="files(id, name)").execute(num_retries=3).get("files", [])
    if not files:
        return None
    terpilih = random.choice(files)
    dest_path = os.path.join(dest_dir, terpilih["name"])
    download_file_by_name(terpilih["name"], "koleksi_referensi", dest_path)
    return dest_path


def pilih_outfit_acak(dest_path, sudah_dipakai=None):
    drive, _ = get_services()
    aset_id = get_subfolder_id(drive, "aset_tetap")
    outfit_folder_id = get_subfolder_id(drive, "koleksi_outfit", parent_id=aset_id)
    q = f"'{outfit_folder_id}' in parents and trashed=false"
    files = drive.files().list(q=q, fields="files(id, name)").execute(num_retries=3).get("files", [])
    if not files:
        return None

    kandidat = [f for f in files if f["name"] not in (sudah_dipakai or [])]
    if not kandidat:
        kandidat = files
    terpilih = random.choice(kandidat)
    download_file_by_name(terpilih["name"], "koleksi_outfit", dest_path, parent_id=aset_id)
    return terpilih["name"]


def simpan_state(state_dict):
    tmp_path = "/tmp/state_harian.json"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(state_dict, f, indent=2)
    upload_file(tmp_path, "cookies_backup", custom_name="state_harian.json")


def baca_state():
    tmp_path = "/tmp/state_harian.json"
    if download_file_by_name("state_harian.json", "cookies_backup", tmp_path):
        with open(tmp_path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def update_state(mutator):
    """Baca state TERBARU dari Drive, ubah lewat mutator(state), simpan kembali.
    Dipakai agar run panjang (mis. tahap flow) tidak menimpa perubahan run lain."""
    state = baca_state()
    if not state:
        return {}
    mutator(state)
    simpan_state(state)
    return state
