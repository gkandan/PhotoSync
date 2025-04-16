import os
import pickle
import json
import datetime
import streamlit as st
from PIL import Image
from io import BytesIO
import base64
import pytz
from tzlocal import get_localzone
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
import pandas as pd
import hashlib

SCOPES = ['https://www.googleapis.com/auth/photoslibrary.readonly']
CREDENTIALS_PATH = 'credentials.json'
TOKEN_PATH = 'token.pickle'

LOCAL_TZ = get_localzone()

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
    google_files_detailed = []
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
            media_id = media_item['id']
            filename = media_item.get('filename', '')
            creation_time = media_item.get('mediaMetadata', {}).get('creationTime')
            mime_type = media_item.get('mimeType', '')
            thumbnail_url = media_item.get('baseUrl', '') + "=w400-h400"

            google_files_detailed.append({
                "media_id": media_id,
                "filename": filename,
                "creation_time": creation_time,
                "mime_type": mime_type,
                "thumbnail_url": thumbnail_url
            })

            google_files[media_id] = filename

            if not creation_time:
                continue

            try:
                dt = datetime.datetime.strptime(creation_time, "%Y-%m-%dT%H:%M:%S.%fZ")
            except ValueError:
                dt = datetime.datetime.strptime(creation_time, "%Y-%m-%dT%H:%M:%SZ")

            dt = dt.replace(tzinfo=datetime.timezone.utc).astimezone(LOCAL_TZ)

            if dt.year == year and dt.month == month:
                if normalize_filename(filename) not in local_filenames_set:
                    google_only_files_detailed.append({
                        "media_id": media_id,
                        "filename": filename,
                        "creation_time": creation_time,
                        "mime_type": mime_type,
                        "thumbnail_url": thumbnail_url
                    })

        next_page_token = results.get('nextPageToken')
        if not next_page_token:
            break

    return google_files, google_only_files_detailed, google_files_detailed

def format_google_timestamp(utc_timestamp):
    try:
        dt = datetime.datetime.strptime(utc_timestamp, "%Y-%m-%dT%H:%M:%S.%fZ")
    except ValueError:
        dt = datetime.datetime.strptime(utc_timestamp, "%Y-%m-%dT%H:%M:%SZ")
    dt = dt.replace(tzinfo=datetime.timezone.utc).astimezone(LOCAL_TZ)
    return dt.strftime("%Y-%m-%d %H:%M:%S")

def format_local_timestamp(path):
    dt = datetime.datetime.fromtimestamp(os.path.getmtime(path)).astimezone(LOCAL_TZ)
    return dt.strftime("%Y-%m-%d %H:%M:%S")

def generate_thumbnail(file_path):
    try:
        with open(file_path, 'rb') as img_file:
            ext = os.path.splitext(file_path)[1].lower()
            if ext in ['.mp4', '.mov', '.avi']:
                return "🎥 Video File"
            image = Image.open(img_file)
            image.thumbnail((200, 200))
            buffered = BytesIO()
            image.save(buffered, format="JPEG")
            img_str = base64.b64encode(buffered.getvalue()).decode()
            return f"<img src='data:image/jpeg;base64,{img_str}' width='150'>"
    except:
        return "(Preview unavailable)"

def save_selection(selected_data, local_folder):
    with open(os.path.join(local_folder, 'photo_actions.json'), 'w') as f:
        json.dump(selected_data, f, indent=2)
    st.success("Selection saved!")

def generate_key(section, media_id, filename):
    raw_key = f"{section}_{media_id}_{filename}"
    return hashlib.md5(raw_key.encode()).hexdigest()

