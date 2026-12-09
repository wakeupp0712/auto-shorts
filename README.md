# auto-shorts

Every day GitHub Actions picks a top Hacker News story, writes a 45s script with Gemini, voices it with edge-tts,
cuts free AI video clips (LTX-Video on Hugging Face, AI-image fallback) with burned-in captions, and uploads a YouTube Short. Nothing runs on your laptop after setup.

## One-time setup

Already done: GitHub repo, Google Cloud project `auto-shorts-517112`, YouTube Data API v3 enabled, consent screen drafted.

1. **Finish consent screen**: https://console.cloud.google.com/auth/overview?project=auto-shorts-517112
   tick the API User Data Policy box, then Continue, then Create.
2. **Publish the app** (otherwise the token dies after 7 days): Audience, then **Publish app**, then Confirm.
3. **OAuth client**: Clients, then Create client, then type **Desktop app**, then Create, then **Download JSON**.
   Save it in this folder as `client_secret.json` (it's gitignored).
4. Get the refresh token. This opens Google sign-in, and **the account/channel you pick here is where videos go**,
   not the account that owns the Cloud project. Sign in with the other account (or pick its channel if it has several),
   then Advanced, then continue:
   ```
   pip install -r requirements.txt
   python auth_once.py
   ```
5. **Gemini key** (free): https://aistudio.google.com/apikey
6. *(Optional, more free AI-video quota)* **Hugging Face token**: free account, then https://huggingface.co/settings/tokens (Read token), saved as secret `HF_TOKEN`
7. **Add the secrets** at https://github.com/Sidd0712/auto-shorts/settings/secrets/actions:
   `GEMINI_API_KEY`, `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`
8. **Test**: Actions, then daily-short, then Run workflow. The video lands on your channel as **Private**.
9. **Go public**: request the API audit (unaudited projects can only upload private videos):
   https://support.google.com/youtube/contact/yt_api_form. Once approved, add a repository
   *variable* `PRIVACY` = `public` under Settings, then Secrets and variables, then Actions, then Variables.

## Knobs
- Schedule: `.github/workflows/daily.yml` cron (default 14:30 UTC).
- Visuals: env `VIDEO_SCENES` = how many opening scenes are AI video (default 2, the free quota); the rest are AI images. `0` = images only.
- Voice: env `VOICE` (any edge-tts voice), speed `TTS_RATE` (default `+0%` = normal; `+25%` ≈ 1.25x). Model: env `GEMINI_MODEL`.
- Niche/style: the `PROMPT` in `main.py`.
- Local test without uploading: set `DRY_RUN=1` plus the Gemini key, run `python main.py`, and you get `final.mp4`.

## Channel watcher
watch.py runs daily (.github/workflows/watch.yml). On a milestone (subs, total views, or a video's views) it opens a GitHub issue with stats plus Gemini's advice, and GitHub emails you. It needs YT_REFRESH_TOKEN with read scopes: rerun auth_once.py once and replace that secret.
