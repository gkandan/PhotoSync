import os
import pickle
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
import datetime
import re

# Define the API scopes and the credentials path
SCOPES = ['https://www.googleapis.com/auth/photoslibrary.readonly']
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
    
    return build('photoslibrary', 'v1', credentials=creds,static_discovery=False)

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

def get_google_photos(service, year, month):
    """Get all media items from Google Photos for the given year and month."""
    google_files = {}
    next_page_token = None
    
    while True:
        results = service.mediaItems().list(pageSize=100, pageToken=next_page_token).execute()
        media_items = results.get('mediaItems', [])
        
        for media_item in media_items:
            # Filter by year and month (based on the creation date)
            media_item_date = media_item['mediaMetadata']['creationTime']
            
            # Check if the media item has milliseconds, and parse accordingly
            if '.' in media_item_date:
                media_item_date = datetime.datetime.strptime(media_item_date, "%Y-%m-%dT%H:%M:%S.%fZ")  # With milliseconds
            else:
                media_item_date = datetime.datetime.strptime(media_item_date, "%Y-%m-%dT%H:%M:%SZ")  # Without milliseconds
            
            if media_item_date.year == year and media_item_date.month == month:
                google_files[media_item['id']] = media_item['filename']
        
        next_page_token = results.get('nextPageToken')
        if not next_page_token:
            break
    
    return google_files


def compare_and_save_lists(local_folder, year, month):
    """Compare local files with Google Photos files and save the lists."""
    service = authenticate_google_photos()
    
    local_files = get_local_files(local_folder, year, month)
    google_files = get_google_photos(service, year, month)
    
    # List of files that are in both local and Google Photos
    common_files = {file_path: local_files[file_path] for file_path in local_files if local_files[file_path] in google_files.values()}
    
    # List of files that are in Google Photos but not in local
    google_only_files = {media_id: google_files[media_id] for media_id in google_files if google_files[media_id] not in local_files.values()}
    
    # List of files that are in local but not in Google Photos
    local_only_files = {file_path: local_files[file_path] for file_path in local_files if local_files[file_path] not in google_files.values()}
    
    # Saving the results to text files
    with open(os.path.join(local_folder, 'common_files.txt'), 'w') as file:
        for file_path, filename in common_files.items():
            file.write(f"{file_path}: {filename}\n")
    
    with open(os.path.join(local_folder, 'google_only_files.txt'), 'w') as file:
        for media_id, filename in google_only_files.items():
            file.write(f"{media_id}: {filename}\n")
    
    with open(os.path.join(local_folder, 'local_only_files.txt'), 'w') as file:
        for file_path, filename in local_only_files.items():
            file.write(f"{file_path}: {filename}\n")

    print("✅ Lists saved to local folder.")

# Example usage
local_folder = r'D:\Ganesh\PhotoSync\Photos'  # Local folder where the files are
year = 2024  # Year you want to sync
month = 4  # Month you want to sync

compare_and_save_lists(local_folder, year, month)
