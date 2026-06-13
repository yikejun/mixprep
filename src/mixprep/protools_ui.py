"""Parse Pro Tools UI text captures into MixPrep UI observations."""

from __future__ import annotations

import re
import subprocess
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence


TRACK_RE = re.compile(
    r"(?:\d+\s+)?(?:container|group|row|button)\s+(?P<name>.+?)\s+-\s+"
    r"(?P<kind>Audio|Aux|Routing Folder|Basic Folder|Master)\s+Track",
    re.IGNORECASE,
)
AX_TRACK_NAME_RE = re.compile(
    r"\b(?:name|value|title)=(?P<quote>[\"'])?(?P<name>.+?)\s+-\s+"
    r"(?P<kind>Audio|Aux|Routing Folder|Basic Folder|Master)\s+Track(?P=quote)?(?:\s|$)",
    re.IGNORECASE,
)
ID_RE = re.compile(
    r"\b(?:ID:|id=|identifier=|AXIdentifier=)\s*(?P<quote>[\"'])?(?P<id>inpt|opna|opnu|obna)(?P=quote)?\b",
    re.IGNORECASE,
)
FOLDER_STATE_RE = re.compile(r"^(?P<state>Open|Closed|Selected)\.\s+(?P<name>.+)$", re.IGNORECASE)
NO_INPUT_RE = re.compile(r"\bno input\b", re.IGNORECASE)
NO_OBJECT_RE = re.compile(r"\bno object\b", re.IGNORECASE)
OBJECT_VALUE_RE = re.compile(r"\bObject\s+\d+\b", re.IGNORECASE)
OBJECT_HEADER_RE = re.compile(r"\bOBJECT\b", re.IGNORECASE)
BED_RE = re.compile(r"\bBed\s+\d+(?:[-/]\d+)?\b", re.IGNORECASE)
OUTPUT_RE = re.compile(r"\b(?:Output\s+[A-Za-z/]+|Bed\s+\d+(?:[-/]\d+)?)\b", re.IGNORECASE)
APPLESCRIPT_STRING_RE = re.compile(r'"([^"]*)"')


class ProToolsUICaptureError(RuntimeError):
    """Raised when Pro Tools UI capture fails before producing a dump."""


