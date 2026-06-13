#!/usr/bin/env swift
import ApplicationServices
import AppKit
import Foundation

struct TrackObservation: Codable {
    var track: String
    var ui_track_type: String?
    var ui_folder_state: String?
    var ui_main_input: String?
    var ui_main_output_raw: String?
    var ui_object_assignment_raw: String?
    var ui_pan_values: [String]?
    var object_classification: String
    var ui_frame: FrameObservation?
}

struct PanAssignment: Codable {
    var track: String
    var target: Int
}

struct PanApplication: Codable {
    var track: String
    var target: Int
    var status: String
    var before: Int?
    var after: Int?
    var control_id: String?
}

struct OutputAssignment: Codable {
    var track: String
    var output: String
}

struct OutputApplication: Codable {
    var track: String
    var output: String
    var status: String
    var before: String?
    var after: String?
    var control_id: String?
}

struct FrameObservation: Codable {
    var x: Double
    var y: Double
    var width: Double
    var height: Double
}

struct DumpScope: Codable {
    var coverage: String
    var complete_template_crawl: Bool
    var object_column_seen: Bool
    var page_count: Int
}

struct DumpResult: Codable {
    var label: String
    var capture_type: String
    var captured_at: String
    var source: String
    var scope: DumpScope
    var observations: [TrackObservation]
    var pan_applications: [PanApplication]?
    var output_applications: [OutputApplication]?
    var output_track_menu_probe: [String]?
    var output_track_menu_tree_probe: [String]?
    var diagnostics: [String: String]
}

struct Options {
    var processName = "Pro Tools"
    var windowName = "Edit"
    var label = "current"
    var maxHeaders = 256
    var expandClosedFolders = false
    var dragTrackName: String?
    var dragTargetFolderName: String?
    var dragSourceOffsetX: Double = 70
    var dragSourceOffsetY: Double = 0.5
    var dragTargetOffsetX: Double = 70
    var dragTargetOffsetY: Double = 0.5
    var dragSurface = "edit-headers"
    var panAssignments: [PanAssignment] = []
    var panMaxPages = 12
    var outputAssignments: [OutputAssignment] = []
    var outputTrackAssignments: [OutputAssignment] = []
    var outputMaxPages = 24
    var outputTrackMenuProbeTrack: String?
    var outputTrackMenuTreeProbeTrack: String?
}

func parseOptions() -> Options {
    var options = Options()
    var args = CommandLine.arguments.dropFirst()
    while let arg = args.first {
        args = args.dropFirst()
        switch arg {
        case "--process-name":
            if let value = args.first { options.processName = value; args = args.dropFirst() }
        case "--window-name":
            if let value = args.first { options.windowName = value; args = args.dropFirst() }
        case "--label":
            if let value = args.first { options.label = value; args = args.dropFirst() }
        case "--max-headers":
            if let value = args.first, let parsed = Int(value) { options.maxHeaders = parsed; args = args.dropFirst() }
        case "--expand-closed-folders":
            options.expandClosedFolders = true
        case "--drag-track-to-folder":
            if let source = args.first {
                options.dragTrackName = source
                args = args.dropFirst()
            }
            if let target = args.first {
                options.dragTargetFolderName = target
                args = args.dropFirst()
            }
        case "--drag-source-offset-x":
            if let value = args.first, let parsed = Double(value) {
                options.dragSourceOffsetX = parsed
                args = args.dropFirst()
            }
        case "--drag-source-offset-y":
            if let value = args.first, let parsed = Double(value) {
                options.dragSourceOffsetY = parsed
                args = args.dropFirst()
            }
        case "--drag-target-offset-x":
            if let value = args.first, let parsed = Double(value) {
                options.dragTargetOffsetX = parsed
                args = args.dropFirst()
            }
        case "--drag-target-offset-y":
            if let value = args.first, let parsed = Double(value) {
                options.dragTargetOffsetY = parsed
                args = args.dropFirst()
            }
        case "--drag-surface":
            if let value = args.first {
                options.dragSurface = value
                args = args.dropFirst()
            }
        case "--set-pan":
            if let track = args.first {
                args = args.dropFirst()
                if let value = args.first, let parsed = Int(value) {
                    options.panAssignments.append(PanAssignment(track: track, target: parsed))
                    args = args.dropFirst()
                }
            }
        case "--pan-max-pages":
            if let value = args.first, let parsed = Int(value) {
                options.panMaxPages = max(1, parsed)
                args = args.dropFirst()
            }
        case "--set-output":
            if let track = args.first {
                args = args.dropFirst()
                if let output = args.first {
                    options.outputAssignments.append(OutputAssignment(track: track, output: output))
                    args = args.dropFirst()
                }
            }
        case "--set-output-track":
            if let track = args.first {
                args = args.dropFirst()
                if let output = args.first {
                    options.outputTrackAssignments.append(OutputAssignment(track: track, output: output))
                    args = args.dropFirst()
                }
            }
        case "--output-max-pages":
            if let value = args.first, let parsed = Int(value) {
                options.outputMaxPages = max(1, parsed)
                args = args.dropFirst()
            }
        case "--probe-output-track-menu":
            if let track = args.first {
                options.outputTrackMenuProbeTrack = track
                args = args.dropFirst()
            }
        case "--probe-output-track-menu-tree":
            if let track = args.first {
                options.outputTrackMenuTreeProbeTrack = track
                args = args.dropFirst()
            }
        default:
            continue
        }
    }
    return options
}

func axValue<T>(_ element: AXUIElement, _ attribute: String, as type: T.Type) -> T? {
    var raw: CFTypeRef?
    let error = AXUIElementCopyAttributeValue(element, attribute as CFString, &raw)
    if error != .success {
        return nil
    }
    return raw as? T
}

func axString(_ element: AXUIElement, _ attribute: String) -> String? {
    if let value = axValue(element, attribute, as: NSString.self) {
        let text = value as String
        return text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? nil : text
    }
    if let value = axValue(element, attribute, as: String.self) {
        return value.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? nil : value
    }
    return nil
}

func axCGRect(_ element: AXUIElement) -> CGRect? {
    var frameValue: CFTypeRef?
    if AXUIElementCopyAttributeValue(element, "AXFrame" as CFString, &frameValue) == .success,
       let value = frameValue, CFGetTypeID(value) == AXValueGetTypeID() {
        var frame = CGRect.zero
        if AXValueGetValue(value as! AXValue, .cgRect, &frame) {
            return frame
        }
    }

    var positionValue: CFTypeRef?
    var sizeValue: CFTypeRef?
    guard AXUIElementCopyAttributeValue(element, kAXPositionAttribute as CFString, &positionValue) == .success,
          AXUIElementCopyAttributeValue(element, kAXSizeAttribute as CFString, &sizeValue) == .success,
          let rawPosition = positionValue,
          let rawSize = sizeValue,
          CFGetTypeID(rawPosition) == AXValueGetTypeID(),
          CFGetTypeID(rawSize) == AXValueGetTypeID() else {
        return nil
    }

    var position = CGPoint.zero
    var size = CGSize.zero
    if AXValueGetValue(rawPosition as! AXValue, .cgPoint, &position),
       AXValueGetValue(rawSize as! AXValue, .cgSize, &size) {
        return CGRect(origin: position, size: size)
    }
    return nil
}

