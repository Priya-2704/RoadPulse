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
. Test audio

These test voice notes were generated with Amazon Polly (Hindi, voice: Kajal). They simulate driver reports. No real driver data was used.

The audio files themselves are kept in S3, not in this repo. The table below lists what each file says and what the system should produce for it.

| File | Sentence (Hindi) | Expected road | Expected result | Notes |
|---|---|---|---|---|
| test1 | चकराता रोड पर लोखंडी के आगे बहुत बर्फ है, छोटी गाड़ी नहीं जा रही, चेन लगानी पड़ेगी। | chakrata-lokhandi | caution | snow, chains needed, no small vehicles |
| test2 | देहरादून से मसूरी वाला रोड एकदम साफ़ है, कोई दिक्कत नहीं, गाड़ियाँ आराम से जा रही हैं। | dehradun-mussoorie | open | |
| test3 | धनौल्टी रोड बंद है, बर्फ की वजह से पुलिस ने गाड़ियाँ रोक दी हैं। | mussoorie-dhanaulti | closed | snow |
| test4 | केम्प्टी फॉल के पास सड़क पर पाला जमा है, गाड़ी फिसल रही है, धीरे चलाना। | mussoorie-kempty | caution | ice |
| test5 | ऊपर बर्फ गिर रही है, रोड बहुत खराब है। | none | bot asks which road | no road name on purpose |
| test6 | भाई चकराता साइड मत जाना, फुल स्नो है, सिर्फ फोर बाय फोर गाड़ी जा रही है। | chakrata-lokhandi | caution | 4x4 only, mixed Hindi and English |
| test7 | धनौल्टी रोड अभी खुल गया है, गाड़ियाँ जाने लगी हैं। | mussoorie-dhanaulti | open | conflicts with test3 |
| test8 | नहीं भाई, धनौल्टी रोड अभी भी बंद है, आगे जाम लगा हुआ है। | mussoorie-dhanaulti | closed | conflicts with test7 |
| test9 | चकराता रोड पर जेसीबी आ गई है, बर्फ हटाई जा रही है, एक घंटा लगेगा। | chakrata-lokhandi | caution | snow being cleared |
| test10 | चकराता रोड अब खुल गया है, सब गाड़ियाँ जा रही हैं, बस धीरे चलाना। | chakrata-lokhandi | open | road reopened |
| test11 | मसूरी रोड अभी कैसा है? | dehradun-mussoorie | query | question, not a report |
| test12 | क्या आज चकराता जा सकते हैं? | chakrata-lokhandi | query | question, not a report |

## Transcribe results so far

| File | Transcript from Amazon Transcribe (hi-IN) | Notes |
|---|---|---|
| test1 | चकराता रोड पर लोखंडी के आगे बहुत बर्फ है, छोटी गाड़ी नहीं जा रही, चैन लगानी पड़ेगी। | "चेन" came out as "चैन" |
| test5 | ऊपर बर्फ गिर रही है, रोड बहुत खराब है। | exact |
| test6 | भाई चकराता साइड मत जाना, फुल स्नो है, सिर्फ फॉर बी फॉर गाड़ी जा रही है। | "4x4" came out as "फॉर बी फॉर" |

These spelling differences are handled by keeping several variants of each keyword in `backend/process/roadlogic.py`.


## AI tools used

- Claude (brainstorming and planning)


## License

MIT