IMPORT_SESSION_DATA_APPLESCRIPT = r'''
global logLines

on appendLog(messageText)
    global logLines
    set end of logLines to messageText
end appendLog

on findElementById(parentElement, requestedId)
    tell application "System Events"
        try
            if (value of attribute "AXIdentifier" of parentElement as text) is requestedId then return parentElement
        end try
        try
            repeat with childElement in UI elements of parentElement
                set foundElement to my findElementById(childElement, requestedId)
                if foundElement is not missing value then return foundElement
            end repeat
        end try
    end tell
    return missing value
end findElementById

on findElementByValue(parentElement, requestedValue)
    tell application "System Events"
        try
            if (value of parentElement as text) is requestedValue then return parentElement
        end try
        try
            repeat with childElement in UI elements of parentElement
                set foundElement to my findElementByValue(childElement, requestedValue)
                if foundElement is not missing value then return foundElement
            end repeat
        end try
    end tell
    return missing value
end findElementByValue

on findWindowContaining(processName, requestedName, timeoutSeconds)
    set startedAt to current date
    repeat
        tell application "System Events"
            if exists process processName then
                tell process processName
                    repeat with candidateWindow in windows
                        try
                            if (name of candidateWindow as text) contains requestedName then return candidateWindow
                        end try
                    end repeat
                end tell
            end if
        end tell
        if ((current date) - startedAt) > timeoutSeconds then error "Timed out waiting for window: " & requestedName number 2001
        delay 0.25
    end repeat
end findWindowContaining

on clickElementId(parentElement, requestedId, timeoutSeconds)
    set startedAt to current date
    repeat
        set targetElement to my findElementById(parentElement, requestedId)
        if targetElement is not missing value then
            tell application "System Events" to click targetElement
            return true
        end if
        if ((current date) - startedAt) > timeoutSeconds then error "Timed out waiting for AXIdentifier: " & requestedId number 2002
        delay 0.2
    end repeat
end clickElementId

on clickElementValue(parentElement, requestedValue, timeoutSeconds)
    set startedAt to current date
    repeat
        set targetElement to my findElementByValue(parentElement, requestedValue)
        if targetElement is not missing value then
            tell application "System Events" to click targetElement
            return true
        end if
        if ((current date) - startedAt) > timeoutSeconds then error "Timed out waiting for value: " & requestedValue number 2005
        delay 0.2
    end repeat
end clickElementValue

on waitElementValue(parentElement, requestedValue, timeoutSeconds)
    set startedAt to current date
    repeat
        set targetElement to my findElementByValue(parentElement, requestedValue)
        if targetElement is not missing value then return true
        if ((current date) - startedAt) > timeoutSeconds then error "Timed out waiting for value: " & requestedValue number 2006
        delay 0.2
    end repeat
end waitElementValue

on clickButtonNamed(parentElement, requestedName, timeoutSeconds)
    set startedAt to current date
    repeat
        tell application "System Events"
            try
                click button requestedName of parentElement
                return true
            end try
        end tell
        if ((current date) - startedAt) > timeoutSeconds then error "Timed out waiting for button: " & requestedName number 2003
        delay 0.2
    end repeat
end clickButtonNamed

on clickButtonNamedInWindow(processName, requestedWindowName, requestedButtonName, timeoutSeconds)
    set startedAt to current date
    repeat
        tell application "System Events"
            try
                tell process processName
                    tell window requestedWindowName
                        perform action "AXPress" of button requestedButtonName
                    end tell
                end tell
                return true
            end try
        end tell
        if ((current date) - startedAt) > timeoutSeconds then error "Timed out waiting for button: " & requestedButtonName & " in window: " & requestedWindowName number 2007
        delay 0.2
    end repeat
end clickButtonNamedInWindow

on pressButtonUntilWindowGone(processName, requestedWindowName, requestedButtonName, timeoutSeconds)
    set startedAt to current date
    repeat
        tell application "System Events"
            try
                tell process processName
                    tell window requestedWindowName
                        perform action "AXPress" of button requestedButtonName
                    end tell
                end tell
            end try
        end tell
        delay 0.6
        if not (my windowNamedExists(processName, requestedWindowName)) then return true
        if ((current date) - startedAt) > timeoutSeconds then error "Timed out pressing button: " & requestedButtonName & " in window: " & requestedWindowName number 2008
    end repeat
end pressButtonUntilWindowGone

on windowNamedExists(processName, requestedName)
    tell application "System Events"
        if not (exists process processName) then return false
        tell process processName
            repeat with candidateWindow in windows
                try
                    if (name of candidateWindow as text) contains requestedName then return true
                end try
            end repeat
        end tell
    end tell
    return false
end windowNamedExists

on elementIdExistsInProcess(processName, requestedId)
    tell application "System Events"
        if not (exists process processName) then return false
        tell process processName
            set targetElement to my findElementById(it, requestedId)
            if targetElement is not missing value then return true
        end tell
    end tell
    return false
end elementIdExistsInProcess

on confirmGoToFolderPath(processName, timeoutSeconds)
    set startedAt to current date
    repeat
        tell application "System Events"
            tell process processName
                key code 125
                delay 0.1
                key code 36
            end tell
        end tell
        delay 0.6
        if not (my elementIdExistsInProcess(processName, "GoToWindow")) then return true
        if ((current date) - startedAt) > timeoutSeconds then error "Timed out confirming template path" number 2004
    end repeat
end confirmGoToFolderPath

on openImportSessionDataMenu(processName)
    tell application "__PRO_TOOLS_APP__" to activate
    delay 0.5
    tell application "System Events"
        tell process processName
            set frontmost to true
            click menu item "Session Data..." of menu 1 of menu item "Import" of menu 1 of menu bar item "File" of menu bar 1
        end tell
    end tell
end openImportSessionDataMenu

set logLines to {}
set processName to "__PROCESS_NAME__"
set templatePath to "__TEMPLATE_PATH__"
set timeoutSeconds to __TIMEOUT_SECONDS__

my appendLog("opening_import_session_data_menu")
my openImportSessionDataMenu(processName)

my appendLog("waiting_for_open_panel")
set openPanel to my findWindowContaining(processName, "Open", timeoutSeconds)

tell application "System Events"
    keystroke "g" using {command down, shift down}
end tell
delay 0.6

my appendLog("setting_template_path")
tell application "System Events"
    tell process processName
        keystroke "a" using {command down}
        delay 0.1
        keystroke templatePath
    end tell
end tell
delay 0.3
my confirmGoToFolderPath(processName, timeoutSeconds)

delay 0.8
set openPanel to my findWindowContaining(processName, "Open", timeoutSeconds)
my appendLog("opening_template_file")
my pressButtonUntilWindowGone(processName, "Open", "Open", timeoutSeconds)

my appendLog("waiting_for_import_dialog")
set importDialog to my findWindowContaining(processName, "Import Session Data", timeoutSeconds)

my appendLog("adding_all_template_tracks")
my clickButtonNamedInWindow(processName, "Import Session Data", "Add All", timeoutSeconds)
delay 0.5

my appendLog("confirming_import_dialog")
my clickButtonNamedInWindow(processName, "Import Session Data", "OK", timeoutSeconds)

my appendLog("handling_session_notes_if_present")
set notesStartedAt to current date
set quietStartedAt to current date
repeat
    set handledNotes to false
    tell application "System Events"
        tell process processName
            repeat with candidateWindow in windows
                try
                    if (name of candidateWindow as text) contains "Session Notes" then
                        set noteDialog to candidateWindow
                        try
                            perform action "AXPress" of button "No" of noteDialog
                            set handledNotes to true
                            my appendLog("session_notes_no_report")
                            set quietStartedAt to current date
                            exit repeat
                        end try
                    end if
                    try
                        if (description of candidateWindow as text) contains "alert" then
                            perform action "AXPress" of button "No" of candidateWindow
                            set handledNotes to true
                            my appendLog("dismissed_no_alert")
                            set quietStartedAt to current date
                            exit repeat
                        end if
                    end try
                end try
            end repeat
        end tell
    end tell
    if handledNotes then
        delay 0.5
    else if ((current date) - quietStartedAt) > 3 then
        exit repeat
    end if
    if ((current date) - notesStartedAt) > 30 then exit repeat
    delay 0.25
end repeat

my appendLog("template_import_finished")
set AppleScript's text item delimiters to linefeed
return logLines as text
'''


ACCESSIBILITY_DUMP_APPLESCRIPT = r'''
on cleanText(rawValue)
    set textValue to rawValue as text
    set AppleScript's text item delimiters to linefeed
    set textValue to text items of textValue
    set AppleScript's text item delimiters to " "
    set textValue to textValue as text
    set AppleScript's text item delimiters to return
    set textValue to text items of textValue
    set AppleScript's text item delimiters to " "
    return textValue as text
end cleanText

on quoteField(labelText, rawValue)
    set textValue to my cleanText(rawValue)
    return " " & labelText & "=" & quote & textValue & quote
end quoteField

on indent(depth)
    set textValue to ""
    repeat depth times
        set textValue to textValue & "  "
    end repeat
    return textValue
end indent

on dumpElement(uiElement, depth, maxDepth)
    tell application "System Events"
        set lineText to my indent(depth)
        try
            set lineText to lineText & "role=" & quote & (role of uiElement as text) & quote
        on error
            set lineText to lineText & "role=" & quote & (class of uiElement as text) & quote
        end try
        try
            set lineText to lineText & my quoteField("name", name of uiElement)
        end try
        try
            set lineText to lineText & my quoteField("value", value of uiElement)
        end try
        try
            set lineText to lineText & my quoteField("description", description of uiElement)
        end try
        try
            set lineText to lineText & my quoteField("id", value of attribute "AXIdentifier" of uiElement)
        end try
        set outputText to lineText & linefeed
        if depth < maxDepth then
            try
                repeat with childElement in UI elements of uiElement
                    set outputText to outputText & my dumpElement(childElement, depth + 1, maxDepth)
                end repeat
            end try
        end if
        return outputText
    end tell
end dumpElement

on findWindow(processName, requestedWindowName)
    tell application "System Events"
        if not (exists process processName) then error "Process not found: " & processName number 1001
        tell process processName
            if requestedWindowName is "" then return window 1
            repeat with candidateWindow in windows
                try
                    if (name of candidateWindow as text) contains requestedWindowName then return candidateWindow
                end try
            end repeat
            error "Window not found: " & requestedWindowName number 1002
        end tell
    end tell
end findWindow

set targetWindow to my findWindow("__PROCESS_NAME__", "__WINDOW_NAME__")
return my dumpElement(targetWindow, 0, __MAX_DEPTH__)
'''