func children(_ element: AXUIElement) -> [AXUIElement] {
    return axValue(element, kAXChildrenAttribute, as: NSArray.self) as? [AXUIElement] ?? []
}

func descendants(_ element: AXUIElement, maxDepth: Int) -> [AXUIElement] {
    if maxDepth <= 0 {
        return []
    }
    var result: [AXUIElement] = []
    for child in children(element) {
        result.append(child)
        result.append(contentsOf: descendants(child, maxDepth: maxDepth - 1))
    }
    return result
}

func identifier(_ element: AXUIElement) -> String? {
    return axString(element, "AXIdentifier")
}

func nameOrValue(_ element: AXUIElement) -> String? {
    return axString(element, kAXValueAttribute)
        ?? axString(element, kAXTitleAttribute)
        ?? axString(element, kAXDescriptionAttribute)
}

func axInt(_ element: AXUIElement, _ attribute: String) -> Int? {
    if let value = axValue(element, attribute, as: NSNumber.self) {
        return value.intValue
    }
    if let value = axString(element, attribute) {
        return Int(value.trimmingCharacters(in: .whitespacesAndNewlines))
    }
    return nil
}

func runningApplication(named processName: String) -> NSRunningApplication? {
    let requestedProTools = processName.caseInsensitiveCompare("Pro Tools") == .orderedSame
    return NSWorkspace.shared.runningApplications.first { app in
        app.localizedName == processName || (requestedProTools && app.bundleIdentifier == "com.avid.ProTools")
    }
}

func activateApplication(_ app: NSRunningApplication, window: AXUIElement?, diagnostics: inout [String: String]) {
    let activated: Bool
    if #available(macOS 14.0, *) {
        activated = app.activate()
    } else {
        activated = app.activate(options: [.activateIgnoringOtherApps])
    }
    diagnostics["activated_app"] = activated ? "true" : "false"
    if let window {
        let raised = AXUIElementPerformAction(window, kAXRaiseAction as CFString) == .success
        diagnostics["raised_window"] = raised ? "true" : "false"
    }
    Thread.sleep(forTimeInterval: 0.35)
}

func findWindow(in appElement: AXUIElement, containing windowName: String) -> AXUIElement? {
    let windows = axValue(appElement, kAXWindowsAttribute, as: NSArray.self) as? [AXUIElement] ?? []
    if windowName.isEmpty {
        return windows.first
    }
    return windows.first { window in
        let title = axString(window, kAXTitleAttribute) ?? ""
        return title.localizedCaseInsensitiveContains(windowName)
    }
}

func trackListTable(in window: AXUIElement) -> AXUIElement? {
    for child in children(window) {
        if identifier(child) == "ShHd" {
            return child
        }
    }
    return nil
}

func clickDisclosure(for row: AXUIElement) -> CGPoint? {
    guard let frame = axCGRect(row), frame.width > 0, frame.height > 0 else {
        return nil
    }
    let x = frame.minX + 4
    let y = frame.midY
    let point = CGPoint(x: x, y: y)
    guard let down = CGEvent(mouseEventSource: nil, mouseType: .leftMouseDown, mouseCursorPosition: point, mouseButton: .left),
          let up = CGEvent(mouseEventSource: nil, mouseType: .leftMouseUp, mouseCursorPosition: point, mouseButton: .left) else {
        return nil
    }
    down.post(tap: .cghidEventTap)
    usleep(50_000)
    up.post(tap: .cghidEventTap)
    return point
}

func closedFolderButtons(in table: AXUIElement) -> [(AXUIElement, String)] {
    var result: [(AXUIElement, String)] = []
    for element in descendants(table, maxDepth: 4) {
        let role = axString(element, kAXRoleAttribute) ?? ""
        if role != kAXButtonRole as String {
            continue
        }
        let title = axString(element, kAXTitleAttribute)
            ?? axString(element, kAXDescriptionAttribute)
            ?? axString(element, kAXValueAttribute)
            ?? ""
        if let parsed = trackNameAndType(title), parsed.2 == "closed" {
            result.append((element, parsed.0))
        }
    }
    return result
}

func expandClosedFolders(in window: AXUIElement, diagnostics: inout [String: String]) -> [String] {
    guard let table = trackListTable(in: window) else {
        return []
    }
    var expanded: [String] = []
    var clickedPoints: [String] = []

    for _ in 0..<8 {
        var expandedThisPass = false
        let before = Set(closedFolderButtons(in: table).map { $0.1 })
        for (element, name) in closedFolderButtons(in: table) {
            if let point = clickDisclosure(for: element) {
                clickedPoints.append("\(name)@\(Int(point.x)),\(Int(point.y))")
                Thread.sleep(forTimeInterval: 0.25)
                let after = Set(closedFolderButtons(in: table).map { $0.1 })
                if !after.contains(name) {
                    expanded.append(name)
                    expandedThisPass = true
                }
            } else if AXUIElementPerformAction(element, kAXPressAction as CFString) == .success {
                let after = Set(closedFolderButtons(in: table).map { $0.1 })
                if !after.contains(name) {
                    expanded.append(name)
                    expandedThisPass = true
                }
            }
            if expandedThisPass {
                break
            }
        }
        if before == Set(closedFolderButtons(in: table).map { $0.1 }) && !expandedThisPass {
            for (element, name) in closedFolderButtons(in: table) {
                if AXUIElementPerformAction(element, kAXPressAction as CFString) == .success {
                    let after = Set(closedFolderButtons(in: table).map { $0.1 })
                    if !after.contains(name) {
                        expanded.append(name)
                    }
                }
                expandedThisPass = true
                Thread.sleep(forTimeInterval: 0.2)
                break
            }
        }
        if !expandedThisPass {
            break
        }
    }
    if !expanded.isEmpty {
        Thread.sleep(forTimeInterval: 0.5)
    }
    diagnostics["expand_click_points"] = clickedPoints.joined(separator: ",")
    return expanded
}

func trackNameAndType(_ rawName: String) -> (String, String?, String?)? {
    var text = rawName.trimmingCharacters(in: .whitespacesAndNewlines)
    var folderState: String?
    var consumedPrefix = true
    while consumedPrefix {
        consumedPrefix = false
        for state in ["Open.", "Closed.", "Selected."] {
            if text.hasPrefix(state) {
                let normalized = state.dropLast().lowercased()
                if normalized == "open" || normalized == "closed" {
                    folderState = String(normalized)
                }
                text = String(text.dropFirst(state.count)).trimmingCharacters(in: .whitespacesAndNewlines)
                consumedPrefix = true
                break
            }
        }
    }
    let suffixes: [(String, String)] = [
        (" - Routing Folder Track", "TType_RoutingFolder"),
        (" - Basic Folder Track", "TType_BasicFolder"),
        (" - Audio Track", "TType_Audio"),
        (" - Aux Track", "TType_Aux"),
        (" - Master Track", "TType_Master"),
    ]
    for (suffix, trackType) in suffixes {
        if let range = text.range(of: suffix, options: [.caseInsensitive, .backwards]) {
            let name = text[..<range.lowerBound].trimmingCharacters(in: .whitespacesAndNewlines)
            return name.isEmpty ? nil : (name, trackType, folderState)
        }
    }
    return nil
}

