# RoadPulse

Live road status for hill roads in Uttarakhand during snowfall, built from voice notes sent by local drivers.

Built for the WeMakeDevs x AWS Winter Hacks (Dec 17-20, 2026). This project is still in progress.

## Problem

Every winter, snowfall and ice close or block hill roads in Uttarakhand, including routes around Chakrata, Mussoorie, Dhanaulti and Auli. Taxi drivers, tourists and local people often do not know whether a road is open until they are already on it.

Some examples:

- In January 2026, the Chamoli administration temporarily closed the Mandal-Chopta, Gairsain, Gwaldam and Joshimath-Auli roads after vehicles began skidding on snow (ANI).
- Snowfall closed the Lokhandi, Koti Kanasar and Churani motor roads on the Chakrata-Mussoorie-Tyuni highway, and drivers were warned about frost making the snow slippery (Dainik Jagran).

Official closed-road lists from the state disaster management authority are useful, but they are published as daily PDF documents and mainly cover full closures. Conditions like "open but icy" or "only 4x4 vehicles can pass" change within hours and are mostly shared informally between drivers.

## Idea

Drivers already talk to each other about road conditions. This project turns that information into one simple, up-to-date map.

1. A driver sends a short voice note in Hindi to a Telegram bot, for example: "Lokhandi ke aage barf hai, chain lagani padegi".
2. The voice note is converted to text.
3. The text is analysed to find which road it is about, the road status (open / caution / closed), the condition (snow, ice, landslide, fog) and which vehicles can pass.
4. The road's status is updated on a map, along with how many drivers reported it and how recent the reports are.
5. Old reports expire after a few hours, so the map does not show outdated information.

## How the road status is decided

Wrong information on a mountain road can be dangerous, so the app is careful about what it shows:

- Only reports from the last 3 hours are used.
- Recent reports count more than older ones.
- Each driver counts once per road, so one person cannot spam reports.
- If reports disagree, the road is marked as "conflicting reports".
- If there are no recent reports, the road is shown as "no recent information", never as safe.
- Official closures always override driver reports.

## Architecture (planned)

- Telegram bot for drivers to send voice notes
- Amazon API Gateway and AWS Lambda (Python) to receive and process messages
- Amazon S3 to store audio temporarily
- Amazon Transcribe to convert Hindi speech to text
- Amazon Bedrock to extract road, status and condition from the text
- Amazon DynamoDB to store roads and reports
- Amazon EventBridge to trigger processing and expire old reports
- Amazon Location Service with MapLibre for the map
- React frontend hosted on AWS Amplify

## Users

- Taxi drivers and local drivers who travel hill roads in winter
- Tourists and residents who want to check a road before leaving

## Limitations

- The app depends on drivers sending reports. With no reports, it can only show "no recent information".
- Speech recognition may be less accurate with strong accents, background noise or mixed languages.
- The demo covers a small set of roads around Dehradun, Mussoorie and Chakrata.

## Demo data

The voice notes used for testing and the demo were recorded by me and some friends, and some test audio was generated using Amazon Polly. No real driver data was collected.

## AI tools used

- Claude (brainstorming and planning)

I will update this list as I build.

## License

MIT
