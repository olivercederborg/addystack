#!/usr/bin/env python3
"""Does nothing. push-gate went in December 2026, and approval-reminder.py took its place.
Settings an earlier install wrote still run this path before every Bash call, and Claude
Code's row has `onFailure: "block"`, so with the file gone each call would be denied until
`addystack install` drops the row. Delete it, and its place in hookset's STUBS, once a
release has shipped without the row."""