func trackNameFromMixHeader(_ rawName: String) -> String? {
    var text = rawName.trimmingCharacters(in: .whitespacesAndNewlines)
    let suffixes = [
        " - Audio Track",
        " - Aux Track",
        " - Routing Folder Track",
        " - Basic Folder Track",
        " - Master Track",
        " - Instrument Track",
    ]
    for suffix in suffixes {
        if let range = text.range(of: suffix, options: [.caseInsensitive, .backwards]) {
            text = text[..<range.lowerBound].trimmingCharacters(in: .whitespacesAndNewlines)
            break
        }
    }
    return text.isEmpty ? nil : text
}

func mixTrackHeaders(in window: AXUIElement) -> [AXUIElement] {
    return children(window).filter { identifier($0) == "CHdr" }
}

func visibleMixTrackNames(in window: AXUIElement) -> [String] {
    return mixTrackHeaders(in: window).compactMap { header in
        let rawName = axString(header, kAXTitleAttribute)
            ?? axString(header, kAXDescriptionAttribute)
            ?? axString(header, kAXValueAttribute)
            ?? ""
        return trackNameFromMixHeader(rawName)
    }
}

func mixHeader(named trackName: String, in window: AXUIElement) -> AXUIElement? {
    for header in mixTrackHeaders(in: window) {
        let rawName = axString(header, kAXTitleAttribute)
            ?? axString(header, kAXDescriptionAttribute)
            ?? axString(header, kAXValueAttribute)
            ?? ""
        if trackNameFromMixHeader(rawName) == trackName {
            return header
        }
    }
    return nil
}

func panControls(in trackHeader: AXUIElement) -> [AXUIElement] {
    var controls: [AXUIElement] = []
    for element in descendants(trackHeader, maxDepth: 4) {
        let role = axString(element, kAXRoleAttribute) ?? ""
        if role != kAXSliderRole as String && role != kAXIncrementorRole as String && role != "AXKnob" {
            continue
        }
        let id = identifier(element) ?? ""
        let description = axString(element, kAXDescriptionAttribute) ?? ""
        if id.hasPrefix("pan") || description.localizedCaseInsensitiveContains("Pan") {
            controls.append(element)
        }
    }
    if controls.isEmpty {
        for element in descendants(trackHeader, maxDepth: 4) {
            let id = identifier(element) ?? ""
            if id == "knb1" || id == "knb2" {
                controls.append(element)
            }
        }
    }
    return controls
}

func applyPan(to control: AXUIElement, target: Int) -> PanApplication {
    let boundedTarget = min(100, max(-100, target))
    let before = axInt(control, kAXValueAttribute)
    guard let before else {
        return PanApplication(track: "", target: boundedTarget, status: "missing_current_value", before: nil, after: nil, control_id: identifier(control))
    }
    let delta = boundedTarget - before
    if delta == 0 {
        return PanApplication(track: "", target: boundedTarget, status: "already_set", before: before, after: before, control_id: identifier(control))
    }
    if delta % 5 != 0 {
        return PanApplication(track: "", target: boundedTarget, status: "unsupported_step", before: before, after: before, control_id: identifier(control))
    }
    let action = delta > 0 ? kAXIncrementAction as CFString : kAXDecrementAction as CFString
    let steps = abs(delta / 5)
    for _ in 0..<steps {
        let error = AXUIElementPerformAction(control, action)
        if error != .success {
            return PanApplication(track: "", target: boundedTarget, status: "action_failed_\(error.rawValue)", before: before, after: axInt(control, kAXValueAttribute), control_id: identifier(control))
        }
        usleep(25_000)
    }
    let after = axInt(control, kAXValueAttribute)
    let status = after == boundedTarget ? "applied" : "verification_mismatch"
    return PanApplication(track: "", target: boundedTarget, status: status, before: before, after: after, control_id: identifier(control))
}

func applyPanAssignments(_ assignments: [PanAssignment], in window: AXUIElement) -> [PanApplication] {
    var results: [PanApplication] = []
    for assignment in assignments {
        guard let header = mixHeader(named: assignment.track, in: window) else {
            results.append(PanApplication(track: assignment.track, target: assignment.target, status: "track_not_visible_in_mix_window", before: nil, after: nil, control_id: nil))
            continue
        }
        guard let control = panControls(in: header).first else {
            results.append(PanApplication(track: assignment.track, target: assignment.target, status: "pan_control_not_found", before: nil, after: nil, control_id: nil))
            continue
        }
        var result = applyPan(to: control, target: assignment.target)
        result.track = assignment.track
        results.append(result)
    }
    return results
}

func scrollMixHorizontally(in window: AXUIElement, diagnostics: inout [String: String]) -> Bool {
    guard let frame = axCGRect(window) else {
        diagnostics["pan_scroll_status"] = "missing_window_frame"
        return false
    }
    let point = CGPoint(x: frame.midX, y: frame.maxY - 35)
    CGWarpMouseCursorPosition(point)
    guard let event = CGEvent(
        scrollWheelEvent2Source: nil,
        units: .pixel,
        wheelCount: 3,
        wheel1: 0,
        wheel2: -900,
        wheel3: 0
    ) else {
        diagnostics["pan_scroll_status"] = "failed_to_create_scroll_event"
        return false
    }
    event.post(tap: .cghidEventTap)
    Thread.sleep(forTimeInterval: 0.35)
    diagnostics["pan_scroll_status"] = "posted"
    diagnostics["pan_scroll_point"] = "\(Int(point.x)),\(Int(point.y))"
    return true
}

func applyPanAssignmentsAcrossMixPages(
    _ assignments: [PanAssignment],
    in window: AXUIElement,
    maxPages: Int,
    diagnostics: inout [String: String]
) -> [PanApplication] {
    var pending = assignments
    var results: [PanApplication] = []
    var seenPageSignatures: Set<String> = []
    for page in 1...maxPages {
        let names = visibleMixTrackNames(in: window)
        let signature = names.joined(separator: "|")
        diagnostics["pan_page_\(page)_tracks"] = signature
        let visibleSet = Set(names)
        let visibleAssignments = pending.filter { visibleSet.contains($0.track) }
        if !visibleAssignments.isEmpty {
            results.append(contentsOf: applyPanAssignments(visibleAssignments, in: window))
            let completed = Set(visibleAssignments.map { $0.track })
            pending.removeAll { completed.contains($0.track) }
        }
        if pending.isEmpty {
            diagnostics["pan_pages_visited"] = "\(page)"
            break
        }
        if seenPageSignatures.contains(signature) && page > 1 {
            diagnostics["pan_stop_reason"] = "repeated_mix_page"
            break
        }
        seenPageSignatures.insert(signature)
        if !scrollMixHorizontally(in: window, diagnostics: &diagnostics) {
            diagnostics["pan_stop_reason"] = "scroll_failed"
            break
        }
    }
    for assignment in pending {
        results.append(PanApplication(track: assignment.track, target: assignment.target, status: "track_not_found_after_mix_scroll", before: nil, after: nil, control_id: nil))
    }
    diagnostics["pan_remaining_count"] = "\(pending.count)"
    return results
}

