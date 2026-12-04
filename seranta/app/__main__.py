# -*- coding: utf-8 -*-
# Seranta - standalone application entry point: python -m seranta.app [--install] [--no-update-check]
# Copyright (C) 2026 Joseph Edward Timothy Siahaan. GPL-3.0-or-later (see LICENSE).
import sys

from seranta.app.main import run

sys.exit(run(sys.argv))
