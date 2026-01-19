import os
import time
import uuid
import glob
import json
import logging
from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
import yt_dlp
from apscheduler.schedulers.background import BackgroundScheduler

# --- SETUP ---
app = FastAPI()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

DOWNLOAD_DIR = "downloads"
BASE_URL = os.getenv("APP_URL", "http://localhost:8000").rstrip("/")
COOKIES_JSON_RAW = os.getenv("COOKIES_JSON", "[]") # We will paste your JSON here in Coolify
MASTER_COOKIE_FILE = "cookies.txt"

os.makedirs(DOWNLOAD_DIR, exist_ok=True)
app.mount("/files", StaticFiles(directory=DOWNLOAD_DIR), name="files")

# --- HELPER: CONVERT JSON COOKIES TO NETSCAPE FORMAT ---
def setup_cookies():
    try:
        cookies = json.loads(COOKIES_JSON_RAW)
        if not cookies:
            logger.warning("No cookies found in Env Var.")
            return

        with open(MASTER_COOKIE_FILE, 'w') as f:
            f.write("# Netscape HTTP Cookie File\n")
            for c in cookies:
                # Convert booleans to CAPS string
                domain = c.get('domain', '')
                flag = "TRUE" if domain.startswith('.') else "FALSE"
                path = c.get('path', '/')
                secure = "TRUE" if c.get('secure') else "FALSE"
                expiration = str(int(c.get('expirationDate', 0)))
                name = c.get('name', '')
                value = c.get('value', '')
                
                # Write tab-separated line
                f.write(f"{domain}\t{flag}\t{path}\t{secure}\t{expiration}\t{name}\t{value}\n")
        
        logger.info("Cookies successfully converted and saved.")
    except Exception as e:
        logger.error(f"Error parsing cookies: {e}")

# Run cookie setup on startup
setup_cookies()

# --- CLEANUP JOB (10 Minutes) ---
def cleanup_old_files():
    cutoff = time.time() - (10 * 60) # 10 mins
    files = glob.glob(os.path.join(DOWNLOAD_DIR, "*"))
    for f in files:
        if os.path.isfile(f) and os.path.getmtime(f) < cutoff:
            try:
                os.remove(f)
            except Exception:
                pass

scheduler = BackgroundScheduler()
scheduler.add_job(cleanup_old_files, 'interval', minutes=1)
scheduler.start()

# --- API ENDPOINT (GET) ---
@app.get("/download")
async def download_video(url: str = Query(..., description="YouTube Shorts URL")):
    
    file_id = str(uuid.uuid4())
    filename_template = f"{DOWNLOAD_DIR}/{file_id}.%(ext)s"
    
    # Options for 360p-ish quality on Shorts
    ydl_opts = {
        'format': 'bestvideo[height<=480]+bestaudio/best[height<=480]', 
        'outtmpl': filename_template,
        'merge_output_format': 'mp4',
        'noplaylist': True,
        'quiet': True,
        'nocheckcertificate': True,
        'cookiefile': MASTER_COOKIE_FILE # Use the converted file
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            filename = ydl.prepare_filename(info)
            final_filename = os.path.splitext(os.path.basename(filename))[0] + ".mp4"
            
        return {
            "status": "success",
            "title": info.get('title', 'Video'),
            "quality": "360p",
            "download_url": f"{BASE_URL}/files/{final_filename}"
        }

    except Exception as e:
        logger.error(f"Download error: {e}")
        raise HTTPException(status_code=500, detail="Download failed. YouTube might have blocked the request.")