func firstChildValue(parent: AXUIElement, id wantedId: String) -> String? {
    for child in children(parent) {
        if identifier(child) == wantedId {
            return nameOrValue(child)
        }
    }
    return nil
}

func firstChild(parent: AXUIElement, id wantedId: String) -> AXUIElement? {
    for child in children(parent) {
        if identifier(child) == wantedId {
            return child
        }
    }
    return nil
}

func outputSelector(in trackHeader: AXUIElement) -> AXUIElement? {
    for child in children(trackHeader) {
        if identifier(child) == "ETIO" {
            return firstChild(parent: child, id: "opna")
        }
    }
    return nil
}

func postClick(at point: CGPoint) -> Bool {
    return postMouseClick(at: point, button: .left, downType: .leftMouseDown, upType: .leftMouseUp)
}

func postRightClick(at point: CGPoint) -> Bool {
    return postMouseClick(at: point, button: .right, downType: .rightMouseDown, upType: .rightMouseUp)
}

func postMouseClick(at point: CGPoint, button: CGMouseButton, downType: CGEventType, upType: CGEventType) -> Bool {
    CGWarpMouseCursorPosition(point)
    guard let down = CGEvent(mouseEventSource: nil, mouseType: downType, mouseCursorPosition: point, mouseButton: button),
          let up = CGEvent(mouseEventSource: nil, mouseType: upType, mouseCursorPosition: point, mouseButton: button) else {
        return false
    }
    down.post(tap: .cghidEventTap)
    usleep(50_000)
    up.post(tap: .cghidEventTap)
    return true
}

func pressEscape() {
    guard let down = CGEvent(keyboardEventSource: nil, virtualKey: 53, keyDown: true),
          let up = CGEvent(keyboardEventSource: nil, virtualKey: 53, keyDown: false) else {
        return
    }
    down.post(tap: .cghidEventTap)
    usleep(30_000)
    up.post(tap: .cghidEventTap)
}

func visibleMenuTexts(in appElement: AXUIElement) -> [String] {
    let allElements = descendants(appElement, maxDepth: 10)
    var seen: Set<String> = []
    var result: [String] = []
    for element in allElements {
        let role = axString(element, kAXRoleAttribute) ?? ""
        if role != kAXMenuItemRole as String && role != kAXMenuRole as String && role != kAXButtonRole as String {
            continue
        }
        guard let text = nameOrValue(element) ?? axString(element, kAXTitleAttribute) else {
            continue
        }
        let cleaned = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if cleaned.isEmpty || seen.contains(cleaned) {
            continue
        }
        seen.insert(cleaned)
        result.append(cleaned)
    }
    return result
}

func visibleMenuTreeLines(in appElement: AXUIElement, maxLines: Int = 160) -> [String] {
    var lines: [String] = []
    func walk(_ element: AXUIElement, depth: Int) {
        if lines.count >= maxLines {
            return
        }
        let role = axString(element, kAXRoleAttribute) ?? ""
        let text = (nameOrValue(element) ?? axString(element, kAXTitleAttribute) ?? "")
            .trimmingCharacters(in: .whitespacesAndNewlines)
        if role == kAXMenuRole as String || role == kAXMenuItemRole as String || role == kAXButtonRole as String {
            let frameText: String
            if let frame = axCGRect(element) {
                frameText = "@\(Int(frame.minX)),\(Int(frame.minY)),\(Int(frame.width)),\(Int(frame.height))"
            } else {
                frameText = "@?"
            }
            lines.append("\(depth)\t\(role)\t\(text)\t\(frameText)")
        }
        for child in children(element) {
            walk(child, depth: depth + 1)
        }
    }
    walk(appElement, depth: 0)
    return lines
}

func probeVisibleOutputTrackMenu(trackName: String, in window: AXUIElement, appElement: AXUIElement) -> [String] {
    let headers = trackHeaders(in: window, maxHeaders: 512)
    guard let header = headers.first(where: { $0.1 == trackName }),
          isVisible(header.4, in: window),
          let selector = outputSelector(in: header.0),
          let frame = axCGRect(selector) else {
        return ["probe_target_not_visible_or_output_selector_missing"]
    }
    let point = CGPoint(x: frame.midX, y: frame.midY)
    let clicked = postClick(at: point)
    Thread.sleep(forTimeInterval: 0.5)
    let texts = clicked ? visibleMenuTexts(in: appElement) : ["left_click_failed"]
    pressEscape()
    Thread.sleep(forTimeInterval: 0.15)
    return texts
}

func probeVisibleOutputTrackMenuTree(trackName: String, in window: AXUIElement, appElement: AXUIElement) -> [String] {
    let headers = trackHeaders(in: window, maxHeaders: 512)
    guard let header = headers.first(where: { $0.1 == trackName }),
          isVisible(header.4, in: window),
          let selector = outputSelector(in: header.0),
          let frame = axCGRect(selector) else {
        return ["probe_target_not_visible_or_output_selector_missing"]
    }
    let point = CGPoint(x: frame.midX, y: frame.midY)
    let clicked = postClick(at: point)
    Thread.sleep(forTimeInterval: 0.5)
    let lines = clicked ? visibleMenuTreeLines(in: appElement) : ["left_click_failed"]
    pressEscape()
    Thread.sleep(forTimeInterval: 0.15)
    return lines
}

func probeOutputTrackMenuAcrossEditPages(trackName: String, in window: AXUIElement, appElement: AXUIElement, maxPages: Int, diagnostics: inout [String: String]) -> [String] {
    for page in 1...maxPages {
        let probe = probeVisibleOutputTrackMenu(trackName: trackName, in: window, appElement: appElement)
        diagnostics["output_track_menu_probe_page_\(page)"] = probe.prefix(20).joined(separator: "|")
        if !probe.contains("probe_target_not_visible_or_output_selector_missing") {
            diagnostics["output_track_menu_probe_pages_visited"] = "\(page)"
            return probe
        }
        _ = scrollEditVertically(in: window, direction: "up", diagnostics: &diagnostics)
        Thread.sleep(forTimeInterval: 0.2)
    }
    diagnostics["output_track_menu_probe_pages_visited"] = "\(maxPages)"
    return ["probe_target_not_found_after_edit_scroll"]
}

func probeOutputTrackMenuTreeAcrossEditPages(trackName: String, in window: AXUIElement, appElement: AXUIElement, maxPages: Int, diagnostics: inout [String: String]) -> [String] {
    for page in 1...maxPages {
        let probe = probeVisibleOutputTrackMenuTree(trackName: trackName, in: window, appElement: appElement)
        diagnostics["output_track_menu_tree_probe_page_\(page)"] = probe.prefix(20).joined(separator: "|")
        if !probe.contains("probe_target_not_visible_or_output_selector_missing") {
            diagnostics["output_track_menu_tree_probe_pages_visited"] = "\(page)"
            return probe
        }
        _ = scrollEditVertically(in: window, direction: "up", diagnostics: &diagnostics)
        Thread.sleep(forTimeInterval: 0.2)
    }
    diagnostics["output_track_menu_tree_probe_pages_visited"] = "\(maxPages)"
    return ["probe_target_not_found_after_edit_scroll"]
}

