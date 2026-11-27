#!/usr/bin/env python3
"""Cron monitor: workout facts from fitbot's core (root-owned), for the workout check-in."""
import os
os.execv("/opt/fitbot/bin/fitbot-watch", ["fitbot-watch", "workout"])
