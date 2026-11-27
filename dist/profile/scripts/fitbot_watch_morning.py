#!/usr/bin/env python3
"""Cron monitor: morning facts from fitbot's core (root-owned), for the morning check-in."""
import os
os.execv("/opt/fitbot/bin/fitbot-watch", ["fitbot-watch", "morning"])
