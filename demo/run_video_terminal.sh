#!/bin/zsh
printf '\033]0;NewsAlpha demo\007'
clear
printf "\n\n"
export PYTHONWARNINGS=ignore
export PYTHONUNBUFFERED=1
cd /Users/lichuanhua/Documents/hackathons/NewsAlpha
echo "$ cd ~/Documents/hackathons/NewsAlpha"
echo "$ python -m demo.video_demo"
while [ ! -f demo/video_start ]; do sleep 0.2; done
.venv/bin/python -m demo.video_demo
touch demo/video_done
