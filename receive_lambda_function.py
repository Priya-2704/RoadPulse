"""
RoadPulse - receive Lambda

Telegram sends every message to this function (through API Gateway).
For voice notes / audio files it:
  1. checks the request really came from Telegram (secret token)
  2. downloads the audio from Telegram
  3. saves it to S3 (incoming/...)
  4. starts an Amazon Transcribe job in Hindi (hi-IN)
  5. replies "received" to the driver

The transcript is picked up later by the `process` Lambda.

Environment variables (Lambda -> Configuration -> Environment variables):
  BOT_TOKEN          Telegram bot token from @BotFather   (never commit this)
  WEBHOOK_SECRET     random string you choose, also given to Telegram setWebhook
  AUDIO_BUCKET       S3 bucket name for audio + transcripts
  MAX_AUDIO_SECONDS  optional, default 60
  MAX_AUDIO_BYTES    optional, default 5 MB
"""

import base64
import json
import os
import time
import urllib.request

import boto3

s3 = boto3.client("s3")
transcribe = boto3.client("transcribe")
dynamodb = boto3.resource("dynamodb")

BOT_TOKEN = os.environ["BOT_TOKEN"]
WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"]
BUCKET = os.environ["AUDIO_BUCKET"]
MAX_SECONDS = int(os.environ.get("MAX_AUDIO_SECONDS", "60"))
MAX_BYTES = int(os.environ.get("MAX_AUDIO_BYTES", str(5 * 1024 * 1024)))
MAP_URL = os.environ.get("MAP_URL", "https://roadpulse.amplify.app")
ROADS_T = dynamodb.Table(os.environ.get("ROADS_TABLE", "RoadPulseRoads"))
STALE_SECONDS = 180 * 60  # same 3-hour rule as the map

TG_API = f"https://api.telegram.org/bot{BOT_TOKEN}"
TG_FILE = f"https://api.telegram.org/file/bot{BOT_TOKEN}"

# File extensions Amazon Transcribe accepts as MediaFormat
SUPPORTED_FORMATS = {"mp3", "mp4", "wav", "flac", "ogg", "amr", "webm", "m4a"}
EXT_ALIASES = {"oga": "ogg", "opus": "ogg", "mpeg": "mp3", "mpga": "mp3"}

WELCOME = (
    "Namaste! This is RoadPulse.\n\n"
    "Send a short voice note (Hindi is fine) about a hill road, for example:\n"
    "\"Chakrata road pe Lokhandi ke aage barf hai, chain lagani padegi\"\n\n"
    "Please mention the road name and what the condition is (open, snow, ice, closed).\n\n"
    "Type /roads to see the status of all roads.\n"
    f"Live map: {MAP_URL}"
)

STATUS_LABEL = {
    "closed": ("🔴", "CLOSED"),
    "conflicting": ("🟣", "CONFLICTING REPORTS"),
    "caution": ("🟡", "CAUTION"),
    "open": ("🟢", "OPEN"),
    "unknown": ("⚪", "NO RECENT INFO"),
}
STATUS_ORDER = ["closed", "conflicting", "caution", "open", "unknown"]


def roads_summary():
    """Text list of every road's current status, for the /roads command."""
    now = int(time.time())
    items = ROADS_T.scan().get("Items", [])
    rows = []
    for item in items:
        status = item.get("computedStatus", "unknown")
        last = int(item.get("lastReportEpoch") or 0)
        if item.get("statusSource") != "official" and (not last or now - last > STALE_SECONDS):
            status = "unknown"
        rows.append((status, item))
    rows.sort(key=lambda r: STATUS_ORDER.index(r[0]) if r[0] in STATUS_ORDER else 99)

    lines = ["Road status right now:", ""]
    for status, item in rows:
        icon, label = STATUS_LABEL.get(status, ("⚪", status.upper()))
        line = f"{icon} {item.get('name', item.get('roadId'))}: {label}"
        details = list(item.get("conditions") or []) + list(item.get("vehicles") or [])
        if status not in ("unknown", "conflicting") and details:
            line += f" ({', '.join(details)})"
        if status != "unknown" and item.get("lastReportEpoch"):
            mins = max(0, (now - int(item["lastReportEpoch"])) // 60)
            line += " · just now" if mins < 1 else f" · {mins} min ago"
        lines.append(line)
    if not rows:
        lines.append("No roads found.")
    lines += ["", f"Live map: {MAP_URL}"]
    return "\n".join(lines)


# ---------- Telegram helpers ----------

def tg_call(method, payload):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        f"{TG_API}/{method}",
        data=data,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read())


def send(chat_id, text):
    try:
        tg_call("sendMessage", {"chat_id": chat_id, "text": text})
    except Exception as e:  # never let a failed reply crash the function
        print("sendMessage failed:", repr(e))


def ok():
    # Always answer Telegram with 200, otherwise Telegram keeps retrying
    # the same update (which would waste Lambda/Transcribe calls).
    return {"statusCode": 200, "body": "ok"}


