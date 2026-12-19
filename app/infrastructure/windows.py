"""Opt-in Task Scheduler integration under the Windows user who owns the credentials."""

from pathlib import Path
import sys

import win32api
from win32com.client import Dispatch

from app.config import ROOT


def startup(enabled):
    service = Dispatch("Schedule.Service")
    service.Connect()
    folder = service.GetFolder("\\")
    name = "Eezee attendance - " + win32api.GetUserName()
    if not enabled:
        folder.DeleteTask(name, 0)
        return
    job = service.NewTask(0)
    job.RegistrationInfo.Description = "Start the local Eezee attendance monitor at sign-in"
    user = win32api.GetUserNameEx(2)
    job.Principal.UserId = user
    job.Principal.LogonType = 3
    job.Settings.MultipleInstances = 2
    job.Settings.DisallowStartIfOnBatteries = False
    job.Settings.StopIfGoingOnBatteries = False
    job.Settings.StartWhenAvailable = True
    job.Settings.ExecutionTimeLimit = "PT0S"
    job.Settings.RestartInterval = "PT1M"
    job.Settings.RestartCount = 10
    job.Triggers.Create(9).UserId = user
    action = job.Actions.Create(0)
    action.Path = str(Path(sys.executable).with_name("pythonw.exe"))
    action.WorkingDirectory = str(ROOT)
    action.Arguments = '-B "' + str(ROOT / "run.py") + '"'
    folder.RegisterTaskDefinition(name, job, 6, user, "", 3)
