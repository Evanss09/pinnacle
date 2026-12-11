#!/bin/zsh
# Hourly nudge for The Channel. GitHub drops most scheduled runs, so this Mac
# asks for one (launchd: com.brad.pinnacle-refresh). No AI, no cost. At most one dispatch per call.
export PATH=/opt/homebrew/bin:/usr/bin:/bin GH_PROMPT_DISABLED=1
R=Evanss09/pinnacle
LOG=~/Library/Logs/pinnacle-refresh.log
say() { print -r -- "$(date '+%F %T') $*" >> $LOG }
[[ -f $LOG ]] && { t=$(tail -n 300 $LOG); print -r -- "$t" > $LOG }

# after a wake the network can take a minute
for i in {1..6}; do
  age=$(gh run list -R $R -w reel.yml -L 1 --json createdAt -q '.[0].createdAt | (now - fromdateiso8601) / 60 | floor' 2>/dev/null) && [[ -n $age ]] && break
  age=""; (( i < 6 )) && sleep 15
done
[[ -z $age ]] && { say "FAILED: could not reach GitHub"; exit 1 }
(( age < 40 )) && { say "skip: last refresh ${age}m ago"; exit 0 }
if out=$(gh workflow run reel.yml -R $R --ref main 2>&1); then say "refresh requested (last was ${age}m ago)"
else say "FAILED: $out"; exit 1; fi
