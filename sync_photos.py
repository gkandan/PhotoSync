import os
import pickle
import json
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
import datetime

# Define the API scopes and the credentials path
SCOPES = ['https://www.googleapis.com/auth/photoslibrary']
CREDENTIALS_PATH = 'credentials.json'  # Your credentials file
TOKEN_PATH = 'token.pickle'  # Token file to save the credentials


def authenticate_google_photos():
    """Authenticate and create a Google Photos API service."""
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
    """Normalize the filename by removing the extension to handle HEIC vs JPG."""
    base_name, _ = os.path.splitext(filename.lower())  # Make comparison case insensitive
    return base_name


def get_local_files(local_folder, year, month):
    """Get all files in the local folder and subfolders, filtered by the given year and month."""
    local_files = {}
    for root, dirs, files in os.walk(local_folder):
        for file in files:
            file_path = os.path.join(root, file)
            file_mod_time = datetime.datetime.fromtimestamp(os.path.getmtime(file_path))
            if file_mod_time.year == year and file_mod_time.month == month:
                local_files[file_path] = file
    return local_files


def get_google_photos(service, year, month, local_filenames_set):
    """Get all media items from Google Photos for the given year and month using mediaItems.search."""
    google_files = {}
    google_only_files_detailed = []
    next_page_token = None

    body = {
        "pageSize": 100,
        "filters": {
            "dateFilter": {
                "dates": [
                    {
                        "year": year,
                        "month": month
                    }
                ]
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

                if normalize_filename(filename) not in [normalize_filename(fn) for fn in local_filenames_set]:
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
    """Compare local files with Google Photos files, save the lists, and update album."""
    service = authenticate_google_photos()

    local_files = get_local_files(local_folder, year, month)
    local_filenames_set = set(local_files.values())
    google_files, google_only_detailed = get_google_photos(service, year, month, local_filenames_set)

    # Files in both local and Google Photos
    common_files = {
        file_path: local_files[file_path]
        for file_path in local_files
        if normalize_filename(local_files[file_path]) in [normalize_filename(f) for f in google_files.values()]
    }

    # Files in Google Photos but not in local
    google_only_files = {
        media_id: google_files[media_id]
        for media_id in google_files
        if normalize_filename(google_files[media_id]) not in [normalize_filename(fn) for fn in local_files.values()]
    }

    # Files in local but not in Google Photos
    local_only_files = {
        file_path: local_files[file_path]
        for file_path in local_files
        if normalize_filename(local_files[file_path]) not in [normalize_filename(fn) for fn in google_files.values()]
    }

    # Save lists to files
    with open(os.path.join(local_folder, 'common_files.txt'), 'w') as file:
        for file_path, filename in common_files.items():
            file.write(f"{file_path}: {filename}\n")

    with open(os.path.join(local_folder, 'google_only_files.txt'), 'w') as file:
        for media_id, filename in google_only_files.items():
            file.write(f"{media_id}: {filename}\n")

    with open(os.path.join(local_folder, 'local_only_files.txt'), 'w') as file:
        for file_path, filename in local_only_files.items():
            file.write(f"{file_path}: {filename}\n")

    # Save Google-only detailed list as JSON (for UI like Streamlit)
    with open(os.path.join(local_folder, 'google_only_photos.json'), 'w') as file:
        json.dump(google_only_detailed, file, indent=2)

    print("✅ Lists and JSON saved successfully.")


# === Example Usage ===
local_folder = r'E:\Primary\Photos\2024\8_Aug'  # Change to your folder path
year = 2024
month = 8

compare_and_save_lists(local_folder, year, month)
