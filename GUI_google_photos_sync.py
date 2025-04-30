import os
import io
import time
import shutil
from hashlib import md5
import re
from pillow_heif import register_heif_opener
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
import json
import re

register_heif_opener()

SCOPES = ['https://www.googleapis.com/auth/photoslibrary']
CREDENTIALS_PATH = 'credentials.json'
TOKEN_PATH = 'token.pickle'
CACHE_THUMBHTML = False
SHOW_HEIC = False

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

def fix_invalid_heic(file_path):
    # Create a temporary fixed version
    fixed_path = os.path.splitext(file_path)[0] + "_fixed.heic"
    try:
        subprocess.run(['magick', file_path, fixed_path], check=True)
        print(f"Re-encoded {file_path} into valid HEIC: {fixed_path}")
        return fixed_path
    except Exception as e:
        print(f"Failed to re-encode {file_path}: {e}")
        return None
    
def get_image_hash(image_path):
    try:
        with Image.open(image_path) as img:
            return imagehash.phash(img)
    except Exception as e:
        print(f"Error processing image {image_path}: {e}")
        return None

def find_similar_images(local_folder,local_files, google_files, year,threshold=5):
    similar_pairs = []
    local_hashes = {}
    google_folder = r"E:\Primary\GooglePhotos\Extracted\Takeout\Google Photos\Photos from "+str(year)
    for f in local_files:
        h = get_image_hash(f)
        if h:
            local_hashes[f] = h

    google_hashes = {}
    for f in google_files:
        #path = os.path.join(local_folder, "Google_Only", f)
        path = os.path.join(google_folder, f)
        h = get_image_hash(path)
        if h:
            google_hashes[f] = h
    #local_hashes = {f: get_image_hash(f) for f in local_files if get_image_hash(f)}
    #google_hashes = {f: get_image_hash(os.path.join(local_folder, "Google_Only",f)) for f in google_files if get_image_hash(os.path.join(local_folder, "Google_Only",f))}

    for local_path, local_hash in local_hashes.items():
        for google_path, google_hash in google_hashes.items():
            print (f"Comparing {local_path} with {google_path}: {local_hash - google_hash}")
            if local_hash - google_hash <= threshold:
                similar_pairs.append((local_path, google_path,local_hash - google_hash))
            elif (format_local_timestamp(local_path) == format_local_timestamp(os.path.join(google_folder, google_path))):
                similar_pairs.append((local_path, google_path,-1))
    return similar_pairs

def is_uuid_filename(filename):
    name = Path(filename).stem
    uuid_pattern = re.compile(
        r'^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$',
        re.IGNORECASE  # <-- This makes the match case-insensitive
    )
    return bool(uuid_pattern.match(name))

def find_similar_whatsapp(local_folder,local_files_detailed, google_files_details, similar_images):
    #print('Is UUID ',is_uuid_filename('A997D59C-6772-4FC3-ACE0-FE1BB6BEB520.jpg'))
    local_files_except_images = [(f, data["local_timestamp"]) for f, data in local_files_detailed.items() if data.get("match") is False 
                                 #and not Path(f).suffix.lower() in ['.jpg', '.jpeg', '.png'] 
                                 and not Path(f).name.startswith("IMG_")]
    print('local_files_except_images', local_files_except_images)
    google_files_except_images = [(data['filename'], data["google_timestamp"]) for f, data in google_files_details.items() if data.get("match") is False 
                                  #and not Path(data['filename']).suffix.lower() in ['.jpg', '.jpeg', '.png'] 
                                  and is_uuid_filename(data['filename'])]
    print('google_files_except_images', google_files_except_images)

    for local_file, local_timestamp in local_files_except_images:
        for google_file, google_timestamp in google_files_except_images:
            #print('comparing ',local_file, local_timestamp, google_file, google_timestamp)  
            if (local_timestamp == google_timestamp and Path(local_file).suffix.lower() == Path(google_file).suffix.lower()):
                similar_images.append((local_file, google_file,-1))
    return similar_images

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

MONTH_MAP = {
    '1_Jan': 1, '2_Feb': 2, '3_Mar': 3, '4_Apr': 4,
    '5_May': 5, '6_Jun': 6, '7_Jul': 7, '8_Aug': 8,
    '9_Sep': 9, '10_Oct': 10, '11_Nov': 11, '12_Dec': 12
}

REVERSE_MONTH_MAP = {v: k for k, v in MONTH_MAP.items()}