TRACK_HEADERS_DUMP_APPLESCRIPT = r'''
on cleanText(rawValue)
    set textValue to rawValue as text
    set AppleScript's text item delimiters to linefeed
    set textValue to text items of textValue
    set AppleScript's text item delimiters to " "
    set textValue to textValue as text
    set AppleScript's text item delimiters to return
    set textValue to text items of textValue
    set AppleScript's text item delimiters to " "
    return textValue as text
end cleanText

on valueForElement(uiElement)
    tell application "System Events"
        try
            return my cleanText(value of uiElement)
        end try
        try
            return my cleanText(name of uiElement)
        end try
    end tell
    return ""
end valueForElement

on axid(uiElement)
    tell application "System Events"
        try
            return value of attribute "AXIdentifier" of uiElement as text
        end try
    end tell
    return ""
end axid

on firstChildValueWithId(parentElement, requestedId)
    tell application "System Events"
        repeat with childElement in UI elements of parentElement
            if my axid(childElement) is requestedId then return my valueForElement(childElement)
        end repeat
    end tell
    return ""
end firstChildValueWithId

on trackFields(trackElement)
    tell application "System Events"
        set trackName to my cleanText(name of trackElement)
        set inputValue to ""
        set outputValue to ""
        set objectValue to ""
        repeat with childElement in UI elements of trackElement
            set childId to my axid(childElement)
            if childId is "ETIO" then
                set inputValue to my firstChildValueWithId(childElement, "inpt")
                set outputValue to my firstChildValueWithId(childElement, "opna")
            else if childId is "ETOB" then
                set objectValue to my firstChildValueWithId(childElement, "obna")
            end if
        end repeat
        set lineText to "container " & trackName
        if inputValue is not "" then set lineText to lineText & linefeed & inputValue & " ID: inpt"
        if outputValue is not "" then set lineText to lineText & linefeed & outputValue & " ID: opna"
        if objectValue is not "" then set lineText to lineText & linefeed & objectValue & " ID: obna"
        return lineText
    end tell
end trackFields

on findWindow(processName, requestedWindowName)
    tell application "System Events"
        if not (exists process processName) then error "Process not found: " & processName number 1001
        tell process processName
            if requestedWindowName is "" then return window 1
            repeat with candidateWindow in windows
                try
                    if (name of candidateWindow as text) contains requestedWindowName then return candidateWindow
                end try
            end repeat
            error "Window not found: " & requestedWindowName number 1002
        end tell
    end tell
end findWindow

set targetWindow to my findWindow("__PROCESS_NAME__", "__WINDOW_NAME__")
set outputText to "OBJECT" & linefeed
tell application "System Events"
    repeat with trackElement in UI elements of targetWindow
        if my axid(trackElement) is "LHdr" then
            set outputText to outputText & my trackFields(trackElement) & linefeed
        end if
    end repeat
end tell
return outputText
'''


