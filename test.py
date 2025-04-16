import streamlit as st
import json
import os
import hashlib

def generate_key(section, media_id, filename):
    raw_key = f"{section}_{media_id}_{filename}"
    return hashlib.md5(raw_key.encode()).hexdigest()

def load_comparison_data(local_folder, month_year):
    comparison_file = os.path.join(local_folder, f'comparison_{month_year}.json')
    if os.path.exists(comparison_file):
        with open(comparison_file, 'r') as f:
            return json.load(f)
    return None

st.title("Google Photos Sync - Review Panel")

local_folder = st.text_input("Enter local photo folder path", "D:/Ganesh/PhotoSync/photos")
month_year = st.text_input("Enter month and year (e.g., 2023_12)", "2023_12")

# Load button
if st.button("Load Comparison Data"):
    data = load_comparison_data(local_folder, month_year)
    print(data)
    print('load comparison data')
    if data:
        st.session_state["comparison_data"] = data
        st.session_state["selections"] = {
            "google_only": {},
            "local_only": {},
            "common": {}
        }

# Main display block - run only if we have data in session
if "comparison_data" in st.session_state:
    data = st.session_state["comparison_data"]

    for section_name, title in [
        ("google_only", "Google-Only Files"),
        ("local_only", "Local-Only Files"),
        ("common", "Common Files"),
    ]:
        st.subheader(title)
        section_selection = st.session_state["selections"][section_name]

        for item in data.get(section_name, []):
            file_id = item.get("media_id", item["filename"])  # fallback to filename
            key = generate_key(section_name, file_id, item["filename"])
            if file_id not in section_selection:
                section_selection[file_id] = False  # initialize

            # Use checkbox with persistent state
            section_selection[file_id] = st.checkbox(
                f"{item['filename']}",
                value=section_selection[file_id],
                key=key
            )

    if st.button("Save Selections"):
        output = {
            section: [
                item for item in data.get(section, [])
                if st.session_state["selections"][section].get(
                    item.get("media_id", item["filename"]), False
                )
            ]
            for section in ["google_only", "local_only", "common"]
        }

        output_file = os.path.join(local_folder, f'selected_for_action_{month_year}.json')
        with open(output_file, "w") as f:
            json.dump(output, f, indent=2)

        st.success(f"Selections saved to {output_file}")