"""Run ONCE on your laptop: opens Google sign-in, prints the 3 values to store as GitHub secrets.
Needs client_secret.json (OAuth client, type "Desktop app") in this folder."""
import json
from google_auth_oauthlib.flow import InstalledAppFlow

flow = InstalledAppFlow.from_client_secrets_file("client_secret.json", ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly",
                                                 "https://www.googleapis.com/auth/yt-analytics.readonly"])
creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
c = json.load(open("client_secret.json"))["installed"]
print("\nYT_CLIENT_ID     =", c["client_id"])
print("YT_CLIENT_SECRET =", c["client_secret"])
print("YT_REFRESH_TOKEN =", creds.refresh_token)
