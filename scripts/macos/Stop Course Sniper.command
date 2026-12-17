#!/bin/bash
# Stops the background Course Sniper and turns off start-at-login. Run "Install Course Sniper" again to restart.
launchctl bootout gui/$(id -u) "$HOME/Library/LaunchAgents/edu.newark.coursesniper.plist" 2>/dev/null
rm -f "$HOME/Library/LaunchAgents/edu.newark.coursesniper.plist"
echo "Course Sniper stopped. You can close this window."
