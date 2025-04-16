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

# === Utility to scan local files ===
def get_local_files(local_folder, year, month):
    local_files = {}
    for root, _, files in os.walk(local_folder):
        for file in files:
            file_path = os.path.join(root, file)
            try:
                file_mod_time = datetime.datetime.fromtimestamp(os.path.getmtime(file_path))
                if file_mod_time.year == year and file_mod_time.month == month:
                    local_files[file_path] = file
            except:
                continue
    return local_files

# === Utility to fetch Google Photos ===
def get_google_photos(service, year, month):
    google_files = {}
    google_only_details = []
    next_page_token = None
    body = {
        "pageSize": 100,
        "filters": {
            "dateFilter": {
                "dates": [
                    {"year": year, "month": month}
                ]
            }
        }
    }
    while True:
        if next_page_token:
            body["pageToken"] = next_page_token
        results = service.mediaItems().search(body=body).execute()
        for media_item in results.get('mediaItems', []):
            media_id = media_item['id']
            filename = media_item['filename']
            creation_time = media_item['mediaMetadata'].get('creationTime')
            google_files[media_id] = filename
            google_only_details.append({
                "media_id": media_id,
                "filename": filename,
                "creation_time": creation_time,
                "thumbnail_url": media_item.get('baseUrl', '') + "=w200-h200"
            })
        next_page_token = results.get('nextPageToken')
        if not next_page_token:
            break
    return google_files, google_only_details

# === Main App ===
st.title("📷 Google Photos vs Local Folder Sync")

local_folder = st.text_input("📁 Enter Local Folder Path")
year = st.number_input("📅 Year", min_value=2000, max_value=2100, value=datetime.datetime.now().year)
month = st.number_input("📆 Month", min_value=1, max_value=12, value=datetime.datetime.now().month)

if st.button("🔍 Compare and Analyze"):
    if not os.path.exists(local_folder):
        st.error("❌ Folder does not exist.")
    else:
        with st.spinner("Authenticating and fetching data..."):
            service = authenticate_google_photos()
            local_files = get_local_files(local_folder, year, month)
            local_filenames_set = set(local_files.values())
            google_files, google_detailed = get_google_photos(service, year, month)

            # Match sets
            common = [f for f in local_filenames_set if f in google_files.values()]
            local_only = [f for f in local_filenames_set if f not in google_files.values()]
            google_only = [f for f in google_files.values() if f not in local_filenames_set]
            google_only_detailed = [g for g in google_detailed if g['filename'] in google_only]

            # Save as JSON
            with open(os.path.join(local_folder, 'local_only_photos.json'), 'w') as f:
                json.dump(list(local_only), f, indent=2)
            with open(os.path.join(local_folder, 'common_photos.json'), 'w') as f:
                json.dump(list(common), f, indent=2)
            with open(os.path.join(local_folder, 'google_only_photos.json'), 'w') as f:
                json.dump(google_only_detailed, f, indent=2)

            st.success("✅ JSON files generated!")

            # UI Preview
            st.subheader("📁 Local Only Files")
            st.write(local_only)

            st.subheader("✅ Common Files")
            st.write(common)

            st.subheader("☁️ Google Only Files")
            cols = st.columns(4)
            for i, item in enumerate(google_only_detailed):
                with cols[i % 4]:
                    st.image(item['thumbnail_url'], caption=item['filename'], use_column_width=True)
