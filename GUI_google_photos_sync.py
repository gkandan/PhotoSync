import os
import re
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
    local_files_detailed = {}
    for root, dirs, files in os.walk(local_folder):
        for file in files:
            file_path = os.path.join(root, file)
            file_mod_time = datetime.datetime.fromtimestamp(os.path.getmtime(file_path))
            if file_mod_time.year == year and file_mod_time.month == month:
                local_files[file_path] = file
                local_files_detailed[file_path] = {
                    "filename": file,
                    "normalized_local_filename" : normalize_filename(file),
                    "extra_normalized_local_filename" : extra_normalize_filename(file),
                    "thumb_html": generate_thumbnail(file_path),
                    "local_timestamp": format_local_timestamp(file_path),
                    "linked_google_mediaid": None,
                    "match_type": None,
                    "match": False}
            else:
                local_files_outside_of_time[file_path] = file
    return local_files, local_files_outside_of_time, local_files_detailed

def get_google_photos(service, year, month, local_filenames_set):
    google_files = {}
    google_files_detailed = []
    google_files_details = {}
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
                "product_url": product_url,
                "linked_local_filename": None,
                "match_type": None,
                "match": None
            })
            google_files_details[media_id] = { "media_id": media_id,
                "filename": filename,
                "normalize_filename": normalize_filename(filename),
                "creation_time": creation_time,
                "google_timestamp": format_google_timestamp(creation_time),
                "mime_type": mime_type,
                "base_url": base_url,
                "thumbnail_url": thumbnail_url,
                "product_url": product_url,
                "linked_local_filename": None,
                "match_type": None,
                "match": False
            }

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

    return google_files, google_only_files_detailed, google_files_detailed, google_files_details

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

def extra_normalize_filename(filename):
    base, ext = os.path.splitext(filename)
    # Remove patterns like (1), (2), etc.
    cleaned_base = re.sub(r"\s*\(\d+\)$", "", base)
    return f"{cleaned_base}{ext}"

def link_files_by_match_type(local_files_detailed, google_files_detailed, match_type):
    match_count = 0
    
    # Define match conditions based on the match_type parameter
    match_conditions = {
        "1_Full_Match_FileName_TimeStamp": lambda local, google: (
            local["filename"] == google["filename"] and local["local_timestamp"] == google["google_timestamp"]
        ),
        "2_Match_ExtraFileName_TimeStamp": lambda local, google: (
            local["extra_normalized_local_filename"] == google["filename"] and local["local_timestamp"] == google["google_timestamp"]
        ),
        "3_Match_NormalizedFileName_TimeStamp": lambda local, google: (
            local["normalized_local_filename"] == google["normalize_filename"] and local["local_timestamp"] == google["google_timestamp"]
        ),
        "4_Match_NormalizedOnExtraNormalized_FileName_TimeStamp": lambda local, google: (
            normalize_filename(local["extra_normalized_local_filename"]) == google["normalize_filename"] and local["local_timestamp"] == google["google_timestamp"]
        ),
        "5_Full_Match_FileName": lambda local, google: (
            local["filename"] == google["filename"]
        ),
        "6_Match_ExtraFileName": lambda local, google: (
            local["extra_normalized_local_filename"] == google["filename"]
        ),
        "7_Match_NormalizedFileName": lambda local, google: (
            local["normalized_local_filename"] == google["normalize_filename"]
        ),
        "8_Match_NormalizedOnExtraNormalized_FileName": lambda local, google: (
            normalize_filename(local["extra_normalized_local_filename"]) == google["normalize_filename"]
        ),
        "9_Match_MOV_HEIC_FileName_SameDate": lambda local, google: (
            normalize_filename(local["extra_normalized_local_filename"]) == google["normalize_filename"] and 
            local["filename"].endswith(('.mov', '.MOV')) and google["filename"].endswith(('.heic', '.HEIC')) and
            local["local_timestamp"][:10] == google["google_timestamp"][:10]
        )
    }

    # Check if the passed match_type exists in the match_conditions
    if match_type not in match_conditions:
        raise ValueError(f"Invalid match_type: {match_type}")

    for local_path, local_data in local_files_detailed.items():
        if local_data["match_type"] is None:  # Only process unmatched local files
            for media_id, google_data in google_files_detailed.items():
                # Only process unmatched Google files except for 9_Match_MOV_HEIC_FileName_SameDate
                if google_data["match_type"] is None or match_type == "9_Match_MOV_HEIC_FileName_SameDate":  
                    # Apply the corresponding match condition
                    if match_conditions[match_type](local_data, google_data):
                        # Link them
                        local_files_detailed[local_path]["linked_google_mediaid"] = media_id
                        local_files_detailed[local_path]["match_type"] = match_type
                        local_files_detailed[local_path]["match"] = True

                        if not match_type == "9_Match_MOV_HEIC_FileName_Timestamp":
                            google_files_detailed[media_id]["linked_local_filename"] = local_data["filename"]
                            google_files_detailed[media_id]["match_type"] = match_type
                            google_files_detailed[media_id]["match"] = True
                        
                        match_count += 1
                        break  # Move to the next local file after the first match

    print(f"Linked {match_count} local files with {match_type.replace('_', ' ').title()}.")

