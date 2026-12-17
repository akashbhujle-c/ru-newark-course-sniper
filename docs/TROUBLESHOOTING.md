# Troubleshooting

### The start file won't open
- **Mac: "cannot be opened because it is from an unidentified developer".** Right-click the file → **Open** → **Open**. You only need to do this once.
- **Mac: "permission denied".** Open Terminal, type `chmod +x ` (with a space at the end), drag the file into the window, and press Enter.
- **Windows: "Windows protected your PC".** Click **More info → Run anyway**.

### "Python 3.10+ is required" / "python is not recognized"
Install Python from python.org. On Windows, re-run the installer, choose **Modify**, and tick **Add Python to environment variables** (or uninstall and reinstall with *Add python.exe to PATH* ticked). Then restart your computer.

### The browser doesn't open, or shows "This site can't be reached"
- Make sure the Course Sniper window is still open and shows `Uvicorn running on http://127.0.0.1:8000`.
- Type **http://localhost:8000** into the browser yourself.
- **"Address already in use" / port 8000 busy:** another copy is already running, so close it. Or change the port: open `.env`, set `PORT=8001`, and visit http://localhost:8001.

### Yellow banner: "Rutgers Schedule of Classes is not responding"
Rutgers' site is down or slow; this sometimes happens during maintenance and on busy registration mornings. Course Sniper keeps retrying, waiting longer each time, and catches up on its own. Check whether https://classes.rutgers.edu/soc/ opens in your browser. If it doesn't, the problem is on Rutgers' side.

### "Index 12345 was not found…"
- Check that the right **semester** is selected.
- The section may be cancelled, or it may belong to New Brunswick or Camden rather than Newark.
- Search by course name instead and click **+ Monitor** from the results.

### A section shows OPEN, but WebReg won't let me in
Course Sniper only watches seats. WebReg can still refuse because of your registration time ticket, a prerequisite, a special permission requirement, a holds or major restriction, or because someone else took the seat first. Act fast when an alert comes.

### The WebReg button opens WebReg but the index isn't filled in
Sign in, choose the semester, and type the index number from the alert into the *Add courses* box. You can always use https://sims.rutgers.edu/webreg/.

### Test notification fails
The dashboard shows the reason under each channel:
| Message | Fix |
|---|---|
| `... not set in environment` | That setting is missing from `.env`. Add it, save, and **restart** Course Sniper. |
| `CERTIFICATE_VERIFY_FAILED` | Fixed in this version (Course Sniper uses its own certificate list). If you still see it, open Finder → Applications → Python 3.x and double-click **Install Certificates.command**. |
| `SMTP login failed` | For Gmail, use an **App Password**, not your normal password (see the alerts guide). |
| Discord `HTTP 401/404` | The webhook was deleted or copied wrong. Make a new one. |
| Telegram `HTTP 400 chat not found` | Send your bot a message first, then re-check the chat ID. |
| Telegram `HTTP 401` | The bot token is wrong. |
| Twilio `HTTP 400/401` | Check the SID and token, use `+1…` phone format, and on a trial account verify the recipient number first. |
| Desktop `no OS notification mechanism` | You're on a server. Use another channel. |

### Mac desktop pop-ups never appear
System Settings → Notifications → find **Script Editor** (or Terminal / Python) → turn on *Allow notifications*. Also turn off Focus / Do Not Disturb.

### I got no alert even though the seat opened
- Is the section **Active**, not Paused?
- Was your computer asleep? Use the cloud option for 24/7 monitoring.
- Seats can open and fill again in less than a minute. Lower the check interval to 30 seconds.
- Look at the **Activity** panel to see what happened and when.

### Start over
Close Course Sniper, then delete the `backend/data` folder. This erases your watch list and settings, but not `.env`. To reinstall everything, also delete the `.venv` folder.

### Check the Rutgers connection from the command line
Mac: open Terminal. Windows: open Command Prompt. Then go to the Course Sniper folder and run:
```
cd backend
../.venv/bin/python -m app.cli live-test --query computer       (Mac)
..\.venv\Scripts\python -m app.cli live-test --query computer   (Windows)
```
