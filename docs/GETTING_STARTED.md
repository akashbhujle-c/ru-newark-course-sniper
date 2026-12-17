# 🎯 RU-Newark Course Sniper

Course Sniper watches **closed** Rutgers University–Newark class sections for you. When a seat opens, it alerts you right away with a button that opens **WebReg**, where you register yourself.

- Uses Rutgers' own public **Schedule of Classes** data, the same data `classes.rutgers.edu/soc` shows. It never logs in anywhere and never uses tricks to get around limits.
- Search by course name (`data structures`), course code (`21:198:101`), course number (`101`), or 5-digit **index number** (`04624`).
- Watch as many sections as you like, and pause, resume or remove any of them.
- Alerts by **Email, Discord, Telegram, desktop pop-up, browser pop-up with a beep**, and optional **text message (Twilio)**.
- Never sends the same alert twice. Retries automatically when Rutgers' website is slow.

> ⚠️ Course Sniper does **not** register for you. You still need your registration time ticket, prerequisites and any special permission numbers. It is not affiliated with Rutgers University.

---

## Words you'll see
| Word | Meaning |
|---|---|
| **Index number** | The 5-digit number Rutgers gives each section (for example `04624`). It's what you type into WebReg. |
| **Dashboard** | The Course Sniper web page you use. On your computer it's at **http://localhost:8000**. |
| **Terminal / Command Prompt** | The text window where the app runs. Leave it open; closing it stops monitoring. |
| **`.env` file** | A plain text file in the Course Sniper folder that holds private settings such as passwords and tokens. Never share it. |

---

## Start it on your computer

**You need Python** (free). Get it from [python.org/downloads](https://www.python.org/downloads/).
- **Windows:** on the first install screen, tick **"Add python.exe to PATH"** before clicking *Install Now*.
- **Mac:** run the downloaded installer and accept the defaults.

Then:

| | Mac | Windows |
|---|---|---|
| 1 | Unzip the folder to a permanent place (e.g. *Documents*). | Unzip the folder to a permanent place (e.g. *Documents*). |
| 2 | Double-click **`start-mac.command`**. If macOS says it can't be opened, **right-click it → Open → Open**. | Double-click **`start-windows.bat`**. If a blue "Windows protected your PC" box appears, click **More info → Run anyway**. |
| 3 | Your web browser opens the dashboard. | Your web browser opens the dashboard. |

The first start takes about a minute because it downloads what it needs. After that it starts in seconds.

**Monitoring only runs while that window is open and your computer is awake.** To keep it running all the time, including when your computer is off, see the [cloud guide](DEPLOYMENT.md).

---

## Using the dashboard
1. **Pick your semester** (for example *Spring 2027*). The campus is already set to **Newark**.
2. **Search** for a course, then click **+ Monitor** next to the section you want, usually one marked **CLOSED**.
3. The **Monitored sections** list shows each section's status (OPEN or CLOSED), instructor, schedule and last check time. Each row has **Pause**, **Resume** and **Remove** buttons.
4. Under **Notifications**, switch on how you want to be told, click **Save**, then **Send test** to make sure the alert arrives.
5. Click **Enable** next to *Browser alerts* to get a pop-up and a beep while the dashboard is open.
6. When a seat opens, click **Register on WebReg ↗** right away, sign in with your NetID, and finish adding the class.

Course Sniper checks every 60 seconds by default. You can lower that to 30, which is as fast as Rutgers updates its seat data.

---

## More help
- 🔔 [Setting up each kind of alert](NOTIFICATIONS.md)
- ☁️ [Running it 24/7 in the cloud](DEPLOYMENT.md)
- 🛠️ [Something's not working](TROUBLESHOOTING.md)
- 🧑‍💻 [Technical details for developers](TECHNICAL.md)
