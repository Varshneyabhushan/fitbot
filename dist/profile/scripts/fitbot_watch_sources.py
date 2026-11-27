#!/usr/bin/env python3
"""Cron monitor: sources whose sync failed or went quiet, from fitbot's core.

The number is how many hours without a good sync count as stale. This file is
replaced on upgrade: to use another number, make your own monitor and job.
"""
import os
os.execv("/opt/fitbot/bin/fitbot-watch", ["fitbot-watch", "sources", "6"])
