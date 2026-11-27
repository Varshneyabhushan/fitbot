#!/usr/bin/env python3
"""Cron monitor: nap facts from fitbot's core (root-owned), for the nap check-in."""
import os
os.execv("/opt/fitbot/bin/fitbot-watch", ["fitbot-watch", "nap"])
