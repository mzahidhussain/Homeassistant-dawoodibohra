# Azan and Surah for Home Assistant

An app for Home Assistant OS that plays azan at prayer times, plays two surahs a day, and tells you about Islamic events.
Everything is set up on its own page in the Home Assistant sidebar.

## Install
1. In Home Assistant open **Settings > Apps > App store** (called Add-ons in older versions).
2. Open the menu at the top right, choose **Repositories**, and add `https://github.com/mzahidhussain/Homeassistant-dawoodibohra`.
3. Find **Azan and Surah**, press **Install**, then **Start**. Turn on **Show in sidebar**.
4. Open **Azan**. Choose your location, speakers, voice and recordings, press **Test now**, then turn on automatic playing.

It needs Home Assistant OS (or a Supervised install), because other installs do not support apps. No access token is needed.

## What it does
| Item | When (you can change it) |
|---|---|
| Fajr azan | 10 minutes before Fajr, as a wake up |
| Zawaal azan | on time, for Zuhr |
| Zuhr ending | spoken 10 minutes before Zuhr ends |
| Maghrib notice | spoken 10 minutes before |
| Maghrib azan | on time |
| Two surahs | at the times and on the days you choose |
| Islamic events | phone alert, website alert or spoken, for today and tomorrow only |
| Notifications | azan times and events on phones (Home Assistant app) and in the Home Assistant website |

- Prayer times, Islamic dates and events come from the public feed at mumineen.org for the masjid or city you choose. A year is saved, so azan still plays if the website is down. It is refreshed weekly.
- If an azan is playing when a surah is due, the surah waits. An azan or notice that is due during a surah stops the surah.
- The speaker's volume is put back afterwards. Sonos speakers also go back to what they were doing.
- Nothing plays automatically until you turn it on.

## Recordings
Upload a file, or paste a link and the app saves its own copy. You can do this on the Recordings page or right beside each azan and surah. These links work: any `http://` or `https://` file (including one on your home network), Amazon S3 (`s3://bucket/azan.mp3`, a public file link, or a signed link), and Google Drive, Dropbox and GitHub sharing links. Private files are refused because the app never asks for account keys. MP3, M4A, AAC, OGG, FLAC and WAV, up to 100 MB.

YouTube links can be added to the same list. YouTube plays them itself, so they only work on Google screens and TVs (not speaker-only devices, speaker groups, Sonos or Echo), need the internet, and may show adverts.

## Speakers
Open **Speakers** on the Azan page and choose **Google** or **Alexa**. Only that system is shown and played. Wi-Fi speakers (Sonos, Bluesound, HEOS, WiiM, MusicCast, Bose SoundTouch and others that Home Assistant supports) work beside either one.

The same page has step-by-step setup help for Google, Alexa (including the one-time password) and Wi-Fi speakers, for phone and computer.

**Alexa limit:** Home Assistant can make an Echo speak, but cannot send it a recording from your home. Use Google or Wi-Fi speakers for azan and surahs. Recordings added from an https link and under 4 minutes are tried as a clip, but Amazon may refuse them.

## Privacy
Settings and recordings stay in Home Assistant. mumineen.org is sent only the coordinates of the city or masjid you choose, not your home address. Recordings (not settings) can be opened by devices on your home network, because speakers need to fetch them.
