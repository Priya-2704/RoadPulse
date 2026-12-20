# RoadPulse

Live road conditions for hill roads in Uttarakhand during snowfall, built from voice notes sent by local drivers.

Built for the WeMakeDevs x AWS Winter Hacks (Dec 17-20, 2026).

- Live map: https://roadpulse.amplify.app
- Telegram bot: https://t.me/roadpulse_ind_bot
- Demo Video Link: https://youtu.be/Ch5dCsL3Bws?si=v7wGcuQlx3XyhJn-
## Problem

Every winter, snowfall and ice close or block hill roads in Uttarakhand, including routes around Chakrata, Mussoorie, Dhanaulti, Kanatal, Tyuni and Yamunotri. Taxi drivers, tourists and local people often do not know whether a road is open until they are already on it.

Some examples:

- In January 2026, the Chamoli administration temporarily closed the Mandal-Chopta, Gairsain, Gwaldam and Joshimath-Auli roads after vehicles began skidding on snow (ANI).
- Snowfall closed the Lokhandi, Koti Kanasar and Churani motor roads on the Chakrata-Mussoorie-Tyuni highway, and drivers were warned about frost making the snow slippery (Dainik Jagran).

Official closed-road lists from the state disaster management authority are useful, but they are published as daily PDF documents and mainly cover full closures. Conditions like "open but icy" or "only 4x4 vehicles can pass" change within hours and are mostly shared informally between drivers.

## Idea

Drivers already talk to each other about road conditions. This project turns that information into one simple, up-to-date status for each road.

1. A driver sends a short voice note in Hindi to a Telegram bot, for example: "Lokhandi ke aage barf hai, chain lagani padegi".
2. The voice note is converted to text with Amazon Transcribe.
3. The text is checked for the road name, the status (open / caution / closed), the condition (snow, ice, landslide, fog) and which vehicles can pass.
4. The report is saved and the road's overall status is recalculated from recent reports.
5. The bot replies with what it understood and the current status of that road.
6. Drivers can also ask, for example "Mussoorie road kaisa hai?", or type /roads to see every road's status in the chat.
7. Anyone can open the live map, where each road is coloured by its current status. The map refreshes every 30 seconds.

## Roads covered

| Road | District |
|---|---|
| Dehradun - Mussoorie | Dehradun |
| Mussoorie - Kempty Fall | Dehradun / Tehri |
| Mussoorie - Dhanaulti | Dehradun / Tehri |
| Dhanaulti - Kanatal - Chamba | Tehri |
| Chakrata - Lokhandi | Dehradun |
| Lokhandi - Koti Kanasar - Tyuni | Dehradun |
| Barkot - Janki Chatti (Yamunotri) | Uttarkashi |

When a sentence mentions places from more than one road (for example "Lokhandi se Tyuni"), the road with the most matching place names is chosen.

## How the road status is decided

Wrong information on a mountain road can be dangerous, so the app is careful about what it shows:

- Only reports from the last 3 hours are used.
- Recent reports count more than older ones.
- Each driver counts once per road, so one person cannot spam reports.
- If reports disagree, the road is marked as "conflicting reports".
- If there are no recent reports, the road is shown as "no recent information", never as safe.
- Official closures always override driver reports.

The road and status are found using keyword rules (Hindi and Roman spellings, with small spelling variations), not a large language model. This keeps it free, fast and predictable, which matters for safety information.

## Current status

Working:

- Telegram bot receives voice notes and audio files
- Hindi speech-to-text with Amazon Transcribe
- Road, status, condition and vehicle extraction (tested with 12 test sentences)
- Reports saved in DynamoDB, road status recalculated, reply sent back to the driver
- Questions about a road answered with its current status
- Live map website showing each road coloured by status
- Scheduled job every 15 minutes that expires old reports

Future work:

- Trace road lines exactly along the real roads (they are approximate now)
- Let people report from the website as well, with protection against spam
- Stronger protection against fake reports (for example verified drivers or taxi unions)
- Import official closures automatically from the state disaster management authority's daily lists
- More roads and districts
- Voice replies in Hindi using Amazon Polly
- A simple dashboard for trusted volunteers or police to mark official closures

## Architecture

- Telegram bot for drivers to send voice notes
- Amazon API Gateway (HTTP API) as the webhook URL for Telegram
- AWS Lambda `roadpulse-receive` (Python): checks the webhook secret, saves audio to S3, starts a Transcribe job
- Amazon S3 for audio and transcripts (deleted automatically after 7 days)
- Amazon Transcribe (Hindi, hi-IN) for speech-to-text
- Amazon EventBridge rule that runs the next Lambda when a transcription job finishes
- AWS Lambda `roadpulse-process` (Python): reads the transcript, extracts the report, saves it and replies
- Amazon DynamoDB tables `RoadPulseReports` (every report, auto-deleted after 7 days) and `RoadPulseRoads` (current status of each road)
- Amazon EventBridge Scheduler: runs the recompute job every 15 minutes so old reports expire
- AWS Lambda `roadpulse-get-roads` (Python) behind API Gateway: returns current road statuses to the map
- AWS Amplify Hosting for the map website (Leaflet with OpenStreetMap tiles)
- Amazon Polly to generate test audio

## Repository structure

```
backend/
  receive/lambda_function.py    Telegram webhook -> S3 -> Transcribe
  process/lambda_function.py    Transcript -> report -> DynamoDB -> reply
  process/roadlogic.py          Keyword extraction and road status logic
  process/test_roadlogic.py     Tests for the road logic
  get-roads/lambda_function.py  Road statuses for the map website
frontend/index.html             Map website (hosted on AWS Amplify)
test-audio/README.md            Test sentences and expected results
```

Run the tests:

```
cd backend/process
python test_roadlogic.py
```

## Security and cost

- The webhook only accepts requests that carry a secret token known to Telegram.
- Telegram user IDs are stored only as a salted hash.
- Bot token and secrets are kept in Lambda environment variables, never in this repo.
- Each Lambda has permission only for what it needs.
- The road status API only allows browser requests from the RoadPulse website (CORS).
- A road whose last report is older than 3 hours is shown as "no recent information", even on the map.
- Voice notes longer than 60 seconds or larger than 5 MB are rejected.
- Old audio and reports are deleted automatically.

## Users

- Taxi drivers and local drivers who travel hill roads in winter
- Tourists and residents who want to check a road before leaving

## Related work

- Google Maps and Mappls let users report road closures and accidents. They are built for city traffic and tap-based menus, with generic categories.
- The Uttarakhand State Disaster Management Authority and PWD publish closed-road lists, mostly as daily documents focused on full closures.
- Drivers share detailed, fast-changing conditions (chains needed, 4x4 only, ice) in WhatsApp groups, by voice, in Hindi. RoadPulse captures that same kind of information and adds freshness and trust rules. It could feed into official systems or map apps rather than replace them.

## Limitations

- The app depends on drivers sending reports. With no reports, it can only show "no recent information".
- Speech recognition may be less accurate with strong accents, background noise or mixed languages.
- The demo covers 7 roads in Dehradun, Tehri and Uttarkashi districts. Adding a road needs only its names and map line, no new logic.

## Demo data

The voice notes used for testing were generated with Amazon Polly or recorded by me. No real driver data was collected.

## AI tools used

- Claude (brainstorming, planning and code assistance)

##AWS Tools used
Amazon Polly
Amazon Transcribe
Amazon Lambda
Amazon DynamoDB
Amazon Amplify
Amazon EventBridge
Amazon API Gateway
Amazon S3