func pressOrClick(_ element: AXUIElement) -> String {
    let error = AXUIElementPerformAction(element, kAXPressAction as CFString)
    if error == .success {
        return "pressed"
    }
    if let frame = axCGRect(element) {
        let point = CGPoint(x: frame.midX, y: frame.midY)
        return postClick(at: point) ? "clicked_after_press_failed_\(error.rawValue)" : "click_failed_after_press_failed_\(error.rawValue)"
    }
    return "press_failed_\(error.rawValue)"
}

func isVisible(_ frame: CGRect?, in window: AXUIElement) -> Bool {
    guard let frame, let windowFrame = axCGRect(window) else {
        return false
    }
    let top = windowFrame.minY + 40
    let bottom = windowFrame.maxY - 40
    return frame.width > 0 && frame.height > 0 && frame.maxY > top && frame.minY < bottom
}

func scrollEditVertically(in window: AXUIElement, direction: String, diagnostics: inout [String: String]) -> Bool {
    guard let frame = axCGRect(window) else {
        diagnostics["output_scroll_status"] = "missing_window_frame"
        return false
    }
    let point = CGPoint(x: frame.midX, y: frame.midY)
    CGWarpMouseCursorPosition(point)
    let amount: Int32 = direction == "up" ? 900 : -900
    guard let event = CGEvent(
        scrollWheelEvent2Source: nil,
        units: .pixel,
        wheelCount: 1,
        wheel1: amount,
        wheel2: 0,
        wheel3: 0
    ) else {
        diagnostics["output_scroll_status"] = "failed_to_create_scroll_event"
        return false
    }
    event.post(tap: .cghidEventTap)
    Thread.sleep(forTimeInterval: 0.35)
    diagnostics["output_scroll_status"] = "posted_\(direction)"
    diagnostics["output_scroll_point"] = "\(Int(point.x)),\(Int(point.y))"
    return true
}

func normalizedMenuText(_ value: String) -> String {
    return value
        .lowercased()
        .replacingOccurrences(of: #"[^a-z0-9]+"#, with: "", options: .regularExpression)
}

func textMatchesMenuTarget(_ text: String, target: String) -> Bool {
    let normalizedText = normalizedMenuText(text)
    let normalizedTarget = normalizedMenuText(target)
    if normalizedText.isEmpty || normalizedTarget.isEmpty {
        return false
    }
    return normalizedText == normalizedTarget || normalizedText.contains(normalizedTarget)
}

func menuCandidates(named target: String, in appElement: AXUIElement) -> [AXUIElement] {
    let allElements = descendants(appElement, maxDepth: 10)
    return allElements.filter { element in
        let role = axString(element, kAXRoleAttribute) ?? ""
        if role != kAXMenuItemRole as String && role != kAXButtonRole as String {
            return false
        }
        let text = nameOrValue(element) ?? axString(element, kAXTitleAttribute) ?? ""
        return textMatchesMenuTarget(text, target: target)
    }
}

func trackMenuCandidates(named target: String, in appElement: AXUIElement) -> [AXUIElement] {
    let normalizedTarget = target.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
    if normalizedTarget.isEmpty {
        return []
    }
    let allElements = descendants(appElement, maxDepth: 10)
    return allElements.filter { element in
        let role = axString(element, kAXRoleAttribute) ?? ""
        if role != kAXMenuItemRole as String && role != kAXButtonRole as String {
            return false
        }
        let text = (nameOrValue(element) ?? axString(element, kAXTitleAttribute) ?? "")
            .trimmingCharacters(in: .whitespacesAndNewlines)
            .lowercased()
        return text.hasPrefix("\(normalizedTarget)(")
    }
}

func distanceFrom(_ element: AXUIElement, to point: CGPoint) -> CGFloat {
    guard let frame = axCGRect(element) else {
        return CGFloat.greatestFiniteMagnitude
    }
    let dx = frame.midX - point.x
    let dy = frame.midY - point.y
    return sqrt(dx * dx + dy * dy)
}

func pressMenuItem(named target: String, in appElement: AXUIElement) -> String {
    let candidates = menuCandidates(named: target, in: appElement)
    guard let exact = candidates.first(where: { element in
        let text = nameOrValue(element) ?? axString(element, kAXTitleAttribute) ?? ""
        return normalizedMenuText(text) == normalizedMenuText(target)
    }) ?? candidates.first else {
        return "menu_item_not_found"
    }
    let status = pressOrClick(exact)
    return status == "pressed" ? "menu_item_pressed" : "menu_item_\(status)"
}

func pressMenuItem(named target: String, in appElement: AXUIElement, near point: CGPoint) -> String {
    let candidates = menuCandidates(named: target, in: appElement)
    guard let exact = candidates.sorted(by: { lhs, rhs in
        let lhsText = nameOrValue(lhs) ?? axString(lhs, kAXTitleAttribute) ?? ""
        let rhsText = nameOrValue(rhs) ?? axString(rhs, kAXTitleAttribute) ?? ""
        let lhsExact = normalizedMenuText(lhsText) == normalizedMenuText(target)
        let rhsExact = normalizedMenuText(rhsText) == normalizedMenuText(target)
        if lhsExact != rhsExact {
            return lhsExact
        }
        return distanceFrom(lhs, to: point) < distanceFrom(rhs, to: point)
    }).first else {
        return "menu_item_not_found"
    }
    let status = pressOrClick(exact)
    return status == "pressed" ? "menu_item_pressed" : "menu_item_\(status)"
}

func pressTrackMenuItem(named target: String, in appElement: AXUIElement) -> String {
    let candidates = trackMenuCandidates(named: target, in: appElement)
    guard let exact = candidates.first else {
        return "track_menu_item_not_found"
    }
    let status = pressOrClick(exact)
    return status == "pressed" ? "track_menu_item_pressed" : "track_menu_item_\(status)"
}

func applyVisibleOutputAssignments(_ assignments: [OutputAssignment], in window: AXUIElement, appElement: AXUIElement) -> [OutputApplication] {
    var results: [OutputApplication] = []
    let headers = trackHeaders(in: window, maxHeaders: 512)
    for assignment in assignments {
        guard let header = headers.first(where: { $0.1 == assignment.track }) else {
            results.append(OutputApplication(track: assignment.track, output: assignment.output, status: "track_not_visible_in_edit_window", before: nil, after: nil, control_id: nil))
            continue
        }
        guard isVisible(header.4, in: window) else {
            results.append(OutputApplication(track: assignment.track, output: assignment.output, status: "track_not_visible_in_edit_window", before: nil, after: nil, control_id: nil))
            continue
        }
        guard let selector = outputSelector(in: header.0) else {
            results.append(OutputApplication(track: assignment.track, output: assignment.output, status: "output_selector_not_found", before: nil, after: nil, control_id: nil))
            continue
        }
        let before = nameOrValue(selector)
        if let before, textMatchesMenuTarget(before, target: assignment.output) {
            results.append(OutputApplication(track: assignment.track, output: assignment.output, status: "already_set", before: before, after: before, control_id: identifier(selector)))
            continue
        }
        let selectorStatus = pressOrClick(selector)
        if !selectorStatus.hasPrefix("pressed") && !selectorStatus.hasPrefix("clicked_after_press_failed") {
            results.append(OutputApplication(track: assignment.track, output: assignment.output, status: "output_selector_\(selectorStatus)", before: before, after: nameOrValue(selector), control_id: identifier(selector)))
            continue
        }
        Thread.sleep(forTimeInterval: 0.35)
        let menuStatus = pressMenuItem(named: assignment.output, in: appElement)
        Thread.sleep(forTimeInterval: 0.35)
        var after = nameOrValue(selector)
        if after == before, let refreshedHeader = trackHeaders(in: window, maxHeaders: 512).first(where: { $0.1 == assignment.track }),
           let refreshedSelector = outputSelector(in: refreshedHeader.0) {
            after = nameOrValue(refreshedSelector)
        }
        let status = (after != nil && textMatchesMenuTarget(after!, target: assignment.output))
            ? "applied"
            : (menuStatus == "menu_item_pressed" ? "menu_item_pressed_unverified" : menuStatus)
        results.append(OutputApplication(track: assignment.track, output: assignment.output, status: status, before: before, after: after, control_id: identifier(selector)))
    }
    return results
}

func applyVisibleOutputTrackAssignments(_ assignments: [OutputAssignment], in window: AXUIElement, appElement: AXUIElement) -> [OutputApplication] {
    var results: [OutputApplication] = []
    let headers = trackHeaders(in: window, maxHeaders: 512)
    for assignment in assignments {
        guard let header = headers.first(where: { $0.1 == assignment.track }) else {
            results.append(OutputApplication(track: assignment.track, output: assignment.output, status: "track_not_visible_in_edit_window", before: nil, after: nil, control_id: nil))
            continue
        }
        guard isVisible(header.4, in: window) else {
            results.append(OutputApplication(track: assignment.track, output: assignment.output, status: "track_not_visible_in_edit_window", before: nil, after: nil, control_id: nil))
            continue
        }
        guard let selector = outputSelector(in: header.0) else {
            results.append(OutputApplication(track: assignment.track, output: assignment.output, status: "output_selector_not_found", before: nil, after: nil, control_id: nil))
            continue
        }
        let before = nameOrValue(selector)
        if let before, textMatchesMenuTarget(before, target: assignment.output) {
            results.append(OutputApplication(track: assignment.track, output: assignment.output, status: "already_set", before: before, after: before, control_id: identifier(selector)))
            continue
        }
        let selectorStatus = pressOrClick(selector)
        if !selectorStatus.hasPrefix("pressed") && !selectorStatus.hasPrefix("clicked_after_press_failed") {
            results.append(OutputApplication(track: assignment.track, output: assignment.output, status: "output_selector_\(selectorStatus)", before: before, after: nameOrValue(selector), control_id: identifier(selector)))
            continue
        }
        Thread.sleep(forTimeInterval: 0.25)
        let targetStatus = pressTrackMenuItem(named: assignment.output, in: appElement)
        Thread.sleep(forTimeInterval: 0.35)
        var after = nameOrValue(selector)
        if after == before, let refreshedHeader = trackHeaders(in: window, maxHeaders: 512).first(where: { $0.1 == assignment.track }),
           let refreshedSelector = outputSelector(in: refreshedHeader.0) {
            after = nameOrValue(refreshedSelector)
        }
        let status = (after != nil && textMatchesMenuTarget(after!, target: assignment.output))
            ? "applied"
            : "track_menu_target_\(targetStatus)"
        if status != "applied" {
            pressEscape()
            if let before, !before.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                let restore = applyVisibleOutputAssignments(
                    [OutputAssignment(track: assignment.track, output: before)],
                    in: window,
                    appElement: appElement
                ).first
                let restoreStatus = restore?.status ?? "restore_not_attempted"
                let restoredAfter = restore?.after ?? after
                results.append(OutputApplication(track: assignment.track, output: assignment.output, status: "\(status)_restore_\(restoreStatus)", before: before, after: restoredAfter, control_id: identifier(selector)))
                continue
            }
        }
        results.append(OutputApplication(track: assignment.track, output: assignment.output, status: status, before: before, after: after, control_id: identifier(selector)))
    }
    return results
}