def check_local_files_month_year_match(base_folder, target_year):
    out_of_match = []

    for root, _, files in os.walk(base_folder):
        folder_name = os.path.basename(root)
        expected_month = MONTH_MAP.get(folder_name, None)

        for file in files:
            file_path = os.path.join(root, file)
            try:
                mtime = os.path.getmtime(file_path)
                dt = datetime.datetime.fromtimestamp(mtime)
                file_year = dt.year
                file_month = dt.month

                if file_year == target_year:
                    if expected_month and file_month != expected_month:
                        out_of_match.append({
                            'file_path': file_path,
                            'actual_year': file_year,
                            'actual_month': file_month,
                            'expected_month': expected_month
                        })
                else:
                    out_of_match.append({
                        'file_path': file_path,
                        'actual_year': file_year,
                        'actual_month': file_month,
                        'expected_month': expected_month
                    })

            except Exception as e:
                print(f"Error processing {file_path}: {e}")

    # Show mismatched files
    if out_of_match:
        print("\n⚠️ Out-of-Match Files:")
    else:
        print("✅ All files are in correct year/month folders.")

    return out_of_match

MONTH_REVERSE_MAP = {v: k for k, v in MONTH_MAP.items()}

def move_out_of_match_files(out_of_match, destination_root):
    for entry in out_of_match:
        src = entry['file_path']
        year = entry['actual_year']
        month = entry['actual_month']
        month_folder = MONTH_REVERSE_MAP.get(month, f"{month:02d}_Unknown")
        dest_dir = os.path.join(destination_root, str(year), month_folder)

        os.makedirs(dest_dir, exist_ok=True)
        filename = os.path.basename(src)
        dest_path = os.path.join(dest_dir, filename)

        # Avoid overwrite
        counter = 1
        while os.path.exists(dest_path):
            base, ext = os.path.splitext(filename)
            dest_path = os.path.join(dest_dir, f"{base}_{counter}{ext}")
            print(f"File already exists. Renaming to {dest_path}")
            counter += 1

        shutil.move(src, dest_path)

def get_local_files(local_folder, year, month):
    local_files_outside_of_time = {}
    local_files_detailed = {}
    for root, dirs, files in os.walk(local_folder):
        # Skip processing if the current root contains "Google_Only"
        if "Google_Only" in root.split(os.sep) or "IgnoreLocal" in root.split(os.sep):
            continue

        for file in files:
            if "Google_Final" in root.split(os.sep) and file.lower().endswith('.json'):
                continue
            file_path = os.path.join(root, file)
            file_mod_time = datetime.datetime.fromtimestamp(os.path.getmtime(file_path))
            if "IncludeLocal" in root.split(os.sep) or (file_mod_time.year == year and (file_mod_time.month == month or month == 0)):
                local_files_detailed[file_path] = {
                    "filename": file,
                    "normalized_local_filename" : normalize_filename(file),
                    "extra_normalized_local_filename" : extra_normalize_filename(file),
                    "thumb_html": generate_thumbnail(file_path) if CACHE_THUMBHTML else "No Caching",
                    "local_timestamp": format_local_timestamp(file_path),
                    "linked_google_mediaid": None,
                    "match_type": None,
                    "match": False}
            else:
                local_files_outside_of_time[file_path] = file
    return local_files_outside_of_time, local_files_detailed

def get_google_photos(service, year, month):
    google_files_details = {}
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

            google_files_details[media_id] = { "media_id": media_id,
                "filename": filename,
                "normalize_filename": normalize_filename(filename),
                "creation_time": creation_time,
                "google_timestamp": format_google_timestamp(creation_time),
                "mime_type": mime_type,
                "base_url": base_url,
                "thumbnail_url": generate_google_thumbnail(product_url,thumbnail_url),
                "product_url": product_url,
                "linked_local_filename": None,
                "match_type": None,
                "match": False
            }

        next_page_token = results.get('nextPageToken')
        if not next_page_token:
            break

    return google_files_details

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

def get_metadata_filename(file_name):
    base, ext = os.path.splitext(file_name)  # "IMG_2004(1)", ".HEIC"

    # UUID pattern: 8-4-4-4-12 hex characters (like a1b2c3d4-e5f6-7890-abcd-1234567890ab)
    uuid_pattern = r'^[A-Fa-f0-9]{8}-[A-Fa-f0-9]{4}-[A-Fa-f0-9]{4}-[A-Fa-f0-9]{4}-[A-Fa-f0-9]{12}$'

    if re.match(uuid_pattern, base):
        # If it's a UUID
        metadata_filename = f"{base}{ext}.suppl.json"
    else:
        # Check if (1) or similar exists
        match = re.search(r'\(\d+\)$', base)
        if match:
            index = match.start()
            new_base = base[:index]  # "IMG_2004"
            number = base[index:]    # "(1)"
            metadata_filename = f"{new_base}{ext}.supplemental-metadata{number}.json"
        else:
            metadata_filename = f"{base}{ext}.supplemental-metadata.json"

    return metadata_filename