def parse_ui_dump(text: str, *, label: str = "unknown", source: str | None = None) -> dict[str, Any]:
    """Parse one saved accessibility tree or OCR text dump."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    observations: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    object_column_seen = False

    for line in lines:
        if OBJECT_HEADER_RE.search(line):
            object_column_seen = True
        track_match = TRACK_RE.search(line) or AX_TRACK_NAME_RE.search(line)
        if track_match:
            if current:
                observations.append(finalize_observation(current, object_column_seen=object_column_seen))
            track_name, folder_state = normalize_ui_track_name(track_match.group("name"))
            current = {
                "track": track_name,
                "ui_track_type": normalize_track_type(track_match.group("kind")),
                "ui_folder_state": folder_state,
                "ui_main_input": None,
                "ui_main_output_raw": None,
                "ui_object_assignment_raw": None,
                "raw_lines": [line],
            }
            continue
        if not current:
            continue
        current["raw_lines"].append(line)
        update_route_fields(current, line)

    if current:
        observations.append(finalize_observation(current, object_column_seen=object_column_seen))

    return {
        "label": label,
        "capture_type": "parsed_ui_text_dump",
        "parsed_at": datetime.now(timezone.utc).isoformat(),
        "source": source or "mixprep.protools_ui.parse_ui_dump",
        "scope": {
            "coverage": "saved_dump_only",
            "complete_template_crawl": False,
            "object_column_seen": object_column_seen,
            "page_count": 1,
        },
        "observations": observations,
    }


def parse_ui_dump_file(path: str | Path, *, label: str = "unknown") -> dict[str, Any]:
    """Parse a saved UI dump file."""
    source = Path(path)
    return parse_ui_dump(source.read_text(encoding="utf-8"), label=label, source=str(source))


def capture_accessibility_dump(
    *,
    process_name: str = "Pro Tools",
    window_name: str | None = None,
    max_depth: int = 7,
    timeout_seconds: float = 30.0,
    osascript_path: str = "osascript",
    scope: str = "full-window",
) -> str:
    """Read a Pro Tools window accessibility tree with macOS Accessibility.

    The capture is read-only: it does not click, type, scroll, save, or issue
    any Pro Tools commands. macOS still requires Accessibility permission for
    the calling terminal/app.
    """
    if max_depth < 0:
        raise ProToolsUICaptureError("max_depth must be non-negative")
    if scope == "full-window":
        script = build_accessibility_dump_applescript(
            process_name=process_name,
            window_name=window_name or "",
            max_depth=max_depth,
        )
    elif scope == "track-headers":
        script = build_track_headers_dump_applescript(
            process_name=process_name,
            window_name=window_name or "",
        )
    else:
        raise ProToolsUICaptureError(f"Unsupported UI dump scope: {scope}")
    try:
        result = subprocess.run(
            [osascript_path],
            input=script,
            text=True,
            capture_output=True,
            check=False,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        raise ProToolsUICaptureError(
            f"Timed out after {timeout_seconds:g}s while reading Pro Tools UI."
        ) from exc
    except OSError as exc:
        raise ProToolsUICaptureError(f"Unable to run {osascript_path}: {exc}") from exc

    if result.returncode != 0:
        stderr = (result.stderr or "").strip()
        if "not allowed assistive access" in stderr:
            raise ProToolsUICaptureError(
                "macOS Accessibility denied osascript access. Enable Accessibility for the "
                "terminal/Codex app running MixPrep, then retry."
            )
        raise ProToolsUICaptureError(stderr or f"{osascript_path} exited with {result.returncode}")
    return result.stdout


def capture_swift_ax_dump(
    *,
    label: str = "current",
    process_name: str = "Pro Tools",
    window_name: str = "Edit",
    max_headers: int = 256,
    expand_closed_folders: bool = False,
    helper_path: str | Path = "scripts/protools_ax_dump.swift",
    timeout_seconds: float = 30.0,
    swift_path: str = "swift",
    module_cache_path: str = "/private/tmp/mixprep-swift-module-cache",
) -> dict[str, Any]:
    """Run the local Swift Accessibility helper and return its JSON output."""
    helper = Path(helper_path)
    command = [
        swift_path,
        "-module-cache-path",
        module_cache_path,
        str(helper),
        "--process-name",
        process_name,
        "--window-name",
        window_name,
        "--label",
        label,
        "--max-headers",
        str(max_headers),
    ]
    if expand_closed_folders:
        command.append("--expand-closed-folders")
    try:
        result = subprocess.run(
            command,
            text=True,
            capture_output=True,
            check=False,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        raise ProToolsUICaptureError(f"Timed out after {timeout_seconds:g}s while running Swift AX helper.") from exc
    except OSError as exc:
        raise ProToolsUICaptureError(f"Unable to run Swift AX helper: {exc}") from exc
    if result.returncode not in {0, 2}:
        raise ProToolsUICaptureError((result.stderr or "").strip() or f"Swift AX helper exited with {result.returncode}")
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise ProToolsUICaptureError(f"Swift AX helper returned invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ProToolsUICaptureError("Swift AX helper returned a non-object JSON value.")
    if result.returncode == 2:
        raise ProToolsUICaptureError("macOS Accessibility denied Swift AX helper access.")
    return data


def import_session_data_via_accessibility(
    template_path: str | Path,
    *,
    process_name: str = "Pro Tools",
    pro_tools_app_name: str = "Pro Tools",
    timeout_seconds: float = 60.0,
    osascript_path: str = "osascript",
) -> dict[str, Any]:
    """Import all tracks from a Pro Tools session through the native UI.

    This uses macOS Accessibility, which can be granted to the packaged MixPrep
    app by the user. It mirrors File > Import > Session Data..., chooses the
    supplied template, clicks Add All, confirms, and dismisses Session Notes.
    """
    template = Path(template_path).expanduser().resolve()
    if not template.is_file():
        raise ProToolsUICaptureError(f"Template file not found: {template}")
    if timeout_seconds <= 0:
        raise ProToolsUICaptureError("timeout_seconds must be positive")

    timeout_int = max(1, int(timeout_seconds))
    poll_count = max(5, int(timeout_seconds * 5))
    quoted_process = escape_applescript_string(process_name)
    quoted_app = escape_applescript_string(pro_tools_app_name)
    quoted_template = escape_applescript_string(str(template))
    quoted_template_dir = escape_applescript_string(str(template.parent))
    quoted_template_name = escape_applescript_string(template.name)
    steps: list[str] = []

    def run_step(name: str, script: str, *, step_timeout: float | None = None) -> None:
        command = [osascript_path]
        for line in script.splitlines():
            if line.strip():
                command.extend(["-e", line])
        try:
            result = subprocess.run(
                command,
                text=True,
                capture_output=True,
                check=False,
                timeout=step_timeout or timeout_seconds,
            )
        except subprocess.TimeoutExpired as exc:
            raise ProToolsUICaptureError(
                f"Timed out during template import step '{name}' after {step_timeout or timeout_seconds:g}s."
            ) from exc
        except OSError as exc:
            raise ProToolsUICaptureError(f"Unable to run {osascript_path}: {exc}") from exc
        if result.returncode != 0:
            stderr = (result.stderr or "").strip()
            if "not allowed assistive access" in stderr:
                raise ProToolsUICaptureError(
                    "macOS Accessibility denied automation access. Enable Accessibility for MixPrep, "
                    "Terminal, or the app running this command, then retry."
                )
            raise ProToolsUICaptureError(stderr or f"{osascript_path} exited with {result.returncode} in step {name}")
        steps.extend(line.strip() for line in (result.stdout or "").splitlines() if line.strip())

    wait_window = f'''
on mpExists(pName, wName)
    tell application "System Events"
        if not (exists process pName) then return false
        tell process pName
            repeat with w in windows
                try
                    if (name of w as text) contains wName then return true
                end try
                try
                    if (value of attribute "AXIdentifier" of w as text) contains wName then return true
                end try
                try
                    repeat with s in sheets of w
                        try
                            if (name of s as text) contains wName then return true
                        end try
                        try
                            if (value of attribute "AXIdentifier" of s as text) contains wName then return true
                        end try
                    end repeat
                end try
            end repeat
        end tell
    end tell
    return false
end mpExists

on mpWait(pName, wName)
    repeat {poll_count} times
        if my mpExists(pName, wName) then return true
        delay 0.2
    end repeat
    error "Timed out waiting for: " & wName number 2001
end mpWait

on mpWaitOpen(pName)
    repeat {poll_count} times
        tell application "System Events"
            try
                tell process pName
                    tell window "Open"
                        if enabled of button "Open" then return true
                    end tell
                end tell
            end try
        end tell
        delay 0.2
    end repeat
    error "Timed out waiting for Open button" number 2009
end mpWaitOpen

on mpOpenVal(e, wantedText)
    tell application "System Events"
        try
            if (value of e as text) is wantedText then
                perform action "AXOpen" of e
                return true
            end if
        end try
        try
            repeat with childElement in UI elements of e
                if my mpOpenVal(childElement, wantedText) then return true
            end repeat
        end try
    end tell
    return false
end mpOpenVal

on mpOpenFileNamed(pName, wantedText)
    repeat {poll_count} times
        tell application "System Events"
            try
                tell process pName
                    if not (my mpExists(pName, "GoToWindow")) then
                        if my mpOpenVal(window "Open", wantedText) then return true
                    end if
                end tell
            end try
        end tell
        delay 0.2
    end repeat
    error "Timed out opening file: " & wantedText number 2012
end mpOpenFileNamed

on mpWaitGone(pName, wName)
    repeat {poll_count} times
        if not (my mpExists(pName, wName)) then return true
        delay 0.2
    end repeat
    error "Timed out waiting for close: " & wName number 2010
end mpWaitGone

set pName to "{quoted_process}"
'''

    run_step(
        "open_import_session_data_menu",
        wait_window
        + f'''
tell application "{quoted_app}" to activate
delay 0.4
tell application "System Events"
    tell process pName
        set frontmost to true
        click menu item "Session Data..." of menu 1 of menu item "Import" of menu 1 of menu bar item "File" of menu bar 1
    end tell
end tell
my mpWait(pName, "Open")
return "opening_import_session_data_menu" & linefeed & "waiting_for_open_panel"
''',
    )

    run_step(
        "enter_template_path",
        wait_window
        + f'''
my mpWait(pName, "Open")
tell application "System Events"
    tell process pName
        keystroke "g" using {{command down, shift down}}
        delay 0.4
        keystroke "a" using {{command down}}
        delay 0.1
        keystroke "{quoted_template_dir}"
    end tell
end tell
delay 0.5
return "setting_template_path"
''',
    )

    run_step(
        "confirm_template_path",
        wait_window
        + '''
tell application "System Events"
    try
        tell process pName
            tell sheet 1 of window 1
                perform action "AXPress" of button 1
            end tell
        end tell
    end try
    key code 53
end tell
delay 0.5
my mpWait(pName, "Open")
my mpWaitGone(pName, "GoToWindow")
return "selected_template_directory"
''',
    )

    run_step(
        "open_template_file",
        wait_window
        + f'''
my mpWait(pName, "Open")
my mpOpenFileNamed(pName, "{quoted_template_name}")
return "opening_template_file"
''',
        step_timeout=timeout_seconds + 5.0,
    )

    run_step(
        "confirm_import_session_data",
        wait_window
        + '''
my mpWait(pName, "Import Session Data")
tell application "System Events"
    tell process pName
        tell window "Import Session Data"
            perform action "AXPress" of button "Add All"
            delay 0.5
            perform action "AXPress" of button "OK"
        end tell
    end tell
end tell
return "waiting_for_import_dialog" & linefeed & "adding_all_template_tracks" & linefeed & "confirming_import_dialog"
''',
        step_timeout=timeout_seconds + 5.0,
    )

    run_step(
        "dismiss_import_alerts",
        wait_window
        + '''
set quietCount to 0
repeat 120 times
    set handledDialog to false
    tell application "System Events"
        tell process pName
            repeat with w in windows
                try
                    if (name of w as text) contains "Session Notes" then
                        perform action "AXPress" of button "No" of w
                        set handledDialog to true
                        exit repeat
                    end if
                end try
                try
                    if (description of w as text) contains "alert" then
                        perform action "AXPress" of button "No" of w
                        set handledDialog to true
                        exit repeat
                    end if
                end try
            end repeat
        end tell
    end tell
    if handledDialog then
        set quietCount to 0
        delay 0.5
    else
        set quietCount to quietCount + 1
    end if
    if quietCount > 12 then
        exit repeat
    end if
    delay 0.25
end repeat
return "handling_session_notes_if_present" & linefeed & "template_import_finished"
''',
        step_timeout=60.0,
    )

    return {
        "status": "imported",
        "method": "macos_accessibility",
        "template_path": str(template),
        "process_name": process_name,
        "steps": steps,
        "raw_output": "\n".join(steps),
    }


def apply_swift_ax_pan_assignments(
    assignments: Sequence[Mapping[str, Any]],
    *,
    label: str = "pan_apply",
    process_name: str = "Pro Tools",
    window_name: str = "Mix",
    helper_path: str | Path = "scripts/protools_ax_dump.swift",
    timeout_seconds: float = 30.0,
    swift_path: str = "swift",
    module_cache_path: str = "/private/tmp/mixprep-swift-module-cache",
    ensure_window: bool = True,
    osascript_path: str = "osascript",
    max_pages: int = 12,
) -> dict[str, Any]:
    """Apply planned track pan values through the local Swift AX helper."""
    helper = Path(helper_path)
    command = [
        swift_path,
        "-module-cache-path",
        module_cache_path,
        str(helper),
        "--process-name",
        process_name,
        "--window-name",
        window_name,
        "--label",
        label,
        "--max-headers",
        "1",
        "--pan-max-pages",
        str(max(1, max_pages)),
    ]
    for assignment in assignments:
        track = str(assignment.get("track_name") or assignment.get("track") or "").strip()
        if not track:
            continue
        try:
            pan_position = int(assignment.get("pan_position"))
        except (TypeError, ValueError):
            continue
        command.extend(["--set-pan", track, str(pan_position)])
    if "--set-pan" not in command:
        return {
            "summary": {"requested_count": 0, "applied_count": 0, "failed_count": 0},
            "applications": [],
        }
    if ensure_window:
        ensure_protools_window(process_name=process_name, window_name=window_name, osascript_path=osascript_path)
    try:
        result = subprocess.run(
            command,
            text=True,
            capture_output=True,
            check=False,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        raise ProToolsUICaptureError(f"Timed out after {timeout_seconds:g}s while applying pan with Swift AX helper.") from exc
    except OSError as exc:
        raise ProToolsUICaptureError(f"Unable to run Swift AX pan helper: {exc}") from exc
    if result.returncode not in {0, 2}:
        raise ProToolsUICaptureError((result.stderr or "").strip() or f"Swift AX helper exited with {result.returncode}")
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise ProToolsUICaptureError(f"Swift AX helper returned invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ProToolsUICaptureError("Swift AX helper returned a non-object JSON value.")
    if result.returncode == 2:
        raise ProToolsUICaptureError("macOS Accessibility denied Swift AX helper access.")
    applications = data.get("pan_applications")
    if not isinstance(applications, list):
        applications = []
    applied_count = sum(1 for item in applications if isinstance(item, Mapping) and item.get("status") in {"applied", "already_set"})
    return {
        "summary": {
            "requested_count": len(applications),
            "applied_count": applied_count,
            "failed_count": len(applications) - applied_count,
            "window": (data.get("diagnostics") or {}).get("window") if isinstance(data.get("diagnostics"), Mapping) else None,
        },
        "applications": applications,
    }


def apply_swift_ax_output_assignments(
    assignments: Sequence[Mapping[str, Any]],
    *,
    label: str = "output_apply",
    process_name: str = "Pro Tools",
    window_name: str = "Edit",
    helper_path: str | Path = "scripts/protools_ax_dump.swift",
    timeout_seconds: float = 30.0,
    swift_path: str = "swift",
    module_cache_path: str = "/private/tmp/mixprep-swift-module-cache",
    ensure_window: bool = True,
    osascript_path: str = "osascript",
    max_pages: int = 80,
) -> dict[str, Any]:
    """Apply planned track output bus names through the local Swift AX helper."""
    helper = Path(helper_path)
    command = [
        swift_path,
        "-module-cache-path",
        module_cache_path,
        str(helper),
        "--process-name",
        process_name,
        "--window-name",
        window_name,
        "--label",
        label,
        "--max-headers",
        "512",
        "--output-max-pages",
        str(max(1, int(max_pages))),
    ]
    for assignment in assignments:
        track = str(assignment.get("track_name") or assignment.get("track") or "").strip()
        output = str(assignment.get("output_name") or assignment.get("output") or "").strip()
        route_mode = str(assignment.get("route_mode") or assignment.get("mode") or "").strip()
        if track and output:
            flag = "--set-output-track" if route_mode == "track" else "--set-output"
            command.extend([flag, track, output])
    if "--set-output" not in command and "--set-output-track" not in command:
        return {
            "summary": {"requested_count": 0, "applied_count": 0, "failed_count": 0},
            "applications": [],
        }
    if ensure_window:
        ensure_protools_window(process_name=process_name, window_name=window_name, osascript_path=osascript_path)
    try:
        result = subprocess.run(
            command,
            text=True,
            capture_output=True,
            check=False,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        raise ProToolsUICaptureError(f"Timed out after {timeout_seconds:g}s while applying output routes with Swift AX helper.") from exc
    except OSError as exc:
        raise ProToolsUICaptureError(f"Unable to run Swift AX output helper: {exc}") from exc
    if result.returncode not in {0, 2}:
        raise ProToolsUICaptureError((result.stderr or "").strip() or f"Swift AX helper exited with {result.returncode}")
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise ProToolsUICaptureError(f"Swift AX helper returned invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ProToolsUICaptureError("Swift AX helper returned a non-object JSON value.")
    if result.returncode == 2:
        raise ProToolsUICaptureError("macOS Accessibility denied Swift AX helper access.")
    applications = data.get("output_applications")
    if not isinstance(applications, list):
        applications = []
    applied_count = sum(1 for item in applications if isinstance(item, Mapping) and item.get("status") in {"applied", "already_set"})
    return {
        "summary": {
            "requested_count": len(applications),
            "applied_count": applied_count,
            "failed_count": len(applications) - applied_count,
            "window": (data.get("diagnostics") or {}).get("window") if isinstance(data.get("diagnostics"), Mapping) else None,
        },
        "applications": applications,
    }


def ensure_protools_window(
    *,
    process_name: str = "Pro Tools",
    window_name: str = "Mix",
    osascript_path: str = "osascript",
) -> bool:
    """Ask Pro Tools to show a named top-level window through its Window menu."""
    menu_item = window_name.strip()
    if not menu_item:
        return False
    script = (
        f'tell application "System Events" to tell process "{escape_applescript_string(process_name)}" '
        f'to click menu item "{escape_applescript_string(menu_item)}" of menu "Window" of menu bar 1'
    )
    try:
        result = subprocess.run(
            [osascript_path, "-e", script],
            text=True,
            capture_output=True,
            check=False,
            timeout=5.0,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def crawl_ui_pages(
    *,
    label: str = "current",
    expected_tracks: Sequence[str] = (),
    max_pages: int = 12,
    stop_after_stale_pages: int = 2,
    capture_page: Callable[[int], str],
    scroll_page: Callable[[int], None] | None = None,
    source: str = "mixprep.protools_ui.crawl_ui_pages",
) -> dict[str, Any]:
    """Capture and combine multiple UI pages until coverage or staleness stops.

    The crawler is template-agnostic. A PTSL track list can be provided as
    ``expected_tracks`` to turn the result into an explicit coverage report.
    """
    if max_pages < 1:
        raise ProToolsUICaptureError("max_pages must be at least 1")
    expected = [clean_value(track) for track in expected_tracks if clean_value(track)]
    expected_set = set(expected)
    page_records: list[dict[str, Any]] = []
    captures: list[dict[str, Any]] = []
    seen_tracks: set[str] = set()
    stale_pages = 0
    stop_reason = "max_pages_reached"

    for page_index in range(1, max_pages + 1):
        raw_text = capture_page(page_index)
        capture = parse_ui_dump(raw_text, label=label, source=f"{source}:page-{page_index}")
        observations = capture.get("observations") if isinstance(capture.get("observations"), list) else []
        page_tracks = [
            clean_value(str(observation.get("track", "")))
            for observation in observations
            if isinstance(observation, Mapping) and clean_value(str(observation.get("track", "")))
        ]
        new_tracks = sorted(set(page_tracks) - seen_tracks)
        seen_tracks.update(page_tracks)
        captures.append(capture)
        page_records.append(
            {
                "page": page_index,
                "raw_line_count": len(raw_text.splitlines()),
                "observation_count": len(page_tracks),
                "track_count": len(set(page_tracks)),
                "new_track_count": len(new_tracks),
                "new_tracks": new_tracks,
            }
        )

        if expected_set and expected_set.issubset(seen_tracks):
            stop_reason = "expected_tracks_complete"
            break
        if not new_tracks:
            stale_pages += 1
        else:
            stale_pages = 0
        if stale_pages >= stop_after_stale_pages:
            stop_reason = "stale_pages"
            break
        if page_index < max_pages and scroll_page is not None:
            scroll_page(page_index)

    combined = combine_ui_captures(captures, label=label, source=source)
    coverage = ui_capture_coverage(combined, expected_tracks=expected)
    scope = combined.get("scope")
    if not isinstance(scope, dict):
        scope = {}
    scope.update(
        {
            "coverage": "crawled_pages",
            "complete_template_crawl": coverage["complete"],
            "page_count": len(captures),
            "stop_reason": stop_reason,
            "expected_track_count": coverage["expected_track_count"],
            "matched_expected_track_count": coverage["matched_expected_track_count"],
            "missing_expected_track_count": coverage["missing_expected_track_count"],
        }
    )
    combined["scope"] = scope
    combined["crawl"] = {
        "source": source,
        "page_records": page_records,
        "stop_reason": stop_reason,
        "max_pages": max_pages,
        "stop_after_stale_pages": stop_after_stale_pages,
    }
    combined["coverage"] = coverage
    return combined


def capture_accessibility_pages(
    *,
    label: str = "current",
    expected_tracks: Sequence[str] = (),
    process_name: str = "Pro Tools",
    window_name: str | None = None,
    scope: str = "track-headers",
    timeout_seconds: float = 20.0,
    max_pages: int = 12,
    stop_after_stale_pages: int = 2,
    osascript_path: str = "osascript",
) -> dict[str, Any]:
    """Crawl Pro Tools UI pages with read-only captures plus viewport scrolling."""

    def capture_page(_page_index: int) -> str:
        return capture_accessibility_dump(
            process_name=process_name,
            window_name=window_name,
            timeout_seconds=timeout_seconds,
            osascript_path=osascript_path,
            scope=scope,
        )

    def scroll_page(_page_index: int) -> None:
        scroll_accessibility_window(
            process_name=process_name,
            window_name=window_name,
            osascript_path=osascript_path,
            timeout_seconds=timeout_seconds,
        )

    return crawl_ui_pages(
        label=label,
        expected_tracks=expected_tracks,
        max_pages=max_pages,
        stop_after_stale_pages=stop_after_stale_pages,
        capture_page=capture_page,
        scroll_page=scroll_page,
        source="mixprep.protools_ui.capture_accessibility_pages",
    )


def scroll_accessibility_window(
    *,
    process_name: str = "Pro Tools",
    window_name: str | None = None,
    osascript_path: str = "osascript",
    timeout_seconds: float = 10.0,
) -> None:
    """Scroll the active Pro Tools edit view down one page.

    This changes only the UI viewport. It does not save, edit clips, or issue
    Pro Tools session mutation commands.
    """
    script = build_scroll_window_applescript(process_name=process_name, window_name=window_name or "")
    try:
        result = subprocess.run(
            [osascript_path],
            input=script,
            text=True,
            capture_output=True,
            check=False,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        raise ProToolsUICaptureError(f"Timed out after {timeout_seconds:g}s while scrolling Pro Tools UI.") from exc
    except OSError as exc:
        raise ProToolsUICaptureError(f"Unable to run {osascript_path}: {exc}") from exc
    if result.returncode != 0:
        raise ProToolsUICaptureError((result.stderr or "").strip() or f"{osascript_path} exited with {result.returncode}")


def ui_capture_coverage(capture: Mapping[str, Any], *, expected_tracks: Sequence[str]) -> dict[str, Any]:
    """Compare a UI capture against a PTSL/full-template track-name baseline."""
    observations = capture.get("observations") if isinstance(capture.get("observations"), list) else []
    captured = {
        clean_value(str(observation.get("track", "")))
        for observation in observations
        if isinstance(observation, Mapping) and clean_value(str(observation.get("track", "")))
    }
    expected = {clean_value(track) for track in expected_tracks if clean_value(track)}
    missing = sorted(expected - captured)
    extra = sorted(captured - expected) if expected else []
    return {
        "expected_track_count": len(expected),
        "captured_track_count": len(captured),
        "matched_expected_track_count": len(expected & captured) if expected else len(captured),
        "missing_expected_track_count": len(missing),
        "missing_expected_tracks": missing,
        "extra_captured_track_count": len(extra),
        "extra_captured_tracks": extra,
        "complete": bool(expected) and not missing,
    }


def build_accessibility_dump_applescript(*, process_name: str, window_name: str, max_depth: int) -> str:
    """Render the bundled AppleScript with shell-free string substitution."""
    return (
        ACCESSIBILITY_DUMP_APPLESCRIPT.replace("__PROCESS_NAME__", escape_applescript_string(process_name))
        .replace("__WINDOW_NAME__", escape_applescript_string(window_name))
        .replace("__MAX_DEPTH__", str(max_depth))
    )


def build_track_headers_dump_applescript(*, process_name: str, window_name: str) -> str:
    """Render the targeted AppleScript for Pro Tools track header fields."""
    return (
        TRACK_HEADERS_DUMP_APPLESCRIPT.replace("__PROCESS_NAME__", escape_applescript_string(process_name))
        .replace("__WINDOW_NAME__", escape_applescript_string(window_name))
    )


def build_import_session_data_applescript(
    *,
    template_path: Path,
    process_name: str,
    pro_tools_app_name: str,
    timeout_seconds: float,
) -> str:
    """Render the Import Session Data AppleScript for macOS Accessibility."""
    return (
        IMPORT_SESSION_DATA_APPLESCRIPT.replace("__PROCESS_NAME__", escape_applescript_string(process_name))
        .replace("__PRO_TOOLS_APP__", escape_applescript_string(pro_tools_app_name))
        .replace("__TEMPLATE_PATH__", escape_applescript_string(str(template_path)))
        .replace("__TIMEOUT_SECONDS__", str(max(1, int(timeout_seconds))))
    )


def build_scroll_window_applescript(*, process_name: str, window_name: str) -> str:
    """Render a small script that focuses Pro Tools and sends Page Down."""
    return (
        '''
on findWindow(processName, requestedWindowName)
    tell application "System Events"
        if not (exists process processName) then error "Process not found: " & processName number 1001
        tell process processName
            set frontmost to true
            if requestedWindowName is "" then return window 1
            repeat with candidateWindow in windows
                try
                    if (name of candidateWindow as text) contains requestedWindowName then return candidateWindow
                end try
            end repeat
            error "Window not found: " & requestedWindowName number 1002
        end tell
    end tell
end findWindow

set targetWindow to my findWindow("__PROCESS_NAME__", "__WINDOW_NAME__")
tell application "System Events"
    perform action "AXRaise" of targetWindow
    key code 121
end tell
'''
        .replace("__PROCESS_NAME__", escape_applescript_string(process_name))
        .replace("__WINDOW_NAME__", escape_applescript_string(window_name))
    )


def combine_ui_captures(
    captures: Sequence[Mapping[str, Any]],
    *,
    label: str = "unknown",
    source: str = "mixprep.protools_ui.combine_ui_captures",
) -> dict[str, Any]:
    """Combine multiple page captures into one UI capture.

    Later pages replace earlier pages for the same track. This mirrors a
    page-by-page crawler where the most recent visible value is usually the
    clearest read.
    """
    observations_by_track: dict[str, dict[str, Any]] = {}
    object_column_seen = False
    raw_observation_count = 0

    for page_index, capture in enumerate(captures, start=1):
        scope = capture.get("scope")
        if isinstance(scope, Mapping) and scope.get("object_column_seen"):
            object_column_seen = True
        observations = capture.get("observations")
        if not isinstance(observations, list):
            continue
        for observation in observations:
            if not isinstance(observation, Mapping):
                continue
            track = clean_value(str(observation.get("track", "")))
            if not track:
                continue
            raw_observation_count += 1
            normalized = dict(observation)
            normalized["ui_capture_page"] = page_index
            observations_by_track[track] = normalized

    observations = list(observations_by_track.values())
    return {
        "label": label,
        "capture_type": "combined_ui_text_dump",
        "combined_at": datetime.now(timezone.utc).isoformat(),
        "source": source,
        "scope": {
            "coverage": "combined_saved_dumps",
            "complete_template_crawl": False,
            "object_column_seen": object_column_seen,
            "page_count": len(captures),
            "raw_observation_count": raw_observation_count,
            "deduped_observation_count": len(observations),
        },
        "observations": observations,
    }


def update_route_fields(record: dict[str, Any], line: str) -> None:
    """Update one in-progress track record from a line of UI text."""
    lowered = line.lower()
    if ID_RE.search(line):
        if "inpt" in lowered:
            value = extract_selector_value(line, fallback_patterns=[NO_INPUT_RE])
            if value:
                record["ui_main_input"] = value
        elif "opna" in lowered:
            value = extract_selector_value(line, fallback_patterns=[OUTPUT_RE])
            if value:
                record["ui_main_output_raw"] = value
        elif "obna" in lowered:
            value = extract_selector_value(line, fallback_patterns=[NO_OBJECT_RE, OBJECT_VALUE_RE])
            if value:
                record["ui_object_assignment_raw"] = value
        return

    if record.get("ui_main_input") is None and NO_INPUT_RE.search(line):
        record["ui_main_input"] = "no input"
    if record.get("ui_main_output_raw") is None:
        output = first_match(OUTPUT_RE, line)
        if output:
            record["ui_main_output_raw"] = output
    if record.get("ui_object_assignment_raw") is None and NO_OBJECT_RE.search(line):
        record["ui_object_assignment_raw"] = "no object"
    elif record.get("ui_object_assignment_raw") is None:
        object_value = first_match(OBJECT_VALUE_RE, line)
        if object_value and object_value.upper() != "OBJECT":
            record["ui_object_assignment_raw"] = object_value


def finalize_observation(record: Mapping[str, Any], *, object_column_seen: bool) -> dict[str, Any]:
    """Convert one parsed track record into a stable UI observation."""
    object_value = record.get("ui_object_assignment_raw")
    output_value = record.get("ui_main_output_raw")
    if object_value == "no object" and isinstance(output_value, str) and BED_RE.search(output_value):
        classification = "renderer_bed_route"
    elif object_value and object_value != "no object":
        classification = "renderer_object_candidate"
    elif object_column_seen:
        classification = "unknown_until_object_column_read"
    else:
        classification = "object_column_not_seen"

    return {
        "track": record.get("track"),
        "ui_track_type": record.get("ui_track_type"),
        "ui_folder_state": record.get("ui_folder_state"),
        "ui_main_input": record.get("ui_main_input"),
        "ui_main_output_raw": output_value,
        "ui_main_output_confidence": "visible" if output_value else "needs_second_pass",
        "ui_object_assignment_raw": object_value,
        "ui_object_assignment_confidence": "visible" if object_value else "needs_second_pass",
        "object_classification": classification,
        "raw_line_count": len(record.get("raw_lines", [])) if isinstance(record.get("raw_lines"), list) else None,
    }


def normalize_track_type(kind: str) -> str:
    """Normalize Pro Tools UI track kind text to PTSL-style type names."""
    normalized = kind.strip().lower()
    if normalized == "routing folder":
        return "TType_RoutingFolder"
    if normalized == "basic folder":
        return "TType_BasicFolder"
    return f"TType_{kind.strip().title().replace(' ', '')}"


def normalize_ui_track_name(raw_name: str) -> tuple[str, str | None]:
    """Return a clean track name plus optional Pro Tools folder state."""
    name = clean_value(raw_name)
    folder_state: str | None = None
    while match := FOLDER_STATE_RE.match(name):
        state = match.group("state").lower()
        if state in {"open", "closed"}:
            folder_state = state
        name = clean_value(match.group("name"))
    return name, folder_state


def extract_selector_value(line: str, *, fallback_patterns: Sequence[re.Pattern[str]]) -> str | None:
    """Extract a selector value from a UI line containing a Pro Tools accessibility id."""
    for pattern in fallback_patterns:
        value = first_match(pattern, line)
        if value:
            return value
    chunks = re.split(
        r"\b(?:ID:|id=|identifier=|AXIdentifier=)\s*[\"']?(?:inpt|opna|opnu|obna)[\"']?",
        line,
        flags=re.IGNORECASE,
    )
    if chunks:
        value = clean_value(extract_best_string_value(chunks[0]) or chunks[0])
        if value and len(value) <= 40:
            return value
    return None


def first_match(pattern: re.Pattern[str], text: str) -> str | None:
    """Return the first cleaned regex match."""
    match = pattern.search(text)
    return clean_value(match.group(0)) if match else None


def clean_value(value: str) -> str:
    """Collapse whitespace and trim common UI punctuation."""
    return re.sub(r"\s+", " ", value).strip(" -:\t\"'")


def extract_best_string_value(text: str) -> str | None:
    """Extract the last quoted AX field value from a generic UI dump line."""
    matches = [match.group(1) for match in APPLESCRIPT_STRING_RE.finditer(text)]
    usable = [clean_value(item) for item in matches if clean_value(item)]
    return usable[-1] if usable else None


def escape_applescript_string(value: str) -> str:
    """Escape a value for insertion inside an AppleScript string literal."""
    return value.replace("\\", "\\\\").replace('"', '\\"')