func applyOutputAssignmentsAcrossEditPages(
    _ assignments: [OutputAssignment],
    in window: AXUIElement,
    appElement: AXUIElement,
    maxPages: Int,
    diagnostics: inout [String: String]
) -> [OutputApplication] {
    var pending = assignments
    var results: [OutputApplication] = []
    var seenPageSignatures: Set<String> = []
    for page in 1...maxPages {
        let headers = trackHeaders(in: window, maxHeaders: 512)
        let visibleNames = headers.filter { isVisible($0.4, in: window) }.map { $0.1 }
        diagnostics["output_page_\(page)_tracks"] = visibleNames.joined(separator: "|")
        let visibleSet = Set(visibleNames)
        let visibleAssignments = pending.filter { visibleSet.contains($0.track) }
        if !visibleAssignments.isEmpty {
            let pageResults = applyVisibleOutputAssignments(visibleAssignments, in: window, appElement: appElement)
            results.append(contentsOf: pageResults)
            let completed = Set(pageResults.map { $0.track })
            pending.removeAll { completed.contains($0.track) }
        }
        if pending.isEmpty {
            diagnostics["output_pages_visited"] = "\(page)"
            break
        }
        let signature = visibleNames.joined(separator: "|")
        if seenPageSignatures.contains(signature) && page > 1 {
            diagnostics["output_stop_reason"] = "repeated_edit_page"
            break
        }
        seenPageSignatures.insert(signature)
        let pendingHeader = pending.compactMap { assignment in
            headers.first(where: { $0.1 == assignment.track })
        }.first
        let windowFrame = axCGRect(window)
        let direction = (pendingHeader?.4?.midY ?? 0) < (windowFrame?.minY ?? 0) ? "up" : "down"
        if !scrollEditVertically(in: window, direction: direction, diagnostics: &diagnostics) {
            diagnostics["output_stop_reason"] = "scroll_failed"
            break
        }
    }
    for assignment in pending {
        results.append(OutputApplication(track: assignment.track, output: assignment.output, status: "track_not_found_after_edit_scroll", before: nil, after: nil, control_id: nil))
    }
    diagnostics["output_remaining_count"] = "\(pending.count)"
    return results
}

