# photo_review_dashboard.py
import streamlit as st
import json
import csv
from datetime import datetime

st.set_page_config(page_title="Google Photos Review", layout="wide")

st.title("📷 Google Photos Review Dashboard")
st.markdown("Review, filter, and flag photos for manual deletion.")

uploaded_file = st.file_uploader("Upload photo metadata (JSON)", type=["json"])

if uploaded_file:
    data = json.load(uploaded_file)

    selected_items = []
    st.markdown("---")
    st.write(f"**Found {len(data)} media items**")

    for item in data:
        col1, col2 = st.columns([1, 5])
        with col1:
            st.image(item['thumbnail_url'], width=100)
        with col2:
            st.write(f"**Filename:** {item['filename']}")
            st.write(f"📅 Created: {item['creation_time']}")
            select = st.checkbox("Mark for deletion", key=item['media_id'])
            if select:
                selected_items.append(item)

    st.markdown("---")
    st.subheader("🧹 Export for Manual Deletion")

    if selected_items:
        st.success(f"{len(selected_items)} items selected.")

        export_filename = f"deletion_list_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        if st.button("Download CSV"):
            with open(export_filename, 'w', newline='') as f:
                writer = csv.DictWriter(f, fieldnames=["media_id", "filename", "creation_time", "thumbnail_url"])
                writer.writeheader()
                writer.writerows(selected_items)
            st.write(f"✅ CSV saved: `{export_filename}`")
    else:
        st.warning("No items selected.")