# ---------- audio helpers ----------

def normalise_ext(ext):
    ext = (ext or "").lower().strip(".")
    return EXT_ALIASES.get(ext, ext)


def get_audio_info(msg):
    """Return (file_id, duration_seconds_or_None, file_size_or_None, ext_or_None) or None."""
    if "voice" in msg:  # recorded voice note (ogg/opus)
        v = msg["voice"]
        return v["file_id"], v.get("duration"), v.get("file_size"), "ogg"

    if "audio" in msg:  # audio file sent as music (e.g. mp3 from Polly)
        a = msg["audio"]
        ext = None
        if a.get("file_name") and "." in a["file_name"]:
            ext = a["file_name"].rsplit(".", 1)[-1]
        elif a.get("mime_type", "").startswith("audio/"):
            ext = a["mime_type"].split("/")[-1]
        return a["file_id"], a.get("duration"), a.get("file_size"), normalise_ext(ext)

    doc = msg.get("document")
    if doc and doc.get("mime_type", "").startswith("audio/"):  # audio sent as a file
        ext = None
        if doc.get("file_name") and "." in doc["file_name"]:
            ext = doc["file_name"].rsplit(".", 1)[-1]
        else:
            ext = doc["mime_type"].split("/")[-1]
        return doc["file_id"], None, doc.get("file_size"), normalise_ext(ext)

    return None


# ---------- main handler ----------

def lambda_handler(event, context):
    # 1. Only accept requests that carry our secret token (set in setWebhook)
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    if headers.get("x-telegram-bot-api-secret-token") != WEBHOOK_SECRET:
        print("Rejected request: missing or wrong secret token")
        return {"statusCode": 403, "body": "forbidden"}

    # 2. Parse the Telegram update
    body = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body).decode("utf-8")
    try:
        update = json.loads(body)
    except json.JSONDecodeError:
        print("Bad JSON body")
        return ok()

    msg = update.get("message")
    if not msg:
        return ok()  # ignore edits, joins, etc.

    chat_id = msg["chat"]["id"]
    message_id = msg["message_id"]

    # 3. Text messages
    text = msg.get("text")
    if text is not None:
        if text.startswith("/start") or text.startswith("/help"):
            send(chat_id, WELCOME)
        elif text.startswith("/roads") or text.strip().lower() in ("roads", "status"):
            try:
                send(chat_id, roads_summary())
            except Exception as e:
                print("roads_summary failed:", repr(e))
                send(chat_id, f"Could not load road status right now. Live map: {MAP_URL}")
        else:
            send(chat_id, "Got your message. Please send a voice note about the road, "
                          "or type /roads to see all roads.")
        return ok()

    # 4. Audio messages
    info = get_audio_info(msg)
    if not info:
        send(chat_id, "Please send a voice note about the road condition.")
        return ok()

    file_id, duration, file_size, ext = info

    if duration and duration > MAX_SECONDS:
        send(chat_id, f"Voice note is too long. Please keep it under {MAX_SECONDS} seconds.")
        return ok()
    if file_size and file_size > MAX_BYTES:
        send(chat_id, "Audio file is too large. Please send a short voice note.")
        return ok()

    try:
        # 5. Download the audio from Telegram
        file_path = tg_call("getFile", {"file_id": file_id})["result"]["file_path"]
        if not ext and "." in file_path:
            ext = normalise_ext(file_path.rsplit(".", 1)[-1])
        if ext not in SUPPORTED_FORMATS:
            send(chat_id, "Sorry, this audio format is not supported. Please send a voice note.")
            return ok()

        with urllib.request.urlopen(f"{TG_FILE}/{file_path}", timeout=15) as resp:
            audio_bytes = resp.read(MAX_BYTES + 1)
        if len(audio_bytes) > MAX_BYTES:
            send(chat_id, "Audio file is too large. Please send a short voice note.")
            return ok()

        # 6. Save to S3
        audio_key = f"incoming/{chat_id}/{message_id}.{ext}"
        s3.put_object(Bucket=BUCKET, Key=audio_key, Body=audio_bytes)

        # 7. Start the Transcribe job. The job name carries chat_id and
        #    message_id so the process Lambda knows whom to reply to.
        job_name = f"rp_{chat_id}_{message_id}_{int(time.time())}"
        transcribe.start_transcription_job(
            TranscriptionJobName=job_name,
            LanguageCode="hi-IN",
            MediaFormat=ext,
            Media={"MediaFileUri": f"s3://{BUCKET}/{audio_key}"},
            OutputBucketName=BUCKET,
            OutputKey=f"transcripts/{job_name}.json",
        )
        print("Started transcription job:", job_name)

        send(chat_id, "Received. Processing your road update...")
    except Exception as e:
        print("Error handling audio:", repr(e))
        send(chat_id, "Sorry, something went wrong while processing your voice note. Please try again.")

    return ok()