func applyOutputTrackAssignmentsAcrossEditPages(
    _ assignments: [OutputAssignment],
    in window: AXUIElement,
    appElement: AXUIElement,
    maxPages: Int,
    diagnostics: inout [String: String]
) -> [OutputApplication] {
    var pending = assignments
    var results: [OutputApplication] = []
    for page in 1...maxPages {
        diagnostics["output_track_page_\(page)_tracks"] = trackHeaders(in: window, maxHeaders: 10).map { $0.1 }.joined(separator: "|")
        let pageResults = applyVisibleOutputTrackAssignments(pending, in: window, appElement: appElement)
        let resolved = Set(pageResults.filter { $0.status != "track_not_visible_in_edit_window" }.map { $0.track })
        results.append(contentsOf: pageResults.filter { $0.status != "track_not_visible_in_edit_window" })
        pending = pending.filter { !resolved.contains($0.track) }
        if pending.isEmpty {
            break
        }
        let targetFrames = trackHeaders(in: window, maxHeaders: 512)
            .filter { header in pending.contains(where: { $0.track == header.1 }) }
            .compactMap { $0.4 }
        let direction = targetFrames.first.map { frame in
            if let windowFrame = axCGRect(window), frame.minY < windowFrame.minY {
                return "up"
            }
            return "down"
        } ?? "up"
        _ = scrollEditVertically(in: window, direction: direction, diagnostics: &diagnostics)
        Thread.sleep(forTimeInterval: 0.25)
    }
    for assignment in pending {
        results.append(OutputApplication(track: assignment.track, output: assignment.output, status: "track_not_found_after_edit_scroll", before: nil, after: nil, control_id: nil))
    }
    diagnostics["output_track_remaining_count"] = "\(pending.count)"
    return results
}

func fields(from trackHeader: AXUIElement) -> (String?, String?, String?) {
    var input: String?
    var output: String?
    var object: String?
    for child in children(trackHeader) {
        switch identifier(child) {
        case "ETIO":
            input = firstChildValue(parent: child, id: "inpt")
            output = firstChildValue(parent: child, id: "opna")
        case "ETOB":
            object = firstChildValue(parent: child, id: "obna")
        default:
            continue
        }
    }
    return (input, output, object)
}

func textFragments(from element: AXUIElement, maxDepth: Int) -> [String] {
    var values: [String] = []
    func append(_ value: String?) {
        guard let value else { return }
        let text = value.trimmingCharacters(in: .whitespacesAndNewlines)
        if !text.isEmpty {
            values.append(text)
        }
    }
    append(axString(element, kAXTitleAttribute))
    append(axString(element, kAXDescriptionAttribute))
    append(axString(element, kAXValueAttribute))
    append(axString(element, "AXIdentifier"))
    if maxDepth <= 0 {
        return values
    }
    for child in children(element) {
        values.append(contentsOf: textFragments(from: child, maxDepth: maxDepth - 1))
    }
    return values
}

func panValues(from trackHeader: AXUIElement) -> [String]? {
    let fragments = textFragments(from: trackHeader, maxDepth: 5)
    var found: [String] = []
    for fragment in fragments {
        if fragment.range(of: #"^[<>]?-?\+?\d{1,3}[<>]?$"#, options: .regularExpression) != nil {
            found.append(fragment)
        }
    }
    let unique = Array(NSOrderedSet(array: found)) as? [String] ?? found
    return unique.isEmpty ? nil : unique
}

func classify(output: String?, object: String?) -> String {
    guard let object = object, !object.isEmpty else {
        return "unknown_until_object_column_read"
    }
    if object.caseInsensitiveCompare("no object") == .orderedSame {
        if let output = output, output.localizedCaseInsensitiveContains("Bed ") {
            return "renderer_bed_route"
        }
        return "no_object"
    }
    return "renderer_object_candidate"
}

func frameObservation(_ frame: CGRect?) -> FrameObservation? {
    guard let frame else {
        return nil
    }
    return FrameObservation(
        x: Double(frame.origin.x),
        y: Double(frame.origin.y),
        width: Double(frame.size.width),
        height: Double(frame.size.height)
    )
}

func trackHeaders(in window: AXUIElement, maxHeaders: Int) -> [(AXUIElement, String, String?, String?, CGRect?)] {
    var result: [(AXUIElement, String, String?, String?, CGRect?)] = []
    var visitedHeaders = 0
    for element in children(window) {
        if identifier(element) != "LHdr" {
            continue
        }
        visitedHeaders += 1
        if visitedHeaders > maxHeaders {
            break
        }
        let rawName = axString(element, kAXTitleAttribute)
            ?? axString(element, kAXDescriptionAttribute)
            ?? axString(element, kAXValueAttribute)
            ?? ""
        guard let parsed = trackNameAndType(rawName) else {
            continue
        }
        result.append((element, parsed.0, parsed.1, parsed.2, axCGRect(element)))
    }
    return result
}

func trackListButtons(in window: AXUIElement) -> [(AXUIElement, String, String?, String?, CGRect?)] {
    guard let table = trackListTable(in: window) else {
        return []
    }
    var result: [(AXUIElement, String, String?, String?, CGRect?)] = []
    for element in descendants(table, maxDepth: 4) {
        let role = axString(element, kAXRoleAttribute) ?? ""
        if role != kAXButtonRole as String {
            continue
        }
        let title = axString(element, kAXTitleAttribute)
            ?? axString(element, kAXDescriptionAttribute)
            ?? axString(element, kAXValueAttribute)
            ?? ""
        guard let parsed = trackNameAndType(title) else {
            continue
        }
        result.append((element, parsed.0, parsed.1, parsed.2, axCGRect(element)))
    }
    return result
}

func postDrag(from start: CGPoint, to end: CGPoint) -> Bool {
    guard let down = CGEvent(mouseEventSource: nil, mouseType: .leftMouseDown, mouseCursorPosition: start, mouseButton: .left) else {
        return false
    }
    down.post(tap: .cghidEventTap)
    usleep(150_000)
    let steps = 12
    for index in 1...steps {
        let fraction = CGFloat(index) / CGFloat(steps)
        let point = CGPoint(
            x: start.x + (end.x - start.x) * fraction,
            y: start.y + (end.y - start.y) * fraction
        )
        if let move = CGEvent(mouseEventSource: nil, mouseType: .leftMouseDragged, mouseCursorPosition: point, mouseButton: .left) {
            move.post(tap: .cghidEventTap)
        }
        usleep(35_000)
    }
    guard let up = CGEvent(mouseEventSource: nil, mouseType: .leftMouseUp, mouseCursorPosition: end, mouseButton: .left) else {
        return false
    }
    up.post(tap: .cghidEventTap)
    return true
}

