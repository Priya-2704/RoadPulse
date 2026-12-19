"""
RoadPulse - process Lambda

Triggered by EventBridge when an Amazon Transcribe job finishes
(rule: source aws.transcribe, job name starting with "rp_").

It:
  1. reads the transcript from S3
  2. extracts road / status / condition / vehicle (roadlogic.py, keyword rules)
  3. saves the report in DynamoDB
  4. recomputes that road's status from recent reports
  5. replies to the driver on Telegram

Environment variables:
  BOT_TOKEN       Telegram bot token (never commit this)
  AUDIO_BUCKET    S3 bucket with transcripts/
  REPORTS_TABLE   DynamoDB table for reports   (default RoadPulseReports)
  ROADS_TABLE     DynamoDB table for roads     (default RoadPulseRoads)
  HASH_SALT       random string, used to hash Telegram user ids
"""

import hashlib
import json
import os
import time
import urllib.request
from datetime import datetime, timezone

import boto3
from boto3.dynamodb.conditions import Key

from roadlogic import ROADS, WINDOW_MINUTES, extract, compute_status

s3 = boto3.client("s3")
dynamodb = boto3.resource("dynamodb")

BOT_TOKEN = os.environ["BOT_TOKEN"]
BUCKET = os.environ["AUDIO_BUCKET"]
REPORTS = dynamodb.Table(os.environ.get("REPORTS_TABLE", "RoadPulseReports"))
ROADS_T = dynamodb.Table(os.environ.get("ROADS_TABLE", "RoadPulseRoads"))
HASH_SALT = os.environ.get("HASH_SALT", "")

TG_API = f"https://api.telegram.org/bot{BOT_TOKEN}"
REPORT_TTL_SECONDS = 7 * 24 * 3600  # DynamoDB deletes reports after 7 days

STATUS_TEXT = {
    "open": "OPEN",
    "caution": "CAUTION",
    "closed": "CLOSED",
    "conflicting": "CONFLICTING REPORTS",
    "unknown": "NO RECENT INFO",
}


# ---------- helpers ----------

MAP_URL = os.environ.get("MAP_URL", "https://roadpulse.amplify.app")


def send(chat_id, text):
    """Send a reply, always ending with a link to the live map."""
    text = f"{text}\n\nAll roads: /roads  ·  Live map: {MAP_URL}"
    try:
        data = json.dumps({"chat_id": chat_id, "text": text}).encode("utf-8")
        req = urllib.request.Request(f"{TG_API}/sendMessage", data=data,
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=10).read()
    except Exception as e:
        print("sendMessage failed:", repr(e))


def reporter_id(chat_id):
    """Store a hash instead of the real Telegram id (privacy)."""
    return hashlib.sha256(f"{HASH_SALT}{chat_id}".encode()).hexdigest()[:16]


def parse_job_name(job_name):
    # rp_<chat_id>_<message_id>_<timestamp>; chat_id can be negative for groups
    parts = job_name.split("_")
    return int(parts[1]), int(parts[2])


def read_transcript(job_name):
    obj = s3.get_object(Bucket=BUCKET, Key=f"transcripts/{job_name}.json")
    data = json.loads(obj["Body"].read())
    transcripts = data.get("results", {}).get("transcripts", [])
    return transcripts[0]["transcript"] if transcripts else ""


