import os
import pickle
import json
import datetime
import imagehash
import streamlit as st
from pathlib import Path
from PIL import Image
from io import BytesIO
import base64
import pytz
from tzlocal import get_localzone
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
import hashlib
import webbrowser
import requests 
import subprocess
import platform


SCOPES = ['https://www.googleapis.com/auth/photoslibrary']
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

def run_custom_powershell_script(script_path, folder_path):
    try:
        subprocess.run([
            "powershell",
            "-ExecutionPolicy", "Bypass",
            "-File", script_path,
            "-folderPath", folder_path
        ], check=True)
        st.success("✅ PowerShell script executed successfully.")
    except subprocess.CalledProcessError as e:
        st.error(f"❌ PowerShell script failed: {e}")
    except Exception as e:
        st.error(f"⚠️ Unexpected error: {e}")

def get_image_hash(image_path):
    try:
        with Image.open(image_path) as img:
            return imagehash.phash(img)
    except Exception as e:
        print(f"Error processing image {image_path}: {e}")
        return None

def find_similar_images(local_folder,local_files, google_files, threshold=5):
    similar_pairs = []
    local_hashes = {}
    for f in local_files:
        h = get_image_hash(f)
        if h:
            local_hashes[f] = h

    google_hashes = {}
    for f in google_files:
        path = os.path.join(local_folder, "Google_Only", f)
        h = get_image_hash(path)
        if h:
            google_hashes[f] = h
    #local_hashes = {f: get_image_hash(f) for f in local_files if get_image_hash(f)}
    #google_hashes = {f: get_image_hash(os.path.join(local_folder, "Google_Only",f)) for f in google_files if get_image_hash(os.path.join(local_folder, "Google_Only",f))}

    for local_path, local_hash in local_hashes.items():
        for google_path, google_hash in google_hashes.items():
            if local_hash - google_hash <= threshold:
                similar_pairs.append((local_path, google_path,local_hash - google_hash))
    return similar_pairs


def normalize_filename(filename):
    base_name, _ = os.path.splitext(filename.lower())
    return base_name

def open_file(filepath):
    try:
        if platform.system() == "Windows":
            os.startfile(filepath)
        elif platform.system() == "Darwin":  # macOS
            subprocess.call(["open", filepath])
        else:  # Linux
            subprocess.call(["xdg-open", filepath])
    except Exception as e:
        print(f"Error opening file: {e}")