def main():
    st.set_page_config(layout="wide")
    st.title("📸 Google Photos Sync Dashboard")
    st.markdown("Compare and manage your photos between local and Google Photos")

    # Initialize session_state for local folder, year, month, and selections
    if 'local_folder' not in st.session_state:
        st.session_state.local_folder = ''
    if 'checkbox_selections' not in st.session_state:
        st.session_state.checkbox_selections = {}

    local_folder = st.text_input("Enter local folder path:", value=st.session_state.local_folder)
    year = st.number_input("Enter year:", min_value=2000, max_value=2100, value=datetime.datetime.now().year)
    month = st.number_input("Enter month:", min_value=1, max_value=12, value=datetime.datetime.now().month)

    if st.button("Compare Now") and os.path.exists(local_folder):
        with st.spinner("Authenticating and scanning..."):
            service = authenticate_google_photos()
            local_files = get_local_files(local_folder, year, month)
            local_filenames_set = set(normalize_filename(f) for f in local_files.values())
            google_files, google_only_detailed, google_files_detailed = get_google_photos(service, year, month, local_filenames_set)

            common_files = {
                fp: f for fp, f in local_files.items()
                if normalize_filename(f) in [normalize_filename(gf) for gf in google_files.values()]
            }

            local_only_files = {
                fp: f for fp, f in local_files.items()
                if normalize_filename(f) not in [normalize_filename(gf) for gf in google_files.values()]
            }

            json_data = {
                "common_files": list(common_files.items()),
                "local_only_files": list(local_only_files.items()),
                "google_only_files": google_only_detailed
            }
            with open(os.path.join(local_folder, 'photo_comparison.json'), 'w') as f:
                json.dump(json_data, f, indent=2)

        st.success("Comparison complete. JSON saved!")

        st.header("📁 Local Only Files")
        local_cols = st.columns(4)
        local_selection = {}
        for idx, (file_path, filename) in enumerate(local_only_files.items()):
            with local_cols[idx % 4]:
                st.markdown(generate_thumbnail(file_path), unsafe_allow_html=True)
                st.text(f"Name: {filename}")
                st.text(f"Creation Date: {format_local_timestamp(file_path)}")
                #checkbox_key = f"local_only_{file_path}"
                checkbox_key = generate_key("local_only", file_path, filename)
                selected = st.checkbox(f"Select {filename}", key=checkbox_key, value=st.session_state.checkbox_selections.get(checkbox_key, False))
                st.session_state.checkbox_selections[checkbox_key] = selected
                local_selection[file_path] = selected

        st.header("☁️ Google Only Files")
        google_cols = st.columns(4)
        google_selection = {}
        for idx, item in enumerate(google_only_detailed):
            with google_cols[idx % 4]:
                st.image(item["thumbnail_url"], width=150)
                st.text(f"Name: {item['filename']}")
                st.text(f"Creation Date: {format_google_timestamp(item['creation_time'])}")
                #checkbox_key = f"google_only_{item['media_id']}"
                checkbox_key = generate_key("google_only", item['media_id'], item['filename'])
                selected = st.checkbox(f"Select {item['filename']}", key=checkbox_key, value=st.session_state.checkbox_selections.get(checkbox_key, False))
                st.session_state.checkbox_selections[checkbox_key] = selected
                google_selection[item['media_id']] = selected

        st.header("🔁 Common Files (Side by Side)")
        common_selection = {}
        for file_path, filename in common_files.items():
            col1, col2 = st.columns(2)
            with col1:
                st.markdown("**Local**")
                st.markdown(generate_thumbnail(file_path), unsafe_allow_html=True)
                st.text(f"Name: {filename}")
                st.text(f"Creation Date: {format_local_timestamp(file_path)}")
                #checkbox_key = f"local_{file_path}"
                checkbox_key = generate_key("common_local", file_path, filename)
                selected = st.checkbox(f"Select {filename} (local)", key=checkbox_key, value=st.session_state.checkbox_selections.get(checkbox_key, False))
                st.session_state.checkbox_selections[checkbox_key] = selected
                common_selection[file_path] = selected

            with col2:
                st.markdown("**Google**")
                for item in google_files_detailed:
                    if normalize_filename(item['filename']) == normalize_filename(filename):
                        st.image(item["thumbnail_url"], width=150)
                        st.text(f"Name: {item['filename']}")
                        st.text(f"Creation Date: {format_google_timestamp(item['creation_time'])}")
                        #checkbox_key = f"google_{item['media_id']}"
                        checkbox_key = generate_key("common_google", item['media_id'], item['filename'])
                        try:
                            selected = st.checkbox(f"Select {item['filename']} (google)", key=checkbox_key, value=st.session_state.checkbox_selections.get(checkbox_key, False))
                            st.session_state.checkbox_selections[checkbox_key] = selected
                            common_selection[item['media_id']] = selected
                        except Exception as e:
                            print("Duplicate key error")

        if st.button("Save Selection"):
            selected_data = {
                "local_only_selected": {file_path: selected for file_path, selected in local_selection.items() if selected},
                "google_only_selected": {media_id: selected for media_id, selected in google_selection.items() if selected},
                "common_selected": {file_path: selected for file_path, selected in common_selection.items() if selected},
            }
            save_selection(selected_data, local_folder)

if __name__ == '__main__':
    main()
