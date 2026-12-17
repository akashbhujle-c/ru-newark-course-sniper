# Setting up alerts

Your private settings live in a file named **`.env`** inside the Course Sniper folder. Open it with **TextEdit** (Mac) or **Notepad** (Windows). Each setting is a line like `NAME=value`. Put your value after the `=` with no spaces or quotes, then save.

After editing `.env`, **restart Course Sniper**: close its window and double-click the start file again. Then in the dashboard, switch the channel on, click **Save**, and click **Send test**.

**If you're not sure which to pick:** start with **Desktop** (it needs no setup) plus **Discord** or **Telegram**, which send instant, free phone notifications.

---

## 🖥️ Desktop pop-ups (no setup)
These are already on when you run Course Sniper on your own computer.
- **Mac:** the first time, macOS may ask whether *Terminal* or *Script Editor* can send notifications. Click **Allow**.
- **Windows:** make sure *Do Not Disturb / Focus* is off.

## 🌐 Browser pop-ups (no setup)
In the dashboard, click **Enable** next to *Browser alerts*, then click **Allow** when your browser asks. You'll get a pop-up and a beep whenever a dashboard tab is open.

## 💬 Discord (free)
You need a Discord account and a server you own. You can make a private one: click **+** in Discord → *Create My Own*.
1. Open your server → click its name → **Server Settings → Integrations → Webhooks → New Webhook**.
2. Click **Copy Webhook URL**.
3. In `.env`, paste it after `DISCORD_WEBHOOK_URL=`.

Install the Discord phone app to get alerts on your phone.

## ✈️ Telegram (free)
You need the Telegram app.
1. In Telegram, search for **@BotFather**, open it, and send `/newbot`. Choose any name, and a username ending in `bot`.
2. BotFather replies with a **token** that looks like `7012345678:AAH...`. Paste it after `TELEGRAM_BOT_TOKEN=`.
3. Open your new bot's chat and send it any message, for example *hi*.
4. In a web browser, go to `https://api.telegram.org/bot<YOUR TOKEN>/getUpdates`, replacing `<YOUR TOKEN>` with your token. Find `"chat":{"id":` and copy the number after it. Paste it after `TELEGRAM_CHAT_ID=`.

## 📧 Email (Gmail)
Gmail needs a special **App Password**; your normal password won't work.
1. Turn on **2-Step Verification**: myaccount.google.com → *Security*.
2. Go to myaccount.google.com/apppasswords, create one named *Course Sniper*, and copy the 16 letters.
3. In `.env`:
   ```
   SMTP_HOST=smtp.gmail.com
   SMTP_PORT=587
   SMTP_USERNAME=yourname@gmail.com
   SMTP_PASSWORD=abcdefghijklmnop
   SMTP_FROM=yourname@gmail.com
   EMAIL_TO=you@scarletmail.rutgers.edu
   ```
Email can arrive minutes late or land in spam, so use it together with a faster option.

## 📱 Text messages (Twilio, optional, costs money)
1. Sign up at twilio.com and buy a phone number.
   US numbers need Twilio's texting registration ("A2P 10DLC" or toll-free verification) before messages are delivered. Twilio's console walks you through it.
2. From the Twilio Console home page, copy the **Account SID** and **Auth Token**.
3. In `.env`:
   ```
   TWILIO_ACCOUNT_SID=AC...
   TWILIO_AUTH_TOKEN=...
   TWILIO_FROM_NUMBER=+12015550123
   SMS_TO=+19735551234
   ```
   Phone numbers start with `+1`, followed by the 10 digits with no dashes.

A free trial account can only text phone numbers you've verified in Twilio.
