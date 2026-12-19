"""
RoadPulse - get-roads Lambda

Called by the map website (GET request through API Gateway).
Returns the current status of every road from the RoadPulseRoads table.

Environment variables:
  ROADS_TABLE   DynamoDB table for roads (default RoadPulseRoads)
  STALE_MINUTES optional, default 180. A status older than this is shown as "unknown".
"""

import json
import os
import time
from decimal import Decimal

import boto3

dynamodb = boto3.resource("dynamodb")
ROADS_T = dynamodb.Table(os.environ.get("ROADS_TABLE", "RoadPulseRoads"))
STALE_SECONDS = int(os.environ.get("STALE_MINUTES", "180")) * 60

HEADERS = {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": "*",      # the map page can be on any domain
    "Cache-Control": "no-store",
}


def to_plain(value):
    """DynamoDB returns numbers as Decimal; convert them for JSON."""
    if isinstance(value, Decimal):
        return int(value) if value % 1 == 0 else float(value)
    if isinstance(value, list):
        return [to_plain(v) for v in value]
    if isinstance(value, dict):
        return {k: to_plain(v) for k, v in value.items()}
    return value


def lambda_handler(event, context):
    now = int(time.time())
    items = ROADS_T.scan().get("Items", [])

    roads = []
    for item in items:
        road = to_plain(item)
        last = road.get("lastReportEpoch") or 0
        # Safety: if the last report is too old, never show the old status
        if road.get("statusSource") != "official" and last and now - last > STALE_SECONDS:
            road["computedStatus"] = "unknown"
            road["reporters"] = 0
        roads.append({
            "roadId": road.get("roadId"),
            "name": road.get("name"),
            "status": road.get("computedStatus", "unknown"),
            "source": road.get("statusSource", "drivers"),
            "reporters": road.get("reporters", 0),
            "lastReportEpoch": last or None,
            "conditions": road.get("conditions", []),
            "vehicles": road.get("vehicles", []),
            "updatedEpoch": road.get("updatedEpoch"),
        })

    return {
        "statusCode": 200,
        "headers": HEADERS,
        "body": json.dumps({"generatedAt": now, "roads": roads}),
    }