def get_local_files(local_folder, year, month):
    local_files = {}
    local_files_outside_of_time = {}
    for root, dirs, files in os.walk(local_folder):
        for file in files:
            file_path = os.path.join(root, file)
            file_mod_time = datetime.datetime.fromtimestamp(os.path.getmtime(file_path))
            if file_mod_time.year == year and file_mod_time.month == month:
                local_files[file_path] = file
            else:
                local_files_outside_of_time[file_path] = file
    return local_files, local_files_outside_of_time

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
            base_url = media_item.get('baseUrl', '')
            product_url = media_item.get('productUrl', '')
            thumbnail_url = base_url + "=w400-h400"

            google_files_detailed.append({
                "media_id": media_id,
                "filename": filename,
                "creation_time": creation_time,
                "google_timestamp": format_google_timestamp(creation_time),
                "mime_type": mime_type,
                "base_url": base_url,
                "thumbnail_url": thumbnail_url,
                "product_url": product_url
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
                        "google_timestamp": format_google_timestamp(creation_time),
                        "mime_type": mime_type,
                        "base_url": base_url,
                        "thumbnail_url": thumbnail_url,
                        "product_url": product_url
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
    ext = os.path.splitext(file_path)[1].lower()
    # For videos, return None so we know to call st.video()
    if ext in ['.mp4', '.mov', '.avi', '.mkv']:
        return f"""
                    <video width="320" controls>
                        <source src="file:///{file_path.replace('\\', '/')}" type="video/mp4">
                        Your browser does not support the video tag.
                    </video>
                    """

    try:
        with open(file_path, 'rb') as img_file:
            image = Image.open(img_file)
            image.thumbnail((200, 200))
            buffered = BytesIO()
            image.save(buffered, format="JPEG")
            img_str = base64.b64encode(buffered.getvalue()).decode()
            return f"<img src='data:image/jpeg;base64,{img_str}' width='150'>"
    except:
        return "(Preview unavailable)"

def clear_all_session():
    for key in list(st.session_state.keys()):
        del st.session_state[key]

def main():
    st.set_page_config(layout="wide")
    st.title("📸 Google Photos Sync Dashboard")

    local_folder = st.text_input("Enter local folder path:",value=r"E:\Primary\Photos\2024\9_Sep")
    year = st.number_input("Enter year:", min_value=2000, max_value=2100, value=2024)
    month = st.number_input("Enter month:", min_value=1, max_value=12, value=9)

    if st.button("Compare Now") and os.path.exists(local_folder):
        clear_all_session()
        service = authenticate_google_photos()
        local_files, local_files_outside_of_time = get_local_files(local_folder, year, month)
        local_filenames_set = set(normalize_filename(f) for f in local_files.values())
        google_files, google_only_detailed, google_files_detailed = get_google_photos(service, year, month, local_filenames_set)

        common_files = {
            fp: {
                "filename": f,
                "thumb_html": generate_thumbnail(fp),
                "local_timestamp" : format_local_timestamp(fp),
                **(
                    {
                        "google_filename": gmatch["filename"],
                        "google_thumbnail_url": gmatch["thumbnail_url"],
                        "google_timestamp": gmatch["google_timestamp"],
                        "google_product_url": gmatch["product_url"],
                        "match": f"{format_local_timestamp(fp)}" == f"{gmatch['google_timestamp']}"
                    } if (gmatch := next(
                        (item for item in google_files_detailed
                        if normalize_filename(item["filename"]) == normalize_filename(f)),
                        None
                    )) else {}
                )
            }
            for fp, f in local_files.items()
            if normalize_filename(f) in [normalize_filename(gf) for gf in google_files.values()]
        }

        local_only_files = {
            fp: f for fp, f in local_files.items()
            if normalize_filename(f) not in [normalize_filename(gf) for gf in google_files.values()]
        }

        st.session_state.local_files = local_files
        st.session_state.google_only_detailed = google_only_detailed
        st.session_state.google_files_detailed = google_files_detailed
        st.session_state.common_files = common_files
        st.session_state.local_only_files = local_only_files
        st.session_state.local_files_outside_of_time = local_files_outside_of_time

        st.success("Comparison complete!")

    # Add button to trigger comparison
    if st.button("Find Visually Similar Images"):
        st.info("Comparing images... Please wait.")

        local_images = [f for f in st.session_state.local_only_files if Path(f).suffix.lower() in ['.jpg', '.jpeg', '.png']]
        google_images = [f['filename'] for f in st.session_state.google_only_detailed if Path(f['filename']).suffix.lower() in ['.jpg', '.jpeg', '.png']]

        # Show count
        st.write(f"Processing {len(local_images)} local images against {len(google_images)} Google images.")

        similar_images = find_similar_images(local_folder,local_images, google_images)
        st.session_state.similar_images = similar_images

    if st.button("▶️ Run PowerShell Script on Folder"):
        script_path = r"E:\Primary\Photos\Tools\filechange.ps1"
        run_custom_powershell_script(script_path, local_folder)

    if 'similar_images' in st.session_state:
        with st.expander(f"📁 Visually Similar Images between local only to google only ({len(st.session_state.similar_images)})", expanded=False):
            if st.session_state.similar_images:
                st.success(f"Found {len(st.session_state.similar_images)} visually similar pairs.")

                if st.button("Rename and merge local files for visual similar"):
                    renamed_count = 0
                    for l_path, g_name, distance in st.session_state.similar_images:
                        dir_path = os.path.dirname(l_path)
                        new_path = os.path.join(dir_path, g_name)

                        try:
                            if os.path.abspath(l_path) != os.path.abspath(new_path):
                                os.rename(l_path, new_path)
                                renamed_count += 1
                        except Exception as e:
                            st.error(f"Failed to rename {l_path} → {new_path}: {e}")

                    st.success(f"Renamed {renamed_count} local files to match visually similar Google files.")

                for local, google, distance in st.session_state.similar_images:
                    col1, col2, col3, col4 = st.columns(4)
                    match = False
                    with col1:
                        st.text(Path(local).name)
                        st.text(f"{format_local_timestamp(local)}")
                        st.image(local,  width=250)
                    with col2:
                        for item in st.session_state.google_files_detailed:
                            if item["filename"] == google:
                                st.text(f"{item['filename']}")
                                st.text(f"{item['google_timestamp']}")
                                match = f"{format_local_timestamp(local)}" == f"{item['google_timestamp']}"
                                st.image(item["thumbnail_url"], width=250)
                                if st.button("Open", key=f"open_visual_similar_google_{item['filename']}_{local}"):
                                    webbrowser.open_new_tab(item['product_url'])
                                    print("Opening Google Photos URL:", item['product_url'])
                                break
                        #st.image(google, caption="Google", width=250)
                        #st.text(Path(google).name)
                    with col3:
                        st.text(f"Distance: {distance}") 
                    with col4:
                        if match:
                            st.text(f"✅ Match found")
                        else:
                            st.text(f"❌ No match found")
            else:
                st.warning("No visually similar images found.")

    if 'local_files_outside_of_time' in st.session_state:
        with st.expander(f"📁 Local Files Outside Time Interval ({len(st.session_state.local_files_outside_of_time)})", expanded=False):

            # Button to move all local-only files
            if st.button("📂 Move All to 'LocalOutside' Subfolder"):
                local_subfolder = os.path.join(local_folder, "LocalOutside")
                os.makedirs(local_subfolder, exist_ok=True)
                moved_count = 0
                for file_path, filename in list(st.session_state.local_files_outside_of_time.items()):
                    new_path = os.path.join(local_subfolder, os.path.basename(file_path))
                    try:
                        os.rename(file_path, new_path)
                        moved_count += 1
                        del st.session_state.local_files_outside_of_time[file_path]
                    except Exception as e:
                        st.error(f"Failed to move {filename}: {str(e)}")
                st.success(f"Moved {moved_count} file(s) to '{local_subfolder}'")

            cols = st.columns(4)
            for idx, (file_path, filename) in enumerate(st.session_state.local_files_outside_of_time.items()):
                with cols[idx % 4]:
                    ext = os.path.splitext(file_path)[1].lower()
                    if ext in ['.mp4', '.mov', '.avi', '.mkv']:
                        # Show a playable video widget
                        st.video(file_path, format="video/mp4")
                    else:
                        # Render image thumbnail
                        thumb_html = generate_thumbnail(file_path)
                        st.markdown(thumb_html, unsafe_allow_html=True)

                    st.text(f"{filename}\n{format_local_timestamp(file_path)}")

                    if st.button("Delete", key=f"delete_local_outside_{idx}"):
                        os.remove(file_path)
                        st.success(f"Deleted {filename}")

    if 'local_only_files' in st.session_state:
        print('started processing local_only_files')
        with st.expander(f"📁 Local Only Files ({len(st.session_state.local_only_files)})", expanded=False):

            # Button to move all local-only files
            if st.button("📂 Move All to 'Local' Subfolder"):
                local_subfolder = os.path.join(local_folder, "Local")
                os.makedirs(local_subfolder, exist_ok=True)
                moved_count = 0
                for file_path, filename in list(st.session_state.local_only_files.items()):
                    new_path = os.path.join(local_subfolder, os.path.basename(file_path))
                    try:
                        os.rename(file_path, new_path)
                        moved_count += 1
                        del st.session_state.local_only_files[file_path]
                    except Exception as e:
                        st.error(f"Failed to move {filename}: {str(e)}")
                st.success(f"Moved {moved_count} file(s) to '{local_subfolder}'")

            cols = st.columns(4)
            for idx, (file_path, filename) in enumerate(st.session_state.local_only_files.items()):
                with cols[idx % 4]:
                    ext = os.path.splitext(file_path)[1].lower()
                    if ext in ['.mp4', '.mov', '.avi', '.mkv']:
                        # Custom HTML video player with fixed width
                        video_html = f"""
                        <video width="320" controls>
                            <source src="file:///{file_path.replace('\\', '/')}" type="video/mp4">
                            Your browser does not support the video tag.
                        </video>
                        """
                        st.markdown(video_html, unsafe_allow_html=True)
                    else:
                        # Render image thumbnail
                        thumb_html = generate_thumbnail(file_path)
                        st.markdown(thumb_html, unsafe_allow_html=True)

                    st.text(f"{filename}\n{format_local_timestamp(file_path)}")

                    if st.button("Delete", key=f"delete_local_{idx}"):
                        os.remove(file_path)
                        st.success(f"Deleted {filename}")
            print('end processing local_only_files')

    if 'google_only_detailed' in st.session_state:
        print('started processing google only files-1')
        with st.expander(f"☁️ Google Only Files ({len(st.session_state.google_only_detailed)})", expanded=False):

            print('started processing google only files')
            if st.button("📥 Open All in New Tabs for Manual Download"):
                for item in st.session_state.google_only_detailed:
                    webbrowser.open_new_tab(item['product_url'])
                st.success("Opened all Google-only files in new browser tabs.")

            # Button to download all Google-only files
            if st.button("📥 Download All to 'Google_Only' Subfolder"):
                print('started downloading google only files')
                download_folder = os.path.join(local_folder, "Google_Only")
                os.makedirs(download_folder, exist_ok=True)
                downloaded_count = 0

                for item in st.session_state.google_only_detailed:
                    download_url = item['base_url'] + "=d"
                    save_path = os.path.join(download_folder, item['filename'])
                    print('Downloading:', download_url, 'to', save_path)
                    try:
                        response = requests.get(download_url)
                        if response.status_code == 200:
                            with open(save_path, 'wb') as f:
                                f.write(response.content)
                            downloaded_count += 1
                        else:
                            st.error(f"Failed to download {item['filename']}")
                    except Exception as e:
                        st.error(f"Error downloading {item['filename']}: {str(e)}")

                st.success(f"Downloaded {downloaded_count} file(s) to '{download_folder}'")

            cols = st.columns(4)
            for idx, item in enumerate(st.session_state.google_only_detailed):
                with cols[idx % 4]:
                    st.image(item["thumbnail_url"], width=150)
                    st.text(f"{item['filename']}\n{item['google_timestamp']}")
                    if st.button("Open", key=f"open_google_{idx}"):
                        webbrowser.open_new_tab(item['product_url'])
            print('end processing google only files')

    if 'common_files' in st.session_state:
        with st.expander(f"🔁 Common Files ({len(st.session_state.common_files)})", expanded=False):

            for idx, (file_path, data) in enumerate(st.session_state.common_files.items()):
                filename = data["filename"]
                match = data["match"]
                col1, col2, col3 = st.columns(3)
                with col1:
                    st.markdown("**Local**")
                    st.markdown(data["thumb_html"], unsafe_allow_html=True)
                    st.text(f"{filename}\n{data['local_timestamp']}")
                    if st.button(f"Open File_{file_path}"):
                        open_file(file_path)
                with col2:
                    st.markdown("**Google**")
                    st.image(data["google_thumbnail_url"], width=150)
                    st.text(f"{data['google_filename']}\n{data['google_timestamp']}")        
                    if st.button("Open in Google Photos", key=f"open_common_google_{idx}"):
                        webbrowser.open_new_tab(data['google_product_url'])
                with col3:
                    if match:
                        st.text(f"✅ Match found")
                    else:
                        st.text(f"❌ No match found")

if __name__ == "__main__":
    main()