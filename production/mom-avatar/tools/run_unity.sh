#!/bin/bash
# usage: run_unity.sh Method logname
W=C:/bestiary-work/mom-avatar
"C:/Users/ianmy/Unity/Hub/Editor/6000.6.8f1/Editor/Unity.exe" -batchmode -quit -projectPath "$W/UnityProject" -executeMethod "$1" -logFile "$W/production/mom-avatar/logs/$2.log"
echo exit=$?
