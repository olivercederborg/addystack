# Copy of skills/primitive/addystack/hooks/project_md.py, written by scripts/sync-copies.py: edit the source, then run the script.
"""Reads what a coordinator's project.md (coordinator/references/project.md) names: its
thread links, its PR references, and its Workers table. coordinator/scripts/project.py,
which writes the file, and card-check.py, which reads it at Stop, share this module;
scripts/copies.txt copies it into coordinator/scripts."""
import os, pathlib, re

CELL = re.compile(r"(?<!\\)\|")  # a cell ends at a | that isn't escaped
LINK = re.compile(r"t3-thread://v2/([^/>\s)]+)/([^>\s)]+)")  # bare, in <…>, or a Markdown link's (…)
# A PR as its URL, owner/repo#N, repo#N (the checkout's owner), or #N (the checkout's repo).
PR_REF = re.compile(r"github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)|(?<![\w/.-])([\w.-]+(?:/[\w.-]+)?)#(\d+)\b"
                    r"|(?<![\w/#])#(\d+)\b")
THREAD_ROW = re.compile(r"(running|overdue|unknown)\b")  # a row whose thread should be running


def coordinated(thread, root=None):
    """(path, environment id, lines) of each project.md in root, else the orchestrate folder
    (ADDYSTACK_ORCHESTRATE, else ~/.local/state/orchestrate), whose `Coordinator:` line
    links to thread: the projects that thread coordinates. One it can't read or decode is skipped."""
    root = pathlib.Path(root or os.environ.get("ADDYSTACK_ORCHESTRATE", "~/.local/state/orchestrate")).expanduser()
    for path in sorted(root.glob("*/project.md")):
        try:
            lines = path.read_text().splitlines()
        except (OSError, UnicodeError):
            continue
        head = next((LINK.search(line) for line in lines if line.startswith("Coordinator:")), None)
        if head and head.group(2) == thread:
            yield path, head.group(1), lines


def queue_size(lines):
    """How many items the Queue section of project.md's lines holds, as project_queue reads
    its table: the rows under its header and separator, or None with no Queue heading."""
    if "## Queue" not in lines:
        return None
    start = lines.index("## Queue")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return max(sum(1 for line in lines[start + 1:end] if line.startswith("|")) - 2, 0)


def cells(row):
    return [cell.strip() for cell in CELL.split(row.strip())[1:-1]]


def ranges(text, bound=20):
    """text with each range `#20–#22`, up to bound apart, written out as `#20 #21 #22`."""
    return re.sub(r"(?<![\w/#])#(\d+)\s*[–-]\s*#?(\d+)\b", lambda m: " ".join(
        f"#{n}" for n in range(int(m[1]), int(m[2]) + 1)) if 0 < int(m[2]) - int(m[1]) <= bound else m[0], text)


def workers(lines, start, end):
    """The Workers table in lines[start:end] as rows of {column: cell}, and the rows whose
    cells don't match the header."""
    table = [i for i in range(start + 1, end) if lines[i].startswith("|")]
    if len(table) < 2:
        return [], []
    header, rows, odd = cells(lines[table[0]]), [], []
    for i in table[2:]:
        found = cells(lines[i])
        if len(found) == len(header):
            rows.append(dict(zip(header, found)))
        else:
            odd.append(lines[i])
    return rows, odd
