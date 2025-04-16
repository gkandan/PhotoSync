import os
import pickle
import json
import datetime
import streamlit as st
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request

# === Google Photos Auth ===
SCOPES = ['https://www.googleapis.com/auth/photoslibrary']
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

# === Helper ===
def normalize_filename(filename):
    """Normalize the filename by removing the extension to handle HEIC vs JPG."""
    base_name, _ = os.path.splitext(filename.lower())  # Case insensitive
    return base_name

# === Local files ===
def get_local_files(local_folder, year, month):
    local_files = {}
    for root, dirs, files in os.walk(local_folder):
        for file in files:
            file_path = os.path.join(root, file)
            file_mod_time = datetime.datetime.fromtimestamp(os.path.getmtime(file_path))
            if file_mod_time.year == year and file_mod_time.month == month:
                local_files[file_path] = file
    return local_files

# === Google Photos fetch ===
def get_google_photos(service, year, month, local_normalized_set):
    google_files = {}
    google_only_detailed = []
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
                google_files[media_id] = filename

                if normalize_filename(filename) not in local_normalized_set:
                    google_only_detailed.append({
                        "media_id": media_id,
                        "filename": filename,
                        "creation_time": creation_time,
                        "thumbnail_url": media_item.get('baseUrl', '') + "=w200-h200"
                    })

        next_page_token = results.get('nextPageToken')
        if not next_page_token:
            break

    return google_files, google_only_detailed

# === Comparison and Output ===
def compare_and_save(local_folder, year, month):
    service = authenticate_google_photos()

    local_files = get_local_files(local_folder, year, month)
    local_filenames_set = set(local_files.values())
    local_normalized = set(normalize_filename(f) for f in local_filenames_set)

    google_files, google_only_detailed = get_google_photos(service, year, month, local_normalized)

    google_normalized = set(normalize_filename(f) for f in google_files.values())

    # Common files
    common_files = {
        path: name for path, name in local_files.items()
        if normalize_filename(name) in google_normalized
    }

    # Google-only files
    google_only_files = {
        media_id: filename for media_id, filename in google_files.items()
        if normalize_filename(filename) not in local_normalized
    }

    # Local-only files
    local_only_files = {
        path: name for path, name in local_files.items()
        if normalize_filename(name) not in google_normalized
    }

    # Save results
    with open(os.path.join(local_folder, 'common_files.txt'), 'w') as f:
        for path, name in common_files.items():
            f.write(f"{path}: {name}\n")

    with open(os.path.join(local_folder, 'google_only_files.txt'), 'w') as f:
        for mid, name in google_only_files.items():
            f.write(f"{mid}: {name}\n")

    with open(os.path.join(local_folder, 'local_only_files.txt'), 'w') as f:
        for path, name in local_only_files.items():
            f.write(f"{path}: {name}\n")

    with open(os.path.join(local_folder, 'google_only_photos.json'), 'w') as f:
        json.dump(google_only_detailed, f, indent=2)

    return google_only_detailed, common_files, local_only_files

# === Streamlit UI ===
st.title("📸 Google Photos vs Local Photo Comparator")

local_folder = st.text_input("Enter local folder path:", r"E:\Primary\Photos\2024\8_Aug")
year = st.number_input("Year:", min_value=2000, max_value=2100, value=2024)
month = st.number_input("Month:", min_value=1, max_value=12, value=8)

if st.button("Compare and Generate JSON"):
    with st.spinner("Processing..."):
        google_photos, common_files, local_only = compare_and_save(local_folder, year, month)
    st.success("Comparison completed! Scroll down to preview.")

    st.subheader("🟡 Google-only Photos")
    for item in google_photos:
        st.image(item["thumbnail_url"], width=150, caption=item["filename"])

    st.subheader("🟢 Local-only Files")
    for path, name in local_only.items():
        st.write(f"{name}")

    st.subheader("🔵 Common Files")
    for path, name in common_files.items():
        st.write(f"{name}")