def minutes_ago(epoch):
    if not epoch:
        return ""
    mins = max(0, int((time.time() - epoch) // 60))
    return "just now" if mins < 1 else f"{mins} min ago"


def describe(road_id, result):
    name = ROADS[road_id]["name"]
    line = f"{name}: {STATUS_TEXT.get(result['status'], result['status'])}"
    details = result.get("condition", []) + result.get("vehicle", [])
    if result["status"] == "conflicting":
        line += "\nDrivers disagree right now. Please check before you travel."
    elif details:
        line += f" ({', '.join(details)})"
    if result.get("source") == "official":
        line += "\nSource: official closure"
    elif result.get("reporters"):
        line += (f"\nBased on {result['reporters']} driver(s), "
                 f"last report {minutes_ago(result.get('lastReportEpoch'))}")
    return line


# ---------- road status ----------

def load_recent_reports(road_id, now):
    since = datetime.fromtimestamp(now - WINDOW_MINUTES * 60, tz=timezone.utc).isoformat()
    resp = REPORTS.query(KeyConditionExpression=Key("roadId").eq(road_id) &
                         Key("createdAt").gte(since))
    return resp.get("Items", [])


def recompute_road(road_id, now=None):
    now = now or int(time.time())
    road_item = ROADS_T.get_item(Key={"roadId": road_id}).get("Item") or {}
    official = None
    if road_item.get("officialStatus"):
        official = {"status": road_item["officialStatus"],
                    "untilEpoch": int(road_item.get("officialUntilEpoch", 0))}

    result = compute_status(load_recent_reports(road_id, now), now, official)

    ROADS_T.update_item(
        Key={"roadId": road_id},
        UpdateExpression=("SET #n = :n, computedStatus = :s, statusSource = :src, "
                          "reporters = :r, lastReportEpoch = :l, conditions = :c, "
                          "vehicles = :v, updatedEpoch = :u"),
        ExpressionAttributeNames={"#n": "name"},
        ExpressionAttributeValues={
            ":n": ROADS[road_id]["name"],
            ":s": result["status"],
            ":src": result["source"],
            ":r": result["reporters"],
            ":l": result["lastReportEpoch"] or 0,
            ":c": result["condition"],
            ":v": result["vehicle"],
            ":u": now,
        },
    )
    return result


# ---------- main handler ----------

def recompute_all():
    """Run by EventBridge Scheduler every 15 minutes: expires old reports
    and makes sure every road has a row in the Roads table."""
    now = int(time.time())
    results = {}
    for road_id in ROADS:
        results[road_id] = recompute_road(road_id, now)["status"]
    print("Recomputed:", results)
    return {"status": "recomputed", "roads": results}


def lambda_handler(event, context):
    if event.get("action") == "recompute":
        return recompute_all()

    detail = event.get("detail", {})
    job_name = detail.get("TranscriptionJobName", "")
    status = detail.get("TranscriptionJobStatus")
    if not job_name.startswith("rp_"):
        return {"ignored": job_name}

    chat_id, message_id = parse_job_name(job_name)

    if status != "COMPLETED":
        print("Transcription failed:", job_name, detail.get("FailureReason"))
        send(chat_id, "Sorry, I could not understand that voice note. Please try again.")
        return {"status": "failed"}

    transcript = read_transcript(job_name)
    print("Transcript:", transcript)
    if not transcript.strip():
        send(chat_id, "I could not hear anything in that voice note. Please try again.")
        return {"status": "empty"}

    info = extract(transcript)
    print("Extracted:", json.dumps(info, ensure_ascii=False))

    heard = f"I heard: \"{transcript}\"\n\n"
    road_id = info["roadId"]

    # Driver is asking about a road
    if info["kind"] == "query":
        if not road_id:
            send(chat_id, heard + "Which road do you want to know about? "
                                  "Please say the road name.")
            return {"status": "query-no-road"}
        result = recompute_road(road_id)
        send(chat_id, heard + describe(road_id, result))
        return {"status": "query", "road": road_id}

    # Report without a road name, or without a clear condition
    if not road_id:
        names = ", ".join(r["name"] for r in ROADS.values())
        send(chat_id, heard + "Which road is this about? Please send it again with the "
                              f"road name.\nRoads covered: {names}")
        return {"status": "no-road"}
    if info["kind"] == "unclear":
        send(chat_id, heard + "Please say the road condition too "
                              "(open, snow, ice or closed).")
        return {"status": "unclear"}

    # Save the report
    now = int(time.time())
    REPORTS.put_item(Item={
        "roadId": road_id,
        "createdAt": datetime.fromtimestamp(now, tz=timezone.utc).isoformat() + f"#{message_id}",
        "createdAtEpoch": now,
        "reporter": reporter_id(chat_id),
        "status": info["status"],
        "condition": info["condition"],
        "vehicle": info["vehicle"],
        "transcript": transcript,
        "expiresAt": now + REPORT_TTL_SECONDS,
    })

    result = recompute_road(road_id, now)
    send(chat_id, heard + f"Thanks! Saved your report: {STATUS_TEXT[info['status']]}.\n\n"
                          f"Current status:\n{describe(road_id, result)}")
    return {"status": "saved", "road": road_id, "roadStatus": result["status"]}
