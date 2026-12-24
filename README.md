# Dawoodi Bohra Azan for Home Assistant

![Illustration of a masjid with families walking in. The words say: Dawoodi Bohra Azan, beta testers wanted](docs/invite.png)

This free app plays azan at prayer times and two surahs a day on your speakers at home, and announces miqaat for today and tomorrow. You set everything up on one page, on a phone or a computer.

It works with **Google** speakers and screens (Home, Nest, Chromecast) and **Wi-Fi speakers** such as Sonos. Amazon Echo is not part of this beta.

This is a beta (test) version made by a volunteer. It is not an official app of any organisation.

## Before you start
You need:

- **Home Assistant**, the free smart home system, already running at home. It must be the **Home Assistant OS** type, such as Home Assistant Green, Yellow, a Raspberry Pi or a small computer. The app cannot run on a phone alone. If you do not have it yet, start with the [official installation guide](https://www.home-assistant.io/installation/).
- **An administrator login** for that Home Assistant.
- **A speaker:** Google Home, Nest or Chromecast, or a Wi-Fi speaker such as Sonos.
- **An azan recording:** an MP3 on your phone or computer, or a link to one.

To check your type, open Settings, then About, in Home Assistant. "Installation method" should say Home Assistant OS.

## Install (about 5 minutes)
You do not need a GitHub account, and there is nothing to download by hand.

**1. Add this page to your Home Assistant.** Press this button:

[![Add to my Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fmzahidhussain%2FHomeassistant-dawoodibohra)

The first time, it asks for the address of your Home Assistant. This is the address you normally open it with, for example `http://homeassistant.local:8123`. Then press **Open link** and **Add**.

<details><summary>The button does not work? Add it by hand</summary>

1. In Home Assistant, open **Settings**, then **Apps**, then **App store**. Older versions call these Add-ons and Add-on store.
2. Press the three dots at the top right and choose **Repositories**.
3. Paste `https://github.com/mzahidhussain/Homeassistant-dawoodibohra` and press **Add**.
</details>

**2. Install the app.** In the App store, search for **Dawoodi Bohra Azan**. If you do not see it, refresh the page. Open it and press **Install**. This can take a few minutes.

**3. Start it.** Press **Start**, then turn on **Show in sidebar** (or **Add to sidebar**).

**4. Open it.** Press **Azan** in the menu on the left. On a phone, open the menu first.

## Set up and test (about 10 minutes)
![Three phone screens from the app: today's prayer times, choosing speakers, and setting up a surah](docs/screens.png)

1. **Location:** choose your masjid or city. The prayer times change to match.
2. **Speakers:** choose Google, tick your speakers, set the volume, and choose a voice for the spoken notices.
3. **Prayers:** under Fajr azan, add your azan as an MP3 or a link. Wait until it says **Ready**, then press **Test now**. You should hear it. Press **Stop sound** to end it. Choose the same recording for Zawaal and Maghrib.
4. **Surahs:** add a surah, set the time and days, tick its name to turn it on, and press **Test now**.
5. **Miqaat:** tick **Announce miqaat**, choose the time and the speakers, and press **Test now**.
6. **Notifications:** tick your phone and press **Send a test notification**. Your phone needs the free Home Assistant app, signed in, with notifications allowed.
7. **Today:** tick **Play azan and surahs automatically**, then press **Save settings**. Nothing plays by itself until you do this.

After the next prayer time, look at **What has played** on the Today page. It shows what each speaker did.

## If something goes wrong
| What you see | What to do |
|---|---|
| No Apps or App store in Settings | Your Home Assistant is a type that cannot run apps, or your login is not an administrator |
| Your speaker is not listed | Open the Speakers page and follow the help there. The speaker must be on the same home network as Home Assistant |
| Test now makes no sound | Read the message on the screen. It names each speaker and says what went wrong |
| A recording says Problem | The message says why. YouTube links only play on Google screens and TVs |
| No alert on your phone | Allow notifications for the Home Assistant app in the phone's settings |

## Tell us how it went
Say which speakers you have, what you pressed, what happened, and the message you saw. A picture of the screen helps. Send it to the person who invited you, or open a [new report](https://github.com/mzahidhussain/Homeassistant-dawoodibohra/issues/new) (this needs a free GitHub account and is public). Never send passwords, codes or your home address.

## Update or remove
- **Update:** Home Assistant shows new versions under Settings. Press **Update**. Your settings and recordings are kept. Refresh the Azan page afterwards.
- **Remove:** open the app in Settings, Apps, and press **Uninstall**.

## What it does
| Item | When (you can change it) |
|---|---|
| Fajr azan | 10 minutes before Fajr, as a wake up |
| Zawaal azan | on time, for Zuhr |
| Zuhr ending | spoken 10 minutes before Zuhr ends |
| Maghrib notice | spoken 10 minutes before |
| Maghrib azan | on time |
| Two surahs | at the times and on the days you choose |
| Miqaat | spoken, and sent as an alert, for today and tomorrow only, at the time you choose |
| Notifications | azan times and miqaat on phones (Home Assistant app) and in the Home Assistant website |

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

**Alexa:** the app has an Alexa choice for spoken notices, but it has not been tested on a real Echo. Home Assistant can make an Echo speak, but cannot send it a recording from your home. Use Google or Wi-Fi speakers for azan and surahs. Recordings added from an https link and under 4 minutes are tried as a clip, but Amazon may refuse them.

## Privacy
Settings and recordings stay in Home Assistant. mumineen.org is sent only the coordinates of the city or masjid you choose, not your home address. Recordings (not settings) can be opened by devices on your home network, because speakers need to fetch them.
