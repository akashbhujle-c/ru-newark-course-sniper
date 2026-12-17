# macOS one-click scripts
- **Install Course Sniper.command**: expects `ru-newark-course-sniper.zip` (this repo, zipped) beside it. It installs to `~/ru-sniper`, runs the live Rutgers test, and registers a LaunchAgent so monitoring runs in the background and at login.
- **Stop Course Sniper.command**: removes the LaunchAgent.
- **Deploy to Cloud.command**: installs `flyctl`, deploys to Fly.io, copies local settings and watches through the API, sends a test email, and then disables the local copy.