func dragTrackToFolder(
    window: AXUIElement,
    trackName: String,
    folderName: String,
    maxHeaders: Int,
    sourceOffsetX: Double,
    sourceOffsetY: Double,
    targetOffsetX: Double,
    targetOffsetY: Double,
    surface: String,
    diagnostics: inout [String: String]
) {
    let headers = surface == "track-list" ? trackListButtons(in: window) : trackHeaders(in: window, maxHeaders: maxHeaders)
    diagnostics["drag_surface"] = surface
    guard let source = headers.first(where: { $0.1 == trackName }) else {
        diagnostics["drag_status"] = "source_not_found"
        return
    }
    guard let target = headers.first(where: { $0.1 == folderName }) else {
        diagnostics["drag_status"] = "target_not_found"
        return
    }
    guard let sourceFrame = source.4, let targetFrame = target.4 else {
        diagnostics["drag_status"] = "missing_frame"
        return
    }
    let start = CGPoint(
        x: sourceFrame.minX + CGFloat(sourceOffsetX),
        y: sourceFrame.minY + sourceFrame.height * CGFloat(sourceOffsetY)
    )
    let end = CGPoint(
        x: targetFrame.minX + CGFloat(targetOffsetX),
        y: targetFrame.minY + targetFrame.height * CGFloat(targetOffsetY)
    )
    diagnostics["drag_source_point"] = "\(Int(start.x)),\(Int(start.y))"
    diagnostics["drag_target_point"] = "\(Int(end.x)),\(Int(end.y))"
    diagnostics["drag_source_frame"] = "\(Int(sourceFrame.minX)),\(Int(sourceFrame.minY)),\(Int(sourceFrame.width)),\(Int(sourceFrame.height))"
    diagnostics["drag_target_frame"] = "\(Int(targetFrame.minX)),\(Int(targetFrame.minY)),\(Int(targetFrame.width)),\(Int(targetFrame.height))"
    diagnostics["drag_status"] = postDrag(from: start, to: end) ? "posted" : "failed_to_post"
    Thread.sleep(forTimeInterval: 0.5)
}

func isoNow() -> String {
    let formatter = ISO8601DateFormatter()
    formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
    return formatter.string(from: Date())
}

let options = parseOptions()
var diagnostics: [String: String] = [:]

guard AXIsProcessTrusted() else {
    diagnostics["accessibility"] = "not_trusted"
    let result = DumpResult(
        label: options.label,
        capture_type: "swift_ax_track_headers",
        captured_at: isoNow(),
        source: "scripts/protools_ax_dump.swift",
        scope: DumpScope(coverage: "accessibility_denied", complete_template_crawl: false, object_column_seen: false, page_count: 0),
        observations: [],
        pan_applications: nil,
        output_applications: nil,
        output_track_menu_probe: nil,
        diagnostics: diagnostics
    )
    let data = try JSONEncoder().encode(result)
    FileHandle.standardOutput.write(data)
    FileHandle.standardOutput.write("\n".data(using: .utf8)!)
    exit(2)
}

guard let app = runningApplication(named: options.processName) else {
    fputs("Process not found: \(options.processName)\n", stderr)
    exit(1)
}

let appElement = AXUIElementCreateApplication(app.processIdentifier)
guard let window = findWindow(in: appElement, containing: options.windowName) else {
    fputs("Window not found: \(options.windowName)\n", stderr)
    exit(1)
}

activateApplication(app, window: window, diagnostics: &diagnostics)

if options.expandClosedFolders {
    let expanded = expandClosedFolders(in: window, diagnostics: &diagnostics)
    diagnostics["expanded_closed_folder_count"] = "\(expanded.count)"
    diagnostics["expanded_closed_folders"] = expanded.joined(separator: ",")
}

if let dragTrackName = options.dragTrackName, let dragTargetFolderName = options.dragTargetFolderName {
    dragTrackToFolder(
        window: window,
        trackName: dragTrackName,
        folderName: dragTargetFolderName,
        maxHeaders: options.maxHeaders,
        sourceOffsetX: options.dragSourceOffsetX,
        sourceOffsetY: options.dragSourceOffsetY,
        targetOffsetX: options.dragTargetOffsetX,
        targetOffsetY: options.dragTargetOffsetY,
        surface: options.dragSurface,
        diagnostics: &diagnostics
    )
}

let panApplications = options.panAssignments.isEmpty
    ? nil
    : applyPanAssignmentsAcrossMixPages(options.panAssignments, in: window, maxPages: options.panMaxPages, diagnostics: &diagnostics)

let outputApplications = options.outputAssignments.isEmpty
    ? nil
    : applyOutputAssignmentsAcrossEditPages(options.outputAssignments, in: window, appElement: appElement, maxPages: options.outputMaxPages, diagnostics: &diagnostics)

let outputTrackApplications = options.outputTrackAssignments.isEmpty
    ? nil
    : applyOutputTrackAssignmentsAcrossEditPages(options.outputTrackAssignments, in: window, appElement: appElement, maxPages: options.outputMaxPages, diagnostics: &diagnostics)

let outputTrackMenuProbe = options.outputTrackMenuProbeTrack == nil
    ? nil
    : probeOutputTrackMenuAcrossEditPages(trackName: options.outputTrackMenuProbeTrack!, in: window, appElement: appElement, maxPages: options.outputMaxPages, diagnostics: &diagnostics)
let outputTrackMenuTreeProbe = options.outputTrackMenuTreeProbeTrack == nil
    ? nil
    : probeOutputTrackMenuTreeAcrossEditPages(trackName: options.outputTrackMenuTreeProbeTrack!, in: window, appElement: appElement, maxPages: options.outputMaxPages, diagnostics: &diagnostics)

let combinedOutputApplications: [OutputApplication]? = {
    let combined = (outputApplications ?? []) + (outputTrackApplications ?? [])
    return combined.isEmpty ? nil : combined
}()

var observations: [TrackObservation] = []
var visitedHeaders = 0

for element in children(window) {
    if identifier(element) != "LHdr" {
        continue
    }
    visitedHeaders += 1
    if visitedHeaders > options.maxHeaders {
        diagnostics["max_headers_reached"] = "\(options.maxHeaders)"
        break
    }
    let rawName = axString(element, kAXTitleAttribute)
        ?? axString(element, kAXDescriptionAttribute)
        ?? axString(element, kAXValueAttribute)
        ?? ""
    guard let parsed = trackNameAndType(rawName) else {
        continue
    }
    let values = fields(from: element)
    observations.append(
        TrackObservation(
            track: parsed.0,
            ui_track_type: parsed.1,
            ui_folder_state: parsed.2,
            ui_main_input: values.0,
            ui_main_output_raw: values.1,
            ui_object_assignment_raw: values.2,
            ui_pan_values: panValues(from: element),
            object_classification: classify(output: values.1, object: values.2),
            ui_frame: frameObservation(axCGRect(element))
        )
    )
}

diagnostics["visited_headers"] = "\(visitedHeaders)"
diagnostics["window"] = axString(window, kAXTitleAttribute) ?? ""

let objectSeen = observations.contains { $0.ui_object_assignment_raw != nil }
let result = DumpResult(
    label: options.label,
    capture_type: "swift_ax_track_headers",
    captured_at: isoNow(),
    source: "scripts/protools_ax_dump.swift",
    scope: DumpScope(coverage: "single_ax_window_pass", complete_template_crawl: false, object_column_seen: objectSeen, page_count: 1),
    observations: observations,
    pan_applications: panApplications,
    output_applications: combinedOutputApplications,
    output_track_menu_probe: outputTrackMenuProbe,
    output_track_menu_tree_probe: outputTrackMenuTreeProbe,
    diagnostics: diagnostics
)

let encoder = JSONEncoder()
encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
let data = try encoder.encode(result)
FileHandle.standardOutput.write(data)
FileHandle.standardOutput.write("\n".data(using: .utf8)!)