def main():
    st.set_page_config(layout="wide")
    st.title("📸 Google Photos Sync Dashboard")

    local_folder = st.text_input("Enter local folder path:",value=r"E:\Primary\Photos\2024\9_Sep")
    year = st.number_input("Enter year:", min_value=2000, max_value=2100, value=2024)
    month = st.number_input("Enter month:", min_value=1, max_value=12, value=9)

    if st.button("Compare Now") and os.path.exists(local_folder):
        clear_all_session()
        service = authenticate_google_photos()
        local_files, local_files_outside_of_time, local_files_detailed = get_local_files(local_folder, year, month)
        print(f"Total local files: {len(local_files)}")
        print(f"Total local files outside of time : {len(local_files_outside_of_time)}")
        local_filenames_set = set(normalize_filename(f) for f in local_files.values())
        google_files, google_only_detailed, google_files_detailed, google_files_details = get_google_photos(service, year, month, local_filenames_set)
        print(f"Total google files: {len(google_files_detailed)}")
        print(f"Total google only files: {len(google_only_detailed)}")
        
        # Call the function to link files
        link_files_by_match_type(local_files_detailed, google_files_details, "1_Full_Match_FileName_TimeStamp")
        link_files_by_match_type(local_files_detailed, google_files_details, "2_Match_ExtraFileName_TimeStamp")
        link_files_by_match_type(local_files_detailed, google_files_details, "3_Match_NormalizedFileName_TimeStamp")
        link_files_by_match_type(local_files_detailed, google_files_details, "4_Match_NormalizedOnExtraNormalized_FileName_TimeStamp")
        link_files_by_match_type(local_files_detailed, google_files_details, "5_Full_Match_FileName")
        link_files_by_match_type(local_files_detailed, google_files_details, "6_Match_ExtraFileName")
        link_files_by_match_type(local_files_detailed, google_files_details, "7_Match_NormalizedFileName")
        link_files_by_match_type(local_files_detailed, google_files_details, "8_Match_NormalizedOnExtraNormalized_FileName")
        link_files_by_match_type(local_files_detailed, google_files_details, "9_Match_MOV_HEIC_FileName_SameDate")
        # After this call, local_files_detailed and google_files_detailed will be updated with the matches.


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
        st.session_state.google_files_details = google_files_details
        st.session_state.local_files_detailed = local_files_detailed

        st.text(f"Total local files: {len(local_files)}")
        st.text(f"Total google files: {len(google_files_details)}")
        matched_count = sum(1 for data in local_files_detailed.values() if data.get("match"))
        st.write(f"✅ Total matched local files: {matched_count}")
        local_only_count = sum(1 for data in local_files_detailed.values() if data.get("match") is False)
        st.write(f"✅ Local only files: {local_only_count}")
        google_only_count = sum(1 for data in google_files_details.values() if data.get("match") is False)
        st.write(f"✅ Google only files: {google_only_count}")
    
        st.session_state.local_only_count = local_only_count
        st.session_state.google_only_count = google_only_count
        st.session_state.matched_count = matched_count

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
                    rename_dir = os.path.join(local_folder, "RenameMerged")
                    for l_path, g_name, distance in st.session_state.similar_images:
                        original_dir = os.path.dirname(l_path)
                        os.makedirs(rename_dir, exist_ok=True)

                        new_path = os.path.join(rename_dir, g_name)

                        try:
                            if os.path.abspath(l_path) != os.path.abspath(new_path):
                                os.rename(l_path, new_path)
                                renamed_count += 1
                        except Exception as e:
                            st.error(f"Failed to rename {l_path} → {new_path}: {e}")

                    st.success(f"Renamed and moved {renamed_count} local files to 'RenameMerged' folders.")
                    script_path = r"E:\Primary\Photos\Tools\filechange.ps1"
                    run_custom_powershell_script(script_path, rename_dir)
                    st.success(f"Powershell script executed on 'RenameMerged' folder to fix the dates.")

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
            if st.button("📂 Move All to 'Local' Subfolder "):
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

                    if st.button("Delete", key=f"delete_local_1_{idx}"):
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
                script_path = r"E:\Primary\Photos\Tools\filechange.ps1"
                run_custom_powershell_script(script_path, download_folder)
                st.success(f"Powershell script executed on 'Google_Only' folder to fix the dates.")

            cols = st.columns(4)
            for idx, item in enumerate(st.session_state.google_only_detailed):
                with cols[idx % 4]:
                    st.image(item["thumbnail_url"], width=150)
                    st.text(f"{item['filename']}\n{item['google_timestamp']}")
                    if st.button("Open", key=f"open_google_1_{idx}"):
                        webbrowser.open_new_tab(item['product_url'])
            print('end processing google only files')

    if 'common_files' in st.session_state:
        with st.expander(f"🔁 Common Files ({len(st.session_state.common_files)})", expanded=False):
            filter_option = st.selectbox(
                "Filter by match result:",
                options=["All", "Matched", "Not Matched"],
                index=0
            )
            for idx, (file_path, data) in enumerate(st.session_state.common_files.items()):
                filename = data["filename"]
                match = data["match"]

                if filter_option == "Matched" and not match:
                    continue
                elif filter_option == "Not Matched" and match:
                    continue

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
                    #st.text(f"Match: {data['match_type']}")
                    if match:
                        st.text(f"✅ Match found")
                    else:
                        st.text(f"❌ No match found")

    if 'local_files_detailed' in st.session_state:
        with st.expander(f"🔁 Local only Files - {st.session_state.local_only_count}", expanded=False):
            print('processing local_only_files')
            # Button to move all local-only files
            if st.button("📂 Move All to 'Local' Subfolder"):
                local_subfolder = os.path.join(local_folder, "Local")
                os.makedirs(local_subfolder, exist_ok=True)
                moved_count = 0
                local_files_detailed = st.session_state['local_files_detailed']
                local_only_files = {
                    path: data
                    for path, data in local_files_detailed.items()
                    if not data.get("match", False)
                }
                for file_path, data in list(local_only_files.items()):
                    new_path = os.path.join(local_subfolder, os.path.basename(file_path))
                    try:
                        os.rename(file_path, new_path)
                        moved_count += 1
                        del st.session_state.local_only_files[file_path]
                    except Exception as e:
                        st.error(f"Failed to move {data[filename]}: {str(e)}")
                st.success(f"Moved {moved_count} file(s) to '{local_subfolder}'")
            
            local_files_detailed = st.session_state['local_files_detailed']
            local_only_files = {
                path: data
                for path, data in local_files_detailed.items()
                if not data.get("match", False)
            }     

            cols = st.columns(4)
            for idx, (file_path, data) in enumerate(local_only_files.items()):
                with cols[idx % 4]:
                    st.markdown(data['thumb_html'], unsafe_allow_html=True)
                    st.text(f"{data["filename"]}\n{data["local_timestamp"]}")
                    if st.button("Delete", key=f"delete_local_{idx}"):
                        os.remove(file_path)
                        st.success(f"Deleted {data["filename"]}")
            print('end processing local_only_files')

    if 'google_files_details' in st.session_state:
        with st.expander(f"☁️ Google Only Files ({st.session_state.google_only_count})", expanded=False):

            print('started processing google only files')
            if st.button("📥 Open All in New Tabs for Manual Download "):
                google_files_details = st.session_state['google_files_details']
                google_only_files = {
                    path: data
                    for path, data in google_files_details.items()
                    if not data.get("match", False)
                }
                for path, data in list(google_only_files.items()):
                    webbrowser.open_new_tab(data['product_url'])
                st.success("Opened all Google-only files in new browser tabs.")

            # Button to download all Google-only files
            if st.button("📥 Download All to 'Google_Only' Subfolder "):
                print('started downloading google only files')
                download_folder = os.path.join(local_folder, "Google_Only")
                os.makedirs(download_folder, exist_ok=True)
                downloaded_count = 0

                google_files_details = st.session_state['google_files_details']
                google_only_files = {
                    path: data
                    for path, data in google_files_details.items()
                    if not data.get("match", False)
                }
                for path, data in list(google_only_files.items()):
                    download_url = data['base_url'] + "=d"
                    save_path = os.path.join(download_folder, data['filename'])
                    print('Downloading:', download_url, 'to', save_path)
                    try:
                        response = requests.get(download_url)
                        if response.status_code == 200:
                            with open(save_path, 'wb') as f:
                                f.write(response.content)
                            downloaded_count += 1
                        else:
                            st.error(f"Failed to download {data['filename']}")
                    except Exception as e:
                        st.error(f"Error downloading {data['filename']}: {str(e)}")

                st.success(f"Downloaded {downloaded_count} file(s) to '{download_folder}'")
                script_path = r"E:\Primary\Photos\Tools\filechange.ps1"
                run_custom_powershell_script(script_path, download_folder)
                st.success(f"Powershell script executed on 'Google_Only' folder to fix the dates.")

            cols = st.columns(4)
            google_files_details = st.session_state['google_files_details']
            google_only_files = {
                path: data
                for path, data in google_files_details.items()
                if not data.get("match", False)
            }
            for idx, (media_id, data) in enumerate(google_only_files.items()):
                with cols[idx % 4]:
                    st.image(data["thumbnail_url"], width=150)
                    st.text(f"{data['filename']}\n{data['google_timestamp']}")
                    if st.button("Open", key=f"open_google_{idx}"):
                        webbrowser.open_new_tab(data['product_url'])
            print('end processing google only files')

    if 'local_files_detailed' in st.session_state and 'google_files_details' in st.session_state:
        with st.expander(f"🔁 Common Files (Matched Only) - {st.session_state.matched_count}", expanded=False):

            local_files_detailed = st.session_state['local_files_detailed']
            google_files_details = st.session_state['google_files_details']

            # Filter only matched records
            matched_items = {
                local_path: data for local_path, data in local_files_detailed.items() if data.get("match")
            }
            
             # Get unique match types for dropdown
            match_types = sorted(set(data.get("match_type") for data in matched_items.values() if data.get("match_type")))
            selected_match_type = st.selectbox("🔍 Filter by Match Type", ["All"] + match_types)

            # Apply filter if needed
            if selected_match_type != "All":
                matched_items = {
                    local_path: data for local_path, data in matched_items.items()
                    if data.get("match_type") == selected_match_type
                }

            st.markdown(f"### 🔗 Common Files (Filtered: {len(matched_items)})")

            for local_path, local_data in matched_items.items():
                google_media_id = local_data.get("linked_google_mediaid")
                google_data = google_files_details.get(google_media_id)

                if google_data:
                    col1, col2, col3 = st.columns([3, 3, 1])
                    
                    with col1:
                        st.markdown("**🖼️ Local File**")
                        st.text(f"Name: {local_data['filename']}")
                        st.text(f"Time: {local_data['local_timestamp']}")
                        st.markdown(local_data['thumb_html'], unsafe_allow_html=True)
                    
                    with col2:
                        st.markdown("**📸 Google File**")
                        st.text(f"Name: {google_data['filename']}")
                        st.text(f"Time: {google_data['google_timestamp']}")
                        st.markdown(f'<img src="{google_data["thumbnail_url"]}" width="160" />', unsafe_allow_html=True)

                    with col3:
                        st.markdown("**🔖 Match Info**")
                        st.text(f"Match: {local_data.get('match_type')}")

if __name__ == "__main__":
    main()