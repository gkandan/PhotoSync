import os
import pickle
import json
import datetime
import pandas as pd
import streamlit as st
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request

# === AUTH ===
SCOPES = ['https://www.googleapis.com/auth/photoslibrary.readonly']
CREDENTIALS_PATH = 'credentials.json'
TOKEN_PATH = 'token.pickle'

def authenticate_google_photos():
    creds = None
    if os.path.exists(TOKEN_PATH):
        with open(TOKEN_PATH, 'rb') as token:
            creds = pickle.load(token)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_PATH, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_PATH, 'wb') as token:
            pickle.dump(creds, token)

    return build('photoslibrary', 'v1', credentials=creds, static_discovery=False)

def normalize_filename(filename):
    base_name, _ = os.path.splitext(filename.lower())
    return base_name

def get_local_files(local_folder, year, month):
    local_files = {}
    for root, dirs, files in os.walk(local_folder):
        for file in files:
            file_path = os.path.join(root, file)
            file_mod_time = datetime.datetime.fromtimestamp(os.path.getmtime(file_path))
            if file_mod_time.year == year and file_mod_time.month == month:
                local_files[file_path] = file
    return local_files

def get_google_photos(service, year, month, local_filenames_set):
    google_files = {}
    google_only_files_detailed = []
    next_page_token = None

    body = {
        "pageSize": 100,
        "filters": {
            "dateFilter": {
                "dates": [{"year": year, "month": month}]
            }
        }
    }

    while True:
        if next_page_token:
            body["pageToken"] = next_page_token

        results = service.mediaItems().search(body=body).execute()
        media_items = results.get('mediaItems', [])

        for media_item in media_items:
            google_files[media_item['id']] = media_item['filename']
            creation_time = media_item.get('mediaMetadata', {}).get('creationTime')
            if not creation_time:
                continue

            try:
                dt = datetime.datetime.strptime(creation_time, "%Y-%m-%dT%H:%M:%S.%fZ")
            except ValueError:
                dt = datetime.datetime.strptime(creation_time, "%Y-%m-%dT%H:%M:%SZ")

            if dt.year == year and dt.month == month:
                media_id = media_item['id']
                filename = media_item.get('filename', '')

                if normalize_filename(filename) not in local_filenames_set:
                    google_only_files_detailed.append({
                        "media_id": media_id,
                        "filename": filename,
                        "creation_time": creation_time,
                        "thumbnail_url": media_item.get('baseUrl', '') + "=w200-h200"
                    })

        next_page_token = results.get('nextPageToken')
        if not next_page_token:
            break

    return google_files, google_only_files_detailed

def compare_and_save_lists(local_folder, year, month):
    service = authenticate_google_photos()
    local_files = get_local_files(local_folder, year, month)
    local_filenames_set = set(normalize_filename(f) for f in local_files.values())
    google_files, google_only_detailed = get_google_photos(service, year, month, local_filenames_set)

    common_files = {
        file_path: local_files[file_path]
        for file_path in local_files
        if normalize_filename(local_files[file_path]) in [normalize_filename(v) for v in google_files.values()]
    }

    google_only_files = {
        media_id: google_files[media_id]
        for media_id in google_files
        if normalize_filename(google_files[media_id]) not in local_filenames_set
    }

    local_only_files = {
        file_path: local_files[file_path]
        for file_path in local_files
        if normalize_filename(local_files[file_path]) not in [normalize_filename(v) for v in google_files.values()]
    }

    with open(os.path.join(local_folder, 'common_files.txt'), 'w') as file:
        for file_path, filename in common_files.items():
            file.write(f"{file_path}: {filename}\n")

    with open(os.path.join(local_folder, 'google_only_files.txt'), 'w') as file:
        for media_id, filename in google_only_files.items():
            file.write(f"{media_id}: {filename}\n")

    with open(os.path.join(local_folder, 'local_only_files.txt'), 'w') as file:
        for file_path, filename in local_only_files.items():
            file.write(f"{file_path}: {filename}\n")

    with open(os.path.join(local_folder, 'google_only_photos.json'), 'w') as file:
        json.dump(google_only_detailed, file, indent=2)

    print("✅ Lists and JSON saved successfully.")
    return local_only_files, common_files, google_only_detailed

# === Streamlit UI ===
st.title("📸 Photo Sync Dashboard")

local_folder = st.text_input("📁 Enter Local Folder Path")
year = st.number_input("📅 Year", min_value=2000, max_value=2100, step=1)
month = st.number_input("📅 Month", min_value=1, max_value=12, step=1)

if st.button("🔍 Analyze Photos") and local_folder:
    local_only, common_files, google_only_photos = compare_and_save_lists(local_folder, year, month)
    st.session_state["local_only"] = local_only
    st.session_state["common_files"] = common_files
    st.session_state["google_only"] = google_only_photos

if "google_only" in st.session_state:
    st.subheader("🟡 Google-only Photos")
    google_selected = []
    for i in range(0, len(st.session_state["google_only"]), 4):
        cols = st.columns(4)
        for idx, item in enumerate(st.session_state["google_only"][i:i+4]):
            with cols[idx]:
                st.image(item["thumbnail_url"], width=150, caption=item["filename"])
                if st.checkbox("Select", key=f"google_{item['media_id']}"):
                    google_selected.append(item)

if "local_only" in st.session_state:
    st.subheader("🟢 Local-only Photos")
    local_selected = []
    items = list(st.session_state["local_only"].items())
    for i in range(0, len(items), 4):
        cols = st.columns(4)
        for idx, (path, name) in enumerate(items[i:i+4]):
            with cols[idx]:
                if os.path.exists(path):
                    st.image(path, width=150, caption=name)
                    if st.checkbox("Select", key=f"local_{path}"):
                        local_selected.append((path, name))
                else:
                    st.warning(f"Missing: {name}")

if "common_files" in st.session_state:
    st.subheader("🔍 Compare Common Files Side-by-Side")
    for path, name in st.session_state["common_files"].items():
        if os.path.exists(path):
            cols = st.columns(2)
            with cols[0]:
                st.image(path, width=250, caption="Local: " + name)
            with cols[1]:
                match = next((item for item in st.session_state["google_only"] if item["filename"] == name), None)
                if match:
                    st.image(match["thumbnail_url"], width=250, caption="Google (Similar)")
                else:
                    st.info("No matching Google preview")

if st.button("💾 Save Selection"):
    export_data = {
        "google_selected": [item["media_id"] for item in google_selected],
        "local_selected": [path for path, _ in local_selected],
    }
    df = pd.DataFrame(dict([(k, pd.Series(v)) for k, v in export_data.items()]))
    df.to_csv("selected_photos.csv", index=False)
    st.success("✅ Saved to selected_photos.csv")