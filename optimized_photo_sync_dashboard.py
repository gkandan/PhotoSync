
import os
import streamlit as st
from PIL import Image
import imagehash
import json
import hashlib
from datetime import datetime
import base64
from io import BytesIO

# --- Configuration ---
LOCAL_PHOTOS_DIR = "D:/Media/Photos Organized"
GOOGLE_PHOTOS_JSON = "google_photos_data.json"
SELECTIONS_JSON = "selected_photos.json"

# --- Helper Functions ---
def get_month_name(month_num):
    return datetime(1900, month_num, 1).strftime('%b')

def get_folder_path(year, month):
    return os.path.join(LOCAL_PHOTOS_DIR, f"{month}_{get_month_name(month)}", str(year))

def list_files_with_extensions(folder_path, extensions):
    return sorted([
        os.path.join(folder_path, f)
        for f in os.listdir(folder_path)
        if f.lower().endswith(extensions) and os.path.isfile(os.path.join(folder_path, f))
    ])

def hash_image_file(file_path):
    try:
        with Image.open(file_path) as img:
            return str(imagehash.phash(img))
    except Exception:
        return None

def hash_google_photo(base64_data):
    try:
        image_data = base64.b64decode(base64_data)
        with Image.open(BytesIO(image_data)) as img:
            return str(imagehash.phash(img))
    except Exception:
        return None

def generate_file_hash(path_or_url):
    return hashlib.md5(path_or_url.encode()).hexdigest()

def load_google_photos_json():
    with open(GOOGLE_PHOTOS_JSON, "r", encoding="utf-8") as f:
        return json.load(f)

def load_selections():
    if os.path.exists(SELECTIONS_JSON):
        with open(SELECTIONS_JSON, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def save_selections(data):
    with open(SELECTIONS_JSON, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

def show_image_with_checkbox(key, label, img_bytes, default=False):
    st.image(img_bytes, width=150)
    return st.checkbox(label, key=key, value=default)

def find_matching_google_photo(local_hash, google_photos):
    for photo in google_photos:
        if photo.get("hash") == local_hash:
            return photo
    return None

# --- Streamlit App ---
st.title("📸 Photo Sync Dashboard")
year = st.number_input("Year", min_value=2000, max_value=datetime.now().year, value=datetime.now().year)
month = st.number_input("Month", min_value=1, max_value=12, value=datetime.now().month)

local_folder = get_folder_path(year, month)
st.write(f"Looking in local folder: `{local_folder}`")

if not os.path.exists(local_folder):
    st.error("Local folder does not exist.")
    st.stop()

local_files = list_files_with_extensions(local_folder, (".jpg", ".jpeg", ".png", ".mp4"))
google_photos = load_google_photos_json()
selections = load_selections()

# Filter Google Photos by selected year/month
google_filtered = [
    p for p in google_photos
    if p.get("creationTime", "").startswith(f"{year}-{month:02}")
]

# Build local hashes
local_hash_map = {}
for local_file in local_files:
    h = hash_image_file(local_file)
    if h:
        local_hash_map[local_file] = h

# Add hash to Google photos
for p in google_filtered:
    if "hash" not in p:
        p["hash"] = hash_google_photo(p["thumbnail"])

# Compare sets
local_hashes = set(local_hash_map.values())
google_hashes = {p.get("hash") for p in google_filtered if p.get("hash")}

# Categorize files
local_only = [f for f, h in local_hash_map.items() if h not in google_hashes]
google_only = [p for p in google_filtered if p.get("hash") not in local_hashes]
common = [f for f, h in local_hash_map.items() if h in google_hashes]

st.header("🖼️ Local-Only Files")
for file in local_only:
    with open(file, "rb") as img_f:
        img_data = img_f.read()
        hash_key = generate_file_hash(file)
        if show_image_with_checkbox(f"upload_{hash_key}", f"Upload: {os.path.basename(file)}", img_data):
            selections.setdefault("upload", []).append(file)
        if show_image_with_checkbox(f"delete_local_{hash_key}", f"Delete Local", img_data):
            selections.setdefault("delete_local", []).append(file)

st.header("🌐 Google-Only Files")
for photo in google_only:
    try:
        img_data = base64.b64decode(photo["thumbnail"])
        label = photo.get("filename", "unknown")
        hash_key = generate_file_hash(photo.get("url", label))
        if show_image_with_checkbox(f"download_{hash_key}", f"Download: {label}", img_data):
            selections.setdefault("download", []).append(photo)
        if show_image_with_checkbox(f"delete_google_{hash_key}", f"Delete Google", img_data):
            selections.setdefault("delete_google", []).append(photo)
    except Exception:
        st.write("Failed to render image.")

st.header("✅ Common Files")
for file in common:
    with open(file, "rb") as img_f:
        img_data = img_f.read()
        hash_key = generate_file_hash(file)
        if show_image_with_checkbox(f"delete_common_{hash_key}", f"Delete Both: {os.path.basename(file)}", img_data):
            selections.setdefault("delete_both", []).append(file)

# Save selections
if st.button("💾 Save Selections"):
    save_selections(selections)
    st.success("Selections saved!")

# Optional: Reset selections
if st.button("🔄 Reset Selections"):
    save_selections({})
    st.success("Selections reset!")
