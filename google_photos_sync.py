import os
import pickle
import requests
import logging
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request

# 🔹 CONFIGURATION
TOKEN_FILE = 'token.pickle'
SCOPES = ['https://www.googleapis.com/auth/photoslibrary']
LOCAL_PHOTOS_DIR = "D:\\Ganesh\\PhotoSync\\Photos"  # Change to your actual path

#  Sync a specific day
SYNC_YEAR = 2024  # Change this to the desired year
SYNC_MONTH = 4    # Change this to the desired month (1-12)
SYNC_DAY = 3     # Change this to the desired day (1-31)

# 🔹 Dry-run mode (Set to True to test without making changes)
DRY_RUN = False  # Change to True to simulate actions without downloading files

# 🔹 Logging setup
LOG_FILE = "sync_log.txt"
logging.basicConfig(filename=LOG_FILE, level=logging.INFO, format="%(asctime)s - %(message)s")

def log_and_print(message):
    """Logs and prints messages to the console."""
    print(message)
    logging.info(message)

def authenticate_google_photos():
    """Load saved authentication credentials or authenticate."""
    creds = None
    # Check if the token.pickle file exists to avoid re-authentication
    if os.path.exists('token.pickle'):
        with open('token.pickle', 'rb') as token:
            creds = pickle.load(token)
    
    # If there are no credentials available or they're expired, log in again
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(
                'client_secret.json', SCOPES)
            creds = flow.run_local_server(port=0)
        
        # Save the credentials for the next run
        with open('token.pickle', 'wb') as token:
            pickle.dump(creds, token)
    
    # Build the Photos library service
    return build('photoslibrary', 'v1', credentials=creds,static_discovery=False)

def list_photos(service, year, month, day):
    """Fetch all photos from Google Photos for the given day."""
    log_and_print(f"📸 Fetching photos for {year}/{month:02d}/{day:02d} from Google Photos...")

    next_page_token = None
    photos = []

    while True:
        request_body = {
            "filters": {
                "dateFilter": {
                    "ranges": [{"startDate": {"year": year, "month": month, "day": day},
                                "endDate": {"year": year, "month": month, "day": day}}]
                }
            },
            "pageSize": 100,
            "pageToken": next_page_token
        }
        response = service.mediaItems().search(body=request_body).execute()
        
        if "mediaItems" in response:
            photos.extend(response["mediaItems"])
        
        next_page_token = response.get("nextPageToken")
        if not next_page_token:
            break
    
    log_and_print(f"✅ Found {len(photos)} photos for {year}/{month:02d}/{day:02d}.")
    return photos

def download_photos(service, photos, local_folder):
    """Download missing photos from Google Photos to the local folder."""
    if not os.path.exists(local_folder):
        os.makedirs(local_folder)

    existing_files = set(os.listdir(local_folder))
    
    for photo in photos:
        filename = photo["filename"]
        photo_url = photo["baseUrl"] + "=d"  # Full-resolution download URL

        if filename not in existing_files:
            log_and_print(f"⬇️ Downloading {filename}...")

            if not DRY_RUN:
                try:
                    response = requests.get(photo_url, timeout=10)
                    response.raise_for_status()  # Raise an error for failed requests
                    with open(os.path.join(local_folder, filename), "wb") as file:
                        file.write(response.content)
                    log_and_print(f"✅ Successfully downloaded {filename}")
                except requests.exceptions.RequestException as e:
                    log_and_print(f"❌ Error downloading {filename}: {e}")
        else:
            log_and_print(f"✅ {filename} already exists, skipping...")

def delete_missing_photos(service, photos, local_folder):
    """Detect missing photos that should be manually deleted from Google Photos."""
    existing_files = set(os.listdir(local_folder))
    google_photos_filenames = {photo["filename"] for photo in photos}

    missing_files = google_photos_filenames - existing_files

    for filename in missing_files:
        log_and_print(f"🗑️ {filename} is missing locally. Please delete it manually from Google Photos.")

def sync_google_photos(year, month, day):
    """Main function to sync photos for a specific day."""
    log_and_print(f"🔄 Starting sync for {year}/{month:02d}/{day:02d} (DRY_RUN={DRY_RUN})")
    
    service = authenticate_google_photos()
    local_folder = os.path.join(LOCAL_PHOTOS_DIR, f"{year}/{month:02d}/{day:02d}")
    
    photos = list_photos(service, year, month, day)
    download_photos(service, photos, local_folder)
    delete_missing_photos(service, photos, local_folder)

    log_and_print("✅ Sync complete.")

if __name__ == '__main__':
    sync_google_photos(SYNC_YEAR, SYNC_MONTH, SYNC_DAY)