def generate_thumbnail(file_path):
    #return ""
    ext = os.path.splitext(file_path)[1].lower()
    # For videos, return None so we know to call st.video()
    if ext in ['.mp4', '.mov', '.avi', '.mkv']:
        return f"""
                    <video width="150" controls>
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
            return f"<img src='data:image/jpeg;base64,{img_str}' width='150'  style='border-radius:10px; margin:5px;' >"
    except:
        return "(Preview unavailable)"

def get_heic_thumbnail(file_path, thumbnail_size=(150, 150)):
    image = Image.open(file_path)
    image.thumbnail(thumbnail_size)
    buf = io.BytesIO()
    image.save(buf, format="JPEG")
    return buf.getvalue()

def generate_google_thumbnail(product_url, thumbnail_url):
    return f'''
            <a href="{product_url}" target="_blank">
                <img src="{thumbnail_url}" width="150" style="border-radius:10px; margin:5px;" />
            </a>
            '''
def showThumnail(st, file_path):
    #st.markdown("Preview not available", unsafe_allow_html=True)
    #return ""
    SHOW_HEIC = st.session_state.SHOW_HEIC
    try:
        ext = os.path.splitext(file_path)[1].lower()
        if ext in ['.mp4', '.mov', '.avi', '.mkv']:
            st.markdown(
                """
                <style>
                video.stVideo {
                    width: 150px !important;
                    height: auto !important;
                    border-radius: 8px;
                }
                </style>
                """,
                unsafe_allow_html=True
            )
            # Display the video
            st.video(file_path, format="video/mp4")
        elif ext in ['.heic'] and SHOW_HEIC:
            try:
                thumb_bytes = get_heic_thumbnail(file_path)
                st.image(thumb_bytes, width=150)
            except Exception as e:
                st.error(f"Error: {e}")
            #st.markdown(generate_thumbnail(file_path), unsafe_allow_html=True)
        else:
            #thumb_html = generate_thumbnail(file_path) if CACHE_THUMBHTML else "No Caching"
            st.image(file_path, width=150)
            #st.markdown(thumb_html, unsafe_allow_html=True)
    except Exception as e:
        st.error(f"Error displaying thumbnail: {e}")

def generate_deleted_thumbnail_html():
    return """
    <div style="width: 120px; height: 120px; background-color: #ffe6e6; border: 2px dashed #ff4d4d; display: flex; align-items: center; justify-content: center; font-weight: bold; color: #cc0000; font-size: 12px; border-radius: 8px;">
        DELETED
    </div>
    """

def clear_all_session():
    for key in list(st.session_state.keys()):
        del st.session_state[key]

def extra_normalize_filename(filename):
    base, ext = os.path.splitext(filename)
    # Remove patterns like (1), (2), etc.
    cleaned_base = re.sub(r"\s*\(\d+\)$", "", base)
    return f"{cleaned_base}{ext}"

def link_files_by_match_type(local_files_detailed, google_files_detailed, match_type, SEARCH_ONLYON_UNMATCHED=True):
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
        ),
        "10_Match_MOV_HEIC_FileName_SameMonth": lambda local, google: (
            normalize_filename(local["extra_normalized_local_filename"]) == google["normalize_filename"] and 
            local["filename"].endswith(('.mov', '.MOV')) and google["filename"].endswith(('.heic', '.HEIC')) and
            local["local_timestamp"][:7] == google["google_timestamp"][:7]
        )
    }

    # Check if the passed match_type exists in the match_conditions
    if match_type not in match_conditions:
        raise ValueError(f"Invalid match_type: {match_type}")

    for local_path, local_data in local_files_detailed.items():
        if local_data["match_type"] is None:  # Only process unmatched local files
            for media_id, google_data in google_files_detailed.items():
                # Only process unmatched Google files except for 9_Match_MOV_HEIC_FileName_SameDate
                if google_data["match_type"] is None or  not SEARCH_ONLYON_UNMATCHED:  
                    # Apply the corresponding match condition
                    if match_conditions[match_type](local_data, google_data):
                        # Link them
                        local_files_detailed[local_path]["linked_google_mediaid"] = media_id
                        local_files_detailed[local_path]["match_type"] = match_type
                        local_files_detailed[local_path]["match"] = True

                        if SEARCH_ONLYON_UNMATCHED:
                            google_files_detailed[media_id]["linked_local_filename"] = local_data["filename"]
                            google_files_detailed[media_id]["match_type"] = match_type
                            google_files_detailed[media_id]["match"] = True
                        
                        match_count += 1
                        break  # Move to the next local file after the first match

    print(f"Linked {match_count} local files with {match_type.replace('_', ' ').title()}.")

def main():
    st.set_page_config(page_title="Google Photos Sync Dashboard",
        page_icon="📸",
        layout="wide",  # or "centered"
        initial_sidebar_state="expanded"  # or "collapsed", "auto"
    )
    #st.title("📸 Google Photos Sync Dashboard")
    if 'SHOW_HEIC' in st.session_state:
        SHOW_HEIC = st.session_state.SHOW_HEIC
    else:
        st.session_state.SHOW_HEIC = False

    year = st.number_input("Enter year:", min_value=2000, max_value=2100, value=2024)
    month = st.number_input("Enter month:", min_value=0, max_value=12, value=7)
    local_folder = fr"E:\Primary\Photos\{year}\{REVERSE_MONTH_MAP.get(month, f"{month:02}")}"
    col1, col2 = st.columns(2)
    with col2:
        override_folder_path = st.checkbox(f"Override Folder Path")
    with col1:
        local_folder = st.text_input("Enter local folder path:",value=local_folder if override_folder_path else r"E:\Primary\Photos\2024\7_Jul")

    # region Out of Files for Year
    # if st.button("Local files month wise organizing") and os.path.exists(local_folder):
    #     clear_all_session()
    #     out_of_match = check_local_files_month_year_match(local_folder, year)
    #     if out_of_match:
    #         st.session_state.out_of_match = out_of_match
    #         st.warning("⚠️ Some files are out of the expected year/month folder structure.")
    
    # if 'out_of_match' in st.session_state:
    #     with st.expander(f"📁 Out of Match Month/Year Files ({len(st.session_state.out_of_match)})", expanded=False):
    #         if st.button("🚚 Move mismatched files to TO_BE_MOVED for manual check"):
    #             move_dir = os.path.join(local_folder, "TO_BE_MOVED")
    #             move_out_of_match_files(st.session_state.out_of_match, move_dir)
    #             st.success(f"✅ Moved {len(st.session_state['out_of_match'])} files to: {move_dir}")
    #             st.session_state["mismatches"] = []

    #         if st.button("▶️ Run PowerShell Script on TO_BE_MOVED Folder "):
    #             script_path = r"E:\Primary\Photos\Tools\filechange.ps1"
    #             move_dir = os.path.join(local_folder, "TO_BE_MOVED")
    #             run_custom_powershell_script(script_path, move_dir)

    #         for entry in st.session_state.out_of_match:
    #             col1, col2 = st.columns(2)
    #             with col1:
    #                 #st.text(entry['file_path'])
    #                 st.markdown(generate_thumbnail(entry['file_path']), unsafe_allow_html=True)
    #                 open_key = md5(entry['file_path'].encode()).hexdigest()
    #                 if st.button(f"{entry['file_path']}", key=f"open_{open_key}", help="Open local file", on_click=open_file, args=(entry['file_path'],)):
    #                     pass
    #             with col2:
    #                 st.text(f"Actual: {entry['actual_year']}/{entry['actual_month']:02d}")
    #                 st.text(f"Expected: {year}/{entry['expected_month']}")
    # endregion

    col1, col2, col3, col4 = st.columns(4)

    with col1:
        CACHE_THUMBHTML = st.checkbox(f"CACHE THUMNAIL")
        if st.button("Compare Now") and os.path.exists(local_folder):
            clear_all_session()
            service = authenticate_google_photos()
            local_files_outside_of_time, local_files_detailed = get_local_files(local_folder, year, month)
            st.text(f"✅ Total local files: {len(local_files_detailed)}")
            st.text(f"✅ Total local files outside of time : {len(local_files_outside_of_time)}")
            google_files_details = get_google_photos(service, year, month)
            st.text(f"✅ Total google files: {len(google_files_details)}")
            
            # Call the function to link files
            link_files_by_match_type(local_files_detailed, google_files_details, "1_Full_Match_FileName_TimeStamp")
            link_files_by_match_type(local_files_detailed, google_files_details, "2_Match_ExtraFileName_TimeStamp")
            link_files_by_match_type(local_files_detailed, google_files_details, "3_Match_NormalizedFileName_TimeStamp")
            link_files_by_match_type(local_files_detailed, google_files_details, "4_Match_NormalizedOnExtraNormalized_FileName_TimeStamp")
            link_files_by_match_type(local_files_detailed, google_files_details, "5_Full_Match_FileName")
            link_files_by_match_type(local_files_detailed, google_files_details, "6_Match_ExtraFileName")
            link_files_by_match_type(local_files_detailed, google_files_details, "7_Match_NormalizedFileName")
            link_files_by_match_type(local_files_detailed, google_files_details, "8_Match_NormalizedOnExtraNormalized_FileName")
            link_files_by_match_type(local_files_detailed, google_files_details, "9_Match_MOV_HEIC_FileName_SameDate", SEARCH_ONLYON_UNMATCHED=False)
            link_files_by_match_type(local_files_detailed, google_files_details, "10_Match_MOV_HEIC_FileName_SameMonth", SEARCH_ONLYON_UNMATCHED=False)
            # After this call, local_files_detailed and google_files_detailed will be updated with the matches.
            
            st.session_state.local_files_outside_of_time = local_files_outside_of_time
            st.session_state.google_files_details = google_files_details
            st.session_state.local_files_detailed = local_files_detailed

            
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
        
    with col2:
        SHOW_HEIC = st.checkbox(f"SHOW HEIC")
        st.session_state.SHOW_HEIC = SHOW_HEIC

        if st.button("Find Visually Similar Images"):
            st.info("Comparing images... Please wait.")

            local_images = [f for f, data in st.session_state.local_files_detailed.items() if data.get("match") is False and Path(f).suffix.lower() in ['.jpg', '.jpeg', '.png']]
            google_images = [data['filename'] for f, data in st.session_state.google_files_details.items() if data.get("match") is False and Path(data['filename']).suffix.lower() in ['.jpg', '.jpeg', '.png']]

            # Show count
            st.write(f"Processing {len(local_images)} local images against {len(google_images)} Google images.")
            similar_images = find_similar_images(local_folder,local_images, google_images,year)       
            similar_images = find_similar_whatsapp(local_folder,st.session_state.local_files_detailed, st.session_state.google_files_details, similar_images)
            st.session_state.similar_images = similar_images

    with col3:
        option = st.selectbox(label = "Choose folder", options=["LocalOutside", "Local", "RenameMerged", "Google_Only", "IgnoreLocal","IncludeLocal","Google_Final"],index=0,label_visibility="collapsed")
        st.session_state.selected_folder = option
        print(st.session_state.selected_folder)

    with col4:
        if st.button("▶️ Run PowerShell Script on Folder"):
            script_path = r"E:\Primary\Photos\Tools\filechange.ps1"
            run_custom_powershell_script(script_path, os.path.join(local_folder, st.session_state.selected_folder))

    if 'local_files_detailed' in st.session_state:
        if st.button("IMG_E vs IMG_ on Local Only files") and os.path.exists(local_folder):
            st.info("Comparing IMG_E vs IMG_ on local only files... Please wait.")

            #Look at all other files 
            # Files that start with "IMG_E" and have no match
            local_img_e_files = [
                (f, normalize_filename(Path(f).name).replace("img_e","img_"), data["local_timestamp"])
                for f, data in st.session_state.local_files_detailed.items()
                if data.get("match") is False and Path(f).name.startswith("IMG_E")
            ]

            # Files that start with "IMG_" but NOT "IMG_E"
            local_img_files = [
                (f, normalize_filename(Path(f).name), data["local_timestamp"])
                for f, data in st.session_state.local_files_detailed.items()
                if Path(f).name.startswith("IMG_") and not Path(f).name.startswith("IMG_E")
            ]
            similar_images = []
            for f_edited, f_edited_name, timestamp_edited in local_img_e_files:
                for f, f_name, timestamp in local_img_files:
                    if f_edited_name == f_name:
                        edited_size = os.path.getsize(f_edited)
                        size = os.path.getsize(f)
                        ts_match = timestamp_edited == timestamp
                        if( edited_size > size):
                            similar_images.append((f_edited, f, -2 if ts_match else -20))
                        elif edited_size < size:
                            similar_images.append((f_edited, f, -3 if ts_match else -30))
                        else:
                            similar_images.append((f_edited, f, -4 if ts_match else -40))
                        break
                        
            local_subfolder = os.path.join(local_folder, "IMG_E_TO_BE_DELETED")
            moved_count = 0
            if similar_images: 
                os.makedirs(local_subfolder, exist_ok=True)
            for local_e, local, distance in similar_images:
                col1, col2, col3, col4 = st.columns(4)
                with col1:
                    st.text(Path(local_e).name)
                    st.text(f"{format_local_timestamp(local_e)}")
                    try:
                        st.image(local_e,  width=250)
                    except Exception as e:
                        st.text('No preview available')
                with col2:
                    st.text(Path(local).name)
                    st.text(f"{format_local_timestamp(local)}")
                    try:
                        st.image(local,  width=250)
                    except Exception as e:
                        st.text('No preview available')
                with col3:
                    st.text(f"Distance: {distance}") 
                with col4:
                    if distance == -2:
                        st.text(f"❌  IMG_E file is larger than IMG File")
                    elif distance == -3:
                        st.text(f"🟡  IMG_E file is smaller than IMG file")
                    elif distance == -4:
                        st.text(f"✅ IMG_E file is same size as IMG file")
                
                new_path = os.path.join(local_subfolder, os.path.basename(local_e))
                try:
                    os.rename(local_e, new_path)
                    moved_count += 1
                except Exception as e:
                    st.error(f"Failed to move {local_e}: {str(e)}")
            st.success(f"Moved {moved_count} file(s) to '{local_subfolder}'")

        # Create 4 columns
        col1, col2, col3, col4 = st.columns(4)

        # Place a checkbox in each column
        with col1:
            show_section_1 = st.checkbox(f"Local files outside time interval ({len(st.session_state.local_files_outside_of_time)})")

        with col2:
            show_section_2 = st.checkbox(f"🔁 Local only Files - {st.session_state.local_only_count}")

        with col3:
            show_section_3 = st.checkbox(f"☁️ Google Only Files ({st.session_state.google_only_count})")

        with col4:
            show_section_4 = st.checkbox(f"🔁 Common Files (Matched Only) - {st.session_state.matched_count}")

    if 'similar_images' in st.session_state:
        with st.expander(f"📁 Visually Similar Images between local only to google only ({len(st.session_state.similar_images)})", expanded=False):
            if st.session_state.similar_images:
                st.success(f"Found {len(st.session_state.similar_images)} visually similar pairs.")

                if st.button("Rename and merge local files for visual similar"):
                    renamed_count = 0
                    #rename_dir = os.path.join(local_folder, "RenameMerged")
                    rename_dir = local_folder
                    for l_path, g_name, distance in st.session_state.similar_images:
                        original_dir = os.path.dirname(l_path)
                        os.makedirs(rename_dir, exist_ok=True)

                        new_path = os.path.join(rename_dir, g_name)

                        try:
                            if os.path.abspath(l_path) != os.path.abspath(new_path):
                                os.rename(l_path, new_path)
                                local_files_detailed[new_path] = local_files_detailed[l_path]
                                local_files_detailed[new_path]["thumb_html"] = generate_thumbnail(new_path) if CACHE_THUMBHTML else "No Caching"
                                local_files_detailed[new_path]["match_type"] = "Visual Similar"
                                local_files_detailed[new_path]["match"] = True
                                del local_files_detailed[l_path]
                                renamed_count += 1
                        except Exception as e:
                            st.error(f"Failed to rename {l_path} → {new_path}: {e}")

                    st.success(f"Renamed and moved {renamed_count} local files to 'RenameMerged' folders.")

                for local, google, distance in st.session_state.similar_images:
                    col1, col2, col3, col4 = st.columns(4)
                    match = False
                    with col1:
                        st.text(Path(local).name)
                        st.text(f"{format_local_timestamp(local)}")
                        st.image(local,  width=250)
                    with col2:
                        for media_id, item in st.session_state.google_files_details.items():
                            if item["filename"] == google:
                                st.text(f"{item['filename']}")
                                st.text(f"{item['google_timestamp']}")
                                match = f"{format_local_timestamp(local)}" == f"{item['google_timestamp']}"
                                #st.image(item["thumbnail_url"], width=250)
                                st.markdown(
                                    f"{item['thumbnail_url']}",
                                    unsafe_allow_html=True
                                )
                                #if st.button("Open", key=f"open_visual_similar_google_{item['filename']}_{local}"):
                                #    webbrowser.open_new_tab(item['product_url'])
                                #    print("Opening Google Photos URL:", item['product_url'])
                                break
                        #st.image(google, caption="Google", width=250)
                        #st.text(Path(google).name)
                    with col3:
                        st.text(f"Distance: {distance}") 
                    with col4:
                        if match:
                                if distance == -1:
                                    st.text(f"🟡  Only Filestamp match found")
                                else:
                                    st.text(f"✅ Visual Match found")
                        else:
                            if distance == -1:
                                st.text(f"❌❌ Mismatch with google local timestamp and google url timestamp, only local filestamp match found")
                            else:
                                st.text(f"🟡 No Timestamp match found")
            else:
                st.warning("No visually similar images found.")
    
    if 'local_files_outside_of_time' in st.session_state and show_section_1:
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
                        thumb_html = generate_thumbnail(file_path) if CACHE_THUMBHTML else "No Caching"
                        st.markdown(thumb_html, unsafe_allow_html=True)

                    st.text(f"{filename}\n{format_local_timestamp(file_path)}")

                    if st.button("Delete", key=f"delete_local_outside_{idx}"):
                        os.remove(file_path)
                        st.success(f"Deleted {filename}")

    if 'local_files_detailed' in st.session_state and show_section_2:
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
                        local_files_detailed[new_path] = local_files_detailed[file_path]
                        local_files_detailed[new_path]["thumb_html"] = generate_thumbnail(new_path) if CACHE_THUMBHTML else "No Caching"
                        del local_files_detailed[file_path]
                    except Exception as e:
                        st.error(f"Failed to move {file_path}: {str(e)}")
                st.success(f"Moved {moved_count} file(s) to '{local_subfolder}'")
            
            if st.button("📂 Move All to 'IgnoreLocalOnly' Subfolder"):
                local_subfolder = os.path.join(local_folder, "IgnoreLocal")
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
                        #local_files_detailed[new_path] = local_files_detailed[file_path]
                        #local_files_detailed[new_path]["thumb_html"] = generate_thumbnail(new_path) if CACHE_THUMBHTML else "No Caching"
                        del local_files_detailed[file_path]
                    except Exception as e:
                        st.error(f"Failed to move {file_path}: {str(e)}")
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
                    if CACHE_THUMBHTML:
                        st.markdown(data['thumb_html'], unsafe_allow_html=True)  
                    else: 
                        showThumnail(st, file_path)
                    st.text(f"{data["filename"]}\n{data["local_timestamp"]}")
                    if st.button("Delete", key=f"delete_local_{idx}"):
                        os.remove(file_path)
                        print(f"Deleted {data["filename"]}")
                        local_files_detailed[file_path]['thumb_html'] = generate_deleted_thumbnail_html()
                        st.success(f"Deleted {data["filename"]}")
                        
                    
            print('end processing local_only_files')

    if 'google_files_details' in st.session_state and show_section_3:
        with st.expander(f"☁️ Google Only Files ({st.session_state.google_only_count})", expanded=False):

            cols = st.columns(4)
            col1, col2, col3, col4 = st.columns(4)

            # region "Google only "
            print('started processing google only files')

            with col1:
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

            with col2:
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
                        print('Downloading to ',save_path)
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

            with col3:
                if st.button("📂 Copy from GoogleTakeout 'Google_Final' Subfolder "):
                    print('started copying google only files from takeout')
                    download_folder = os.path.join(local_folder, "Google_Final")
                    os.makedirs(download_folder, exist_ok=True)
                    downloaded_count = 0

                    google_files_details = st.session_state['google_files_details']
                    google_only_files = {
                        path: data
                        for path, data in google_files_details.items()
                        if not data.get("match", False)
                    }
                    google_folder = r"E:\Primary\GooglePhotos\Extracted\Takeout\Google Photos\Photos from "+str(year)

                    for path, data in list(google_only_files.items()):
                        source_path = os.path.join(google_folder, data['filename'])
                        save_path = os.path.join(download_folder, data['filename'])
                        print('Copying to', save_path)
                        try:
                            if os.path.exists(source_path):
                                shutil.copy2(source_path, save_path)
                                downloaded_count += 1

                                # Try to find the corresponding JSON metadata file
                                json_filename = get_metadata_filename(data['filename'])
                                json_path = os.path.join(google_folder, json_filename)
                                json_save_path = os.path.join(download_folder, json_filename)
                                print('Copying to', json_save_path)

                                if os.path.exists(json_path):
                                    shutil.copy2(json_path, json_save_path)
                                    with open(json_path, 'r', encoding='utf-8') as f:
                                        metadata = json.load(f)

                                    # Prepare exiftool command
                                    exif_args = []

                                    # Set creation date
                                    if 'photoTakenTime' in metadata:
                                        timestamp = metadata['photoTakenTime']['timestamp']
                                        timestamp = int(timestamp)
                                        dt = datetime.datetime.fromtimestamp(timestamp, tz=datetime.timezone.utc)
                                        formatted_time = dt.strftime('%Y:%m:%d %H:%M:%S')
                                        exif_args += [
                                            '-DateTimeOriginal=' + formatted_time,
                                            '-CreateDate=' + formatted_time,
                                            '-ModifyDate=' + formatted_time,
                                            '-FileCreateDate=' + formatted_time,
                                            '-FileModifyDate=' + formatted_time
                                        ]
                                        if timestamp:
                                            timestamp = int(timestamp)
                                            formatted_time = time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(timestamp))
                                            # Update file system dates: creation and modified
                                            os.utime(save_path, (timestamp, timestamp))  # (access time, modification time)
                                            print(f"Updated file system dates for {save_path} to {formatted_time}")

                                    # Set GPS info
                                    if 'geoData' in metadata and metadata['geoData']:
                                        geo = metadata['geoData']
                                        if geo.get('latitude') and geo.get('longitude'):
                                            exif_args += [
                                                f"-GPSLatitude={geo['latitude']}",
                                                f"-GPSLongitude={geo['longitude']}",
                                                "-GPSLatitudeRef=N" if geo['latitude'] >= 0 else "-GPSLatitudeRef=S",
                                                "-GPSLongitudeRef=E" if geo['longitude'] >= 0 else "-GPSLongitudeRef=W",
                                            ]
                                        if geo.get('altitude') is not None:
                                            exif_args.append(f"-GPSAltitude={geo['altitude']}")

                                    # Run exiftool to update the copied HEIC
                                    if exif_args:
                                        print(f"Applying exiftool to {save_path}")
                                        result = subprocess.run(
                                            ['exiftool', *exif_args, '-overwrite_original', save_path],
                                            capture_output=True,
                                            text=True
                                        )
                                        if result.returncode != 0:
                                            print(f"Exiftool error: {result.stderr}")
                                            """ 
                                            if "Not a valid HEIC" in result.stderr:
                                                print(f"Detected invalid HEIC: {save_path}")

                                                # Attempt to fix the HEIC file
                                                fixed_save_path = fix_invalid_heic(save_path)
                                                if fixed_save_path and os.path.exists(fixed_save_path):
                                                    # Now apply exiftool to the fixed file
                                                    subprocess.run(
                                                        ['exiftool', *exif_args, '-overwrite_original', fixed_save_path],
                                                        check=True
                                                    )
                                                    print("Exif metadata applied to fixed file.")

                                                    # (Optional) Replace old file
                                                    os.remove(save_path)
                                                    os.rename(fixed_save_path, save_path)
                                                    print(f"Replaced original broken HEIC with fixed version.")
                                                else:
                                                    print(f"Failed to fix and reapply metadata to {save_path}")
                                            else:
                                                print(f"Exiftool error: {result.stderr}")
                                            """
                                        else:
                                            print(f"Exif metadata applied to {save_path}")

                                else:
                                    print(f"No metadata JSON found for {data['filename']} at {json_path}")

                            else:
                                st.error(f"Source file not found: {source_path}")
                        except Exception as e:
                            st.error(f"Error copying {data['filename']}: {e}")
                    st.success(f"Copied {downloaded_count} file(s) to '{download_folder}'")
            with col4:
                pass

            cols = st.columns(4)
            google_files_details = st.session_state['google_files_details']
            google_only_files = {
                path: data
                for path, data in google_files_details.items()
                if not data.get("match", False)
            }
            for idx, (media_id, data) in enumerate(google_only_files.items()):
                with cols[idx % 4]:
                    st.markdown(
                            f"{data['thumbnail_url']}",
                            unsafe_allow_html=True
                        )
                    #st.image(data["thumbnail_url"], width=150)
                    st.text(f"{data['filename']}\n{data['google_timestamp']}")
            print('end processing google only files')
            # endregion

    if 'local_files_detailed' in st.session_state and 'google_files_details' in st.session_state and show_section_4:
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
                    col1, col2, col3 = st.columns(3)
                    
                    with col1:
                        st.markdown("**Local**")
                        if CACHE_THUMBHTML:
                            st.markdown(local_data["thumb_html"], unsafe_allow_html=True)
                        else:
                            showThumnail(st, local_path)
                        open_key = md5(local_path.encode()).hexdigest()
                        st.text(f"{local_data['local_timestamp']}")
                        if st.button(f"{local_data['filename']}", key=f"open_{open_key}", help="Open local file", on_click=open_file, args=(local_path,)):
                            pass
                        
                        #if st.button(f"Open File_{local_data['filename']}"):
                            #open_file(local_path)
                    
                    with col2:
                        st.markdown("**Google**")
                        st.markdown(
                            f"{google_data['thumbnail_url']}",
                            unsafe_allow_html=True
                        )
                        #st.image(google_data["thumbnail_url"], width=150)
                        st.text(f"{google_data['google_timestamp']}")
                        st.text(f"{google_data['filename']}")
                        

                    with col3:
                        if "TimeStamp" in local_data.get('match_type'):
                            st.text(f"✅ {local_data.get('match_type')}")
                        else:
                            st.text(f"🟡 {local_data.get('match_type')}")

if __name__ == "__main__":
    main()