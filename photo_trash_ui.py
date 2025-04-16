import streamlit as st
import pandas as pd
import time
from googleapiclient.errors import HttpError
from sync_photos import authenticate_google_photos


def trash_media_items_from_df(service, df, batch_size=50, delay=1):
    media_ids = df['media_id'].dropna().tolist()
    total = len(media_ids)

    for i in range(0, total, batch_size):
        batch = media_ids[i:i + batch_size]
        try:
            # Optional: Remove from album if needed
            # service.mediaItems().batchRemoveMediaItemsFromAlbum(body={
            #     'mediaItemIds': batch
            # }).execute()

            service.mediaItems().batchTrash(body={
                'mediaItemIds': batch
            }).execute()

            st.success(f"Trashed items {i + 1}-{i + len(batch)}")
        except HttpError as error:
            st.error(f"Error trashing batch {i + 1}-{i + len(batch)}: {error}")
        time.sleep(delay)


st.set_page_config(page_title="Google Photos Trash Manager", layout="centered")
st.title("🗑️ Google Photos Trash Manager")

st.markdown("""
This tool allows you to delete (trash) photos from your Google Photos account by uploading a CSV file with `media_id`s.
Photos are moved to Trash (they can be recovered within 30 days).
""")

uploaded_file = st.file_uploader("Upload your CSV file with 'media_id' column:", type=['csv'])

if uploaded_file is not None:
    df = pd.read_csv(uploaded_file)
    st.write("### Preview of media IDs:")
    st.dataframe(df.head())

    if 'media_id' not in df.columns:
        st.error("CSV must contain a column named 'media_id'.")
    else:
        if st.button("🚨 Trash Media Items"):
            with st.spinner("Authenticating and deleting..."):
                service = authenticate_google_photos()
                trash_media_items_from_df(service, df)

            st.success("✅ Done! Check your Google Photos Trash.")
