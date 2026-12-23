"""
Refuses the agent's commands that delete files for good or suspend, shut down or restart the computer. agy runs this file before each of its tools (a PreToolUse hook)
with the call as JSON on stdin, and obeys the decision printed. The `deny` setting alone compares only the first words
of a command, and so misses "find … -delete", "… | xargs rm" and "bash -c 'rm …'".
"""
import json
import re
import sys

DELETES = re.compile(r"""
    (?<![\w.-])(?<!\blife\ plan\ )rm(?![\w.-])       # also "/bin/rm" and "git rm", but not "docker run --rm" and
                                                    # "life plan rm", which takes an item off the plan for the day
    | \b(unlink|shred|rmtree|rmSync|unlinkSync)\b | \bos\.(remove|removedirs)\b
    | (?<!\w)--?delete\b                            # find, rsync
    | \bgit\s+clean\b | \bgio\s+remove\b | \bgio\s+trash\s+--empty\b | \btrash-empty\b
""", re.VERBOSE)
REASON = ("Deleting files for good is forbidden here, in any way. Do not try another one: "
          "if the user agreed to the deletion, use gio trash FILE, otherwise ask.")
DRIVE = re.compile(r"\b(delete-file|gdrive_delete_file)\b[^;&|\n]*(?<!no-)permanent")
DRIVE_REASON = "Deleting from Google Drive for good is forbidden here: without --permanent it goes to the trash of Drive."
POWER = re.compile(r"""
    \b(systemctl|loginctl|serpantinum)\s+(suspend|hibernate|hybrid-sleep|suspend-then-hibernate|poweroff|reboot|halt|kexec)\b
    | (^|[;&|`(]|\bsudo|\bexec)\s*(/\S*/)?(shutdown|poweroff|reboot|halt)(?![\w.-])   # as a command, not a word searched for
    | \brtcwake\b | /sys/power/state
""", re.VERBOSE | re.MULTILINE)
POWER_REASON = ("Suspending, shutting down or restarting the computer is not for you to do. Do not try another way: "
                "tell the user to say it themselves, for example «усыпи компьютер», «выключи компьютер» or "
                "«перезагрузи компьютер», and Stewart will ask them to confirm.")


def decide(call: str) -> dict:
    if DELETES.search(call):
        return {"decision": "deny", "reason": REASON}
    if DRIVE.search(call):
        return {"decision": "deny", "reason": DRIVE_REASON}
    if POWER.search(call):
        return {"decision": "deny", "reason": POWER_REASON}
    return {"decision": "allow"}


def _texts(value) -> list:
    """All the strings in a tool's arguments."""
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        return [text for item in value for text in _texts(item)]
    return [value] if isinstance(value, str) else []


if __name__ == "__main__":
    print(json.dumps(decide("\n".join(_texts(json.load(sys.stdin).get("toolCall"))))))
