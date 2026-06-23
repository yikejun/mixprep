import SwiftUI
import AppKit
import ApplicationServices

@main
struct MixPrepApp: App {
    @StateObject private var runner = MixPrepRunner()

    var body: some Scene {
        WindowGroup {
            MixPrepView(runner: runner)
                .frame(minWidth: 980, minHeight: 680)
        }
        .windowStyle(.titleBar)
        .commands {
            CommandMenu("授权") {
                Button("打开授权向导") {
                    runner.showPermissionGuide = true
                    runner.refreshPermissions()
                }
                Button("请求辅助功能权限") {
                    runner.requestAccessibilityPermission()
                }
                Button("触发自动化授权") {
                    runner.requestAutomationPermissionProbe()
                }
                Divider()
                Button("打开辅助功能设置") {
                    runner.openAccessibilitySettings()
                }
                Button("打开自动化设置") {
                    runner.openAutomationSettings()
                }
                Button("重新检查授权") {
                    runner.refreshPermissions()
                }
            }
        }
    }
}

struct MixPrepView: View {
    @ObservedObject var runner: MixPrepRunner

    var body: some View {
        HStack(spacing: 0) {
            sidebar
                .frame(width: 360)
                .background(Theme.sidebar)
            Divider()
            detail
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .background(Theme.canvas)
        }
        .foregroundStyle(Theme.ink)
        .onAppear {
            runner.refreshPermissions()
            runner.presentPermissionGuideOnFirstLaunch()
            runner.refreshHealth()
        }
        .sheet(isPresented: $runner.showPermissionGuide) {
            PermissionGuideView(
                state: runner.permissionState,
                requestAccessibility: { runner.requestAccessibilityPermission() },
                requestAutomation: { runner.requestAutomationPermissionProbe() },
                openAccessibility: { runner.openAccessibilitySettings() },
                openAutomation: { runner.openAutomationSettings() },
                recheck: { runner.refreshPermissions() },
                close: { runner.closePermissionGuide() }
            )
            .frame(width: 560)
        }
    }

    private var sidebar: some View {
        VStack(alignment: .leading, spacing: 18) {
            BrandHeader(healthText: runner.healthText, healthOK: runner.healthOK)

            Panel(title: "模板") {
                Picker("", selection: $runner.preset) {
                    ForEach(MixPreset.allCases, id: \.self) { preset in
                        Text(preset.title).tag(preset)
                    }
                }
                .pickerStyle(.menu)
                Text(runner.presetHint)
                    .font(.caption)
                    .foregroundStyle(Theme.muted)
                    .fixedSize(horizontal: false, vertical: true)
                if runner.preset == .custom {
                    CustomTemplateWarningBanner()
                }
            }

            Panel(title: "素材") {
                pathField(title: "分轨文件夹", value: $runner.audioDirectory, symbol: "waveform")
                pathField(title: "工作目录", value: $runner.workDirectory, symbol: "folder.badge.gearshape")
            }

            Panel(title: "处理方式") {
                HStack(spacing: 12) {
                    VStack(alignment: .leading, spacing: 6) {
                        Text("识别模式")
                            .font(.caption)
                            .foregroundStyle(Theme.muted)
                        Picker("", selection: $runner.analysisMode) {
                            Text("快速").tag("fast")
                            Text("完整").tag("full")
                        }
                        .pickerStyle(.menu)
                    }
                    VStack(alignment: .leading, spacing: 8) {
                        Text("超时")
                            .font(.caption)
                            .foregroundStyle(Theme.muted)
                        Stepper("\(runner.timeoutSeconds) 秒", value: $runner.timeoutSeconds, in: 10...300, step: 5)
                    }
                }
                VStack(alignment: .leading, spacing: 6) {
                    Text("音频导入")
                        .font(.caption)
                        .foregroundStyle(Theme.muted)
                    Picker("", selection: $runner.audioMediaMode) {
                        ForEach(AudioMediaMode.allCases, id: \.self) { mode in
                            Text(mode.title).tag(mode)
                        }
                    }
                    .pickerStyle(.segmented)
                }

                VStack(alignment: .leading, spacing: 9) {
                    Toggle("允许默认路由", isOn: $runner.allowDefaultRouting)
                    Toggle("去除无声片段", isOn: $runner.stripSilence)
                    Toggle("应用声像", isOn: $runner.applyPan)
                }
                .toggleStyle(.checkbox)
            }

            HStack(spacing: 10) {
                Button {
                    runner.runPrecheck()
                } label: {
                    Label("生成 Plan", systemImage: "list.bullet.clipboard")
                        .frame(maxWidth: .infinity)
                }
                .controlSize(.large)
                .disabled(runner.isRunning)

                Button {
                    runner.applyReviewedPlan()
                } label: {
                    Label("确认导入", systemImage: "play.fill")
                        .frame(maxWidth: .infinity)
                }
                .controlSize(.large)
                .buttonStyle(.borderedProminent)
                .tint(Theme.accent)
                .disabled(runner.isRunning || runner.planRows.isEmpty || runner.planHasBlockingIssues)
                .help(runner.planRows.isEmpty ? "先生成并确认 Plan" : runner.planValidationSummary)
            }

            HStack(spacing: 10) {
                Button {
                    runner.stopCurrentProcess()
                } label: {
                    Label("终止", systemImage: "stop.fill")
                        .frame(maxWidth: .infinity)
                }
                .disabled(!runner.isRunning)

                Button {
                    runner.restartLastProcess()
                } label: {
                    Label("重启", systemImage: "arrow.clockwise.circle")
                        .frame(maxWidth: .infinity)
                }
                .disabled(runner.isRunning || runner.lastAction == nil)
            }

            Button {
                runner.refreshHealth()
            } label: {
                Label("重新检查 Pro Tools", systemImage: "arrow.clockwise")
            }
            .buttonStyle(.plain)
            .foregroundStyle(Theme.accent)
            .disabled(runner.isRunning)

            Spacer()
        }
        .padding(22)
    }

    private var detail: some View {
        ScrollView {
        VStack(alignment: .leading, spacing: 18) {
            HStack(alignment: .center) {
                VStack(alignment: .leading, spacing: 5) {
                    Text("导入工作台")
                        .font(.system(size: 27, weight: .semibold))
                    Text(runner.statusLine)
                        .foregroundStyle(Theme.muted)
                }
                Spacer()
                if runner.isRunning {
                    ProgressView()
                        .controlSize(.small)
                }
            }

            if runner.showImportWarning {
                WarningBanner()
            }

            HStack(spacing: 12) {
                metric(title: "状态", value: runner.summaryStatus, symbol: "bolt.horizontal")
                metric(title: "Plan", value: runner.planCountText, symbol: "doc.text.magnifyingglass")
                metric(title: "默认路由", value: runner.defaultRouteText, symbol: "point.3.connected.trianglepath.dotted")
                metric(title: "工程格式", value: runner.sessionFormatText, symbol: "metronome")
            }

            HStack(alignment: .top, spacing: 16) {
                VStack(alignment: .leading, spacing: 10) {
                    sectionTitle(runner.planRows.isEmpty ? "日志" : "Plan 确认")
                    if runner.planRows.isEmpty {
                        LogView(text: $runner.outputText)
                            .frame(minHeight: 360)
                    } else {
                        PlanReviewView(rows: $runner.planRows, choices: runner.planChoices)
                            .frame(minHeight: 420)
                    }
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)

                VStack(alignment: .leading, spacing: 12) {
                    sectionTitle("流程")
                    Text(runner.progressDetailText)
                        .font(.caption)
                        .foregroundStyle(Theme.muted)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(.bottom, 2)
                    WorkflowStep(title: "读取模板", subtitle: "轨道、路由、文件夹", state: runner.stepState(0), progress: runner.stepProgress(0))
                    WorkflowStep(title: "识别分轨", subtitle: "分类、改名、颜色", state: runner.stepState(1), progress: runner.stepProgress(1))
                    WorkflowStep(title: "生成计划", subtitle: "匹配轨道与路由", state: runner.stepState(2), progress: runner.stepProgress(2))
                    WorkflowStep(title: "写入工程", subtitle: "导入、pan、去静音", state: runner.stepState(3), progress: runner.stepProgress(3))

                    if !runner.planRows.isEmpty {
                        Divider()
                        sectionTitle("当前 Plan")
                        Text(runner.planValidationSummary)
                            .font(.caption)
                            .foregroundStyle(runner.planHasBlockingIssues ? .red : Theme.muted)
                            .fixedSize(horizontal: false, vertical: true)
                        Button {
                            runner.clearPlan()
                        } label: {
                            Label("回到日志", systemImage: "text.alignleft")
                        }
                        .buttonStyle(.plain)
                        .foregroundStyle(Theme.accent)
                    }

                    if !runner.artifactLines.isEmpty {
                        Divider()
                        sectionTitle("报告")
                        ForEach(runner.artifactLines, id: \.self) { line in
                            Text(line)
                                .font(.caption)
                                .foregroundStyle(Theme.muted)
                                .textSelection(.enabled)
                                .lineLimit(3)
                        }
                    }
                    Button {
                        runner.exportFeedbackLog()
                    } label: {
                        Label("导出反馈日志", systemImage: "square.and.arrow.up")
                    }
                    .buttonStyle(.plain)
                    .foregroundStyle(Theme.accent)
                    .disabled(runner.isRunning)
                    Spacer()
                }
                .frame(width: 310)
            }
        }
        .padding(24)
        }
    }

    private func pathField(title: String, value: Binding<String>, symbol: String) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title)
                .font(.caption)
                .foregroundStyle(Theme.muted)
            HStack(spacing: 8) {
                Image(systemName: symbol)
                    .foregroundStyle(Theme.accent)
                    .frame(width: 18)
                TextField(title, text: value)
                    .textFieldStyle(.roundedBorder)
                Button {
                    choosePath(value: value)
                } label: {
                    Image(systemName: "folder")
                }
                .help("选择\(title)")
            }
        }
    }

    private func choosePath(value: Binding<String>) {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.allowsMultipleSelection = false
        if panel.runModal() == .OK, let url = panel.url {
            value.wrappedValue = url.path
        }
    }

    private func metric(title: String, value: String, symbol: String) -> some View {
        HStack(spacing: 10) {
            Image(systemName: symbol)
                .font(.system(size: 17, weight: .medium))
                .foregroundStyle(Theme.accent)
                .frame(width: 24)
            VStack(alignment: .leading, spacing: 3) {
                Text(title)
                    .font(.caption)
                    .foregroundStyle(Theme.muted)
                Text(value)
                    .font(.body.weight(.semibold))
                    .lineLimit(1)
                    .minimumScaleFactor(0.7)
            }
            Spacer(minLength: 0)
        }
        .padding(12)
        .background(Theme.surface)
        .clipShape(RoundedRectangle(cornerRadius: 8))
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(Theme.line, lineWidth: 1))
    }

    private func sectionTitle(_ value: String) -> some View {
        Text(value)
            .font(.subheadline.weight(.semibold))
            .foregroundStyle(Theme.ink)
    }
}

struct BrandHeader: View {
    let healthText: String
    let healthOK: Bool

    var body: some View {
        HStack(spacing: 12) {
            LogoMark()
                .frame(width: 52, height: 52)
            VStack(alignment: .leading, spacing: 4) {
                Text("MixPrep")
                    .font(.system(size: 24, weight: .semibold))
                Text("Pro Tools Session Prep")
                    .font(.caption)
                    .foregroundStyle(Theme.muted)
            }
            Spacer()
        }
        .overlay(alignment: .bottomTrailing) {
            Text(healthText)
                .font(.caption2.weight(.semibold))
                .foregroundStyle(healthOK ? Theme.green : Theme.amber)
                .padding(.horizontal, 8)
                .padding(.vertical, 4)
                .background((healthOK ? Theme.green : Theme.amber).opacity(0.12))
                .clipShape(Capsule())
        }
    }
}

struct LogoMark: View {
    var body: some View {
        ZStack {
            RoundedRectangle(cornerRadius: 14)
                .fill(LinearGradient(colors: [Theme.logoTop, Theme.logoBottom], startPoint: .topLeading, endPoint: .bottomTrailing))
            Path { path in
                path.move(to: CGPoint(x: 11, y: 33))
                path.addCurve(to: CGPoint(x: 20, y: 22), control1: CGPoint(x: 14, y: 33), control2: CGPoint(x: 15, y: 22))
                path.addCurve(to: CGPoint(x: 29, y: 33), control1: CGPoint(x: 24, y: 22), control2: CGPoint(x: 24, y: 33))
                path.addCurve(to: CGPoint(x: 41, y: 17), control1: CGPoint(x: 35, y: 33), control2: CGPoint(x: 34, y: 17))
            }
            .stroke(Theme.cyan, style: StrokeStyle(lineWidth: 4, lineCap: .round, lineJoin: .round))
            Text("M")
                .font(.system(size: 23, weight: .black, design: .rounded))
                .foregroundStyle(.white.opacity(0.9))
                .offset(x: -1, y: 1)
            Image(systemName: "arrow.right")
                .font(.system(size: 13, weight: .bold))
                .foregroundStyle(Theme.softBlue)
                .offset(x: 14, y: -7)
        }
        .shadow(color: Theme.accent.opacity(0.24), radius: 12, x: 0, y: 5)
    }
}

struct Panel<Content: View>: View {
    let title: String
    @ViewBuilder let content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(title)
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(Theme.ink)
            content
        }
        .padding(14)
        .background(Theme.surface)
        .clipShape(RoundedRectangle(cornerRadius: 8))
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(Theme.line, lineWidth: 1))
    }
}

struct LogView: View {
    @Binding var text: String

    var body: some View {
        TextEditor(text: $text)
            .font(.system(.body, design: .monospaced))
            .scrollContentBackground(.hidden)
            .background(Theme.console)
            .foregroundStyle(Theme.consoleText)
            .clipShape(RoundedRectangle(cornerRadius: 8))
            .overlay(RoundedRectangle(cornerRadius: 8).stroke(Theme.line, lineWidth: 1))
    }
}

struct PlanReviewView: View {
    @Binding var rows: [PlanRow]
    let choices: PlanChoices

    private var validation: PlanValidationResult {
        validatePlanRows(rows, choices: choices)
    }

    var body: some View {
        VStack(spacing: 0) {
            if !validation.issues.isEmpty {
                PlanValidationBanner(result: validation)
                    .padding(10)
                    .padding(.bottom, -2)
            }
            ScrollView(.horizontal) {
                VStack(spacing: 0) {
                    HStack(spacing: 12) {
                        Text("启用")
                            .frame(width: 44, alignment: .leading)
                        Text("音频")
                            .frame(width: 260, alignment: .leading)
                        Text("目标轨")
                            .frame(width: 170, alignment: .leading)
                        Text("文件夹")
                            .frame(width: 150, alignment: .leading)
                        Text("路由")
                            .frame(width: 170, alignment: .leading)
                    }
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(Theme.muted)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 8)

                    ScrollView {
                        LazyVStack(spacing: 7) {
                            ForEach($rows) { $row in
                                PlanRowEditor(
                                    row: $row,
                                    choices: choices,
                                    issues: validation.issuesByRow[row.index] ?? []
                                )
                            }
                        }
                        .padding(8)
                    }
                }
                .frame(minWidth: 850)
            }
        }
        .background(Theme.surface)
        .clipShape(RoundedRectangle(cornerRadius: 8))
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(Theme.line, lineWidth: 1))
    }
}

struct PlanRowEditor: View {
    @Binding var row: PlanRow
    let choices: PlanChoices
    let issues: [PlanValidationIssue]

    var body: some View {
        VStack(alignment: .leading, spacing: 7) {
            HStack(spacing: 12) {
                Toggle("", isOn: $row.include)
                    .labelsHidden()
                    .frame(width: 44, alignment: .leading)
                VStack(alignment: .leading, spacing: 2) {
                    Text(row.sourceName)
                        .font(.caption.weight(.medium))
                        .lineLimit(1)
                    Text(row.roleText)
                        .font(.caption2)
                        .foregroundStyle(Theme.muted)
                        .lineLimit(1)
                }
                .frame(width: 260, alignment: .leading)
                menuField("目标轨", selection: trackSelection, options: choices.trackNames, width: 170)
                menuField("文件夹", selection: $row.folderName, options: choices.folderNames, width: 150)
                menuField("路由", selection: $row.routeName, options: choices.routeNames, width: 170)
            }
            if !issues.isEmpty {
                Text(issues.map(\.message).joined(separator: "；"))
                    .font(.caption2)
                    .foregroundStyle(issues.contains { $0.severity == .error } ? .red : .orange)
                    .lineLimit(2)
            }
        }
        .padding(9)
        .background(rowBackground)
        .clipShape(RoundedRectangle(cornerRadius: 8))
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(rowBorder, lineWidth: issues.isEmpty ? 0 : 1))
    }

    private var rowBackground: Color {
        if !row.include { return Theme.rowMuted }
        if issues.contains(where: { $0.severity == .error }) {
            return Color.red.opacity(0.10)
        }
        if !issues.isEmpty {
            return Color.orange.opacity(0.10)
        }
        return Theme.rowSurface
    }

    private var rowBorder: Color {
        if issues.contains(where: { $0.severity == .error }) {
            return Color.red.opacity(0.55)
        }
        if !issues.isEmpty {
            return Color.orange.opacity(0.55)
        }
        return .clear
    }

    private var trackSelection: Binding<String> {
        Binding(
            get: { row.trackName },
            set: { newValue in
                row.trackName = newValue
                if let defaults = choices.defaultsByTrackName[newValue] {
                    if !defaults.folderName.isEmpty {
                        row.folderName = defaults.folderName
                    }
                    if !defaults.routeName.isEmpty {
                        row.routeName = defaults.routeName
                    }
                }
            }
        )
    }

    private func menuField(_ title: String, selection: Binding<String>, options: [String], width: CGFloat) -> some View {
        Menu {
            ForEach(menuOptions(current: selection.wrappedValue, options: options), id: \.self) { option in
                Button(option) {
                    selection.wrappedValue = option
                }
            }
        } label: {
            Text(selection.wrappedValue.isEmpty ? "未设置" : selection.wrappedValue)
                .lineLimit(1)
                .truncationMode(.middle)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
        .help(selection.wrappedValue.isEmpty ? "\(title)未设置" : selection.wrappedValue)
        .frame(width: width)
    }

    private func menuOptions(current: String, options: [String]) -> [String] {
        let cleaned = current.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cleaned.isEmpty, !options.contains(cleaned) else { return options }
        return [cleaned] + options
    }
}

struct PlanValidationBanner: View {
    let result: PlanValidationResult

    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: result.hasBlockingIssues ? "exclamationmark.triangle.fill" : "info.circle.fill")
                .foregroundStyle(result.hasBlockingIssues ? .red : .orange)
            VStack(alignment: .leading, spacing: 4) {
                Text(result.summaryText)
                    .font(.caption.weight(.semibold))
                Text(result.detailText)
                    .font(.caption2)
                    .foregroundStyle(Theme.muted)
                    .lineLimit(3)
            }
            Spacer()
        }
        .padding(10)
        .background((result.hasBlockingIssues ? Color.red : Color.orange).opacity(0.10))
        .clipShape(RoundedRectangle(cornerRadius: 8))
    }
}

enum PlanIssueSeverity {
    case warning
    case error
}

struct PlanValidationIssue: Identifiable {
    let id = UUID()
    let rowIndex: Int?
    let severity: PlanIssueSeverity
    let message: String
}

struct PlanValidationResult {
    var issues: [PlanValidationIssue] = []

    var issuesByRow: [Int: [PlanValidationIssue]] {
        Dictionary(grouping: issues.compactMap { issue -> PlanValidationIssue? in
            issue.rowIndex == nil ? nil : issue
        }, by: { $0.rowIndex ?? -1 })
    }

    var hasBlockingIssues: Bool {
        issues.contains { $0.severity == .error }
    }

    var errorCount: Int {
        issues.filter { $0.severity == .error }.count
    }

    var warningCount: Int {
        issues.filter { $0.severity == .warning }.count
    }

    var summaryText: String {
        if issues.isEmpty {
            return "Plan 校验通过，可以确认导入。"
        }
        if hasBlockingIssues {
            return "发现 \(errorCount) 个必须修正的问题，已暂时禁止导入。"
        }
        return "发现 \(warningCount) 个需要确认的风险，仍可导入。"
    }

    var detailText: String {
        if issues.isEmpty {
            return "导入前仍建议快速检查目标轨、文件夹和路由。"
        }
        return issues.prefix(3).map(\.message).joined(separator: "；")
    }
}

func validatePlanRows(_ rows: [PlanRow], choices: PlanChoices) -> PlanValidationResult {
    var issues: [PlanValidationIssue] = []
    let includedRows = rows.filter(\.include)
    let routeNames = Set(choices.routeNames.map(normalizePlanToken))
    let folderNames = Set(choices.folderNames.map(normalizePlanToken))
    let nonImportTrackNames = Set(choices.nonImportTrackNames.map(normalizePlanToken))

    for row in includedRows {
        let track = row.trackName.trimmingCharacters(in: .whitespacesAndNewlines)
        let folder = row.folderName.trimmingCharacters(in: .whitespacesAndNewlines)
        let route = row.routeName.trimmingCharacters(in: .whitespacesAndNewlines)
        let role = normalizePlanToken(row.roleText)
        let source = normalizePlanToken(row.sourceName)

        if track.isEmpty {
            issues.append(.init(rowIndex: row.index, severity: .error, message: "目标轨为空"))
        } else if nonImportTrackNames.contains(normalizePlanToken(track)) {
            issues.append(.init(rowIndex: row.index, severity: .error, message: "目标轨是文件夹或 Aux，不能直接导入音频"))
        }
        if route.isEmpty {
            issues.append(.init(rowIndex: row.index, severity: .error, message: "路由为空"))
        }
        if folder.isEmpty {
            issues.append(.init(rowIndex: row.index, severity: .warning, message: "文件夹为空"))
        } else if !folderNames.contains(normalizePlanToken(folder)) && choices.existingTrackNames.contains(track) {
            issues.append(.init(rowIndex: row.index, severity: .warning, message: "复用已有轨道但文件夹不是模板中的可选项"))
        }
        if !route.isEmpty && !routeNames.contains(normalizePlanToken(route)) {
            issues.append(.init(rowIndex: row.index, severity: .warning, message: "路由不在当前模板可选列表中"))
        }
        if row.planWarnings.contains("target_track_has_no_captured_output") {
            issues.append(.init(rowIndex: row.index, severity: .warning, message: "模板没有读到这条目标轨的实际输出"))
        }
        if row.planWarnings.contains("receiver_has_no_captured_output") || row.planWarnings.contains("no_receiver_candidate_found") {
            issues.append(.init(rowIndex: row.index, severity: .warning, message: "路由来自兜底推断，请重点确认"))
        }
        if role == "unknown" && (source.contains("bv") || source.contains("bgv")) {
            issues.append(.init(rowIndex: row.index, severity: .warning, message: "文件名像 BV/BGV，但识别结果仍是 unknown"))
        }
        if (role.contains("backing") || source.contains("bv") || source.contains("bgv"))
            && (normalizePlanToken(folder).hasPrefix("lv") || normalizePlanToken(route).hasPrefix("lv")) {
            issues.append(.init(rowIndex: row.index, severity: .error, message: "BV/BGV 不应进入 LV 路由或文件夹"))
        }
        if (source.contains("hh") || source.contains("hihat") || source.contains("hat"))
            && (normalizePlanToken(track).contains("ftom") || normalizePlanToken(track) == "t3") {
            issues.append(.init(rowIndex: row.index, severity: .error, message: "HH/HiHat 疑似被分配到 Tom"))
        }
        if (source.contains("ftom") || source.contains("floortom"))
            && (normalizePlanToken(track).contains("hh") || normalizePlanToken(track).contains("hat")) {
            issues.append(.init(rowIndex: row.index, severity: .error, message: "FTom 疑似被分配到 HH"))
        }
        if role.contains("percussion") && normalizePlanToken(route).contains("orch") {
            issues.append(.init(rowIndex: row.index, severity: .warning, message: "Percussion 进入 Orch，请确认是否应进 Perc"))
        }
    }

    let existingTrackRows = Dictionary(grouping: includedRows) { row in
        let trackName = row.trackName.trimmingCharacters(in: .whitespacesAndNewlines)
        return choices.existingTrackNames.contains(trackName) ? trackName : ""
    }
    for (trackName, duplicates) in existingTrackRows where !trackName.isEmpty && duplicates.count > 1 {
        for row in duplicates {
            issues.append(.init(rowIndex: row.index, severity: .error, message: "已有目标轨“\(trackName)”被多条音频占用"))
        }
    }

    let defaultRouteRows = includedRows.filter { row in
        let route = normalizePlanToken(row.routeName)
        let folder = normalizePlanToken(row.folderName)
        return route == "other" || folder == "other" || route == "ins" || route == "bed"
    }
    if includedRows.count >= 8 {
        let ratio = Double(defaultRouteRows.count) / Double(includedRows.count)
        if ratio >= 0.45 {
            issues.append(
                .init(
                    rowIndex: nil,
                    severity: .warning,
                    message: "默认/兜底路由比例较高：\(defaultRouteRows.count)/\(includedRows.count)，建议先筛查"
                )
            )
        }
    }

    return PlanValidationResult(issues: issues)
}

private func normalizePlanToken(_ value: String) -> String {
    value
        .lowercased()
        .components(separatedBy: CharacterSet.alphanumerics.inverted)
        .joined()
}

struct WarningBanner: View {
    var body: some View {
        HStack(spacing: 10) {
            Image(systemName: "hand.raised.fill")
                .foregroundStyle(Theme.amber)
            Text("正在写入 Pro Tools。请尽量不要触碰键盘、鼠标或切换窗口，直到导入完成。")
                .font(.subheadline.weight(.medium))
            Spacer()
        }
        .padding(12)
        .background(Theme.amber.opacity(0.13))
        .clipShape(RoundedRectangle(cornerRadius: 8))
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(Theme.amber.opacity(0.35), lineWidth: 1))
    }
}

struct CustomTemplateWarningBanner: View {
    var body: some View {
        HStack(alignment: .top, spacing: 9) {
            Image(systemName: "folder.badge.questionmark")
                .foregroundStyle(Theme.amber)
                .frame(width: 18)
            Text("自定义模板请避免空文件夹或空 Routing Folder。每个普通文件夹 / Routing Folder 里至少放一条音频轨，否则 MixPrep 可能无法完整理解文件夹和路由逻辑。")
                .font(.caption.weight(.medium))
                .foregroundStyle(Theme.ink)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(10)
        .background(Theme.amber.opacity(0.11))
        .clipShape(RoundedRectangle(cornerRadius: 8))
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(Theme.amber.opacity(0.28), lineWidth: 1))
    }
}

struct PermissionWarningBanner: View {
    let state: AppPermissionState

    var body: some View {
        HStack(spacing: 10) {
            Image(systemName: "lock.shield")
                .foregroundStyle(Theme.amber)
            Text(state.summaryText)
                .font(.subheadline.weight(.medium))
                .fixedSize(horizontal: false, vertical: true)
            Spacer()
        }
        .padding(12)
        .background(Theme.amber.opacity(0.13))
        .clipShape(RoundedRectangle(cornerRadius: 8))
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(Theme.amber.opacity(0.35), lineWidth: 1))
    }
}

struct PermissionGuideView: View {
    let state: AppPermissionState
    let requestAccessibility: () -> Void
    let requestAutomation: () -> Void
    let openAccessibility: () -> Void
    let openAutomation: () -> Void
    let recheck: () -> Void
    let close: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            HStack(spacing: 12) {
                LogoMark()
                    .frame(width: 44, height: 44)
                VStack(alignment: .leading, spacing: 3) {
                    Text("MixPrep 授权向导")
                        .font(.title3.weight(.semibold))
                    Text("首次使用前完成这些授权，导入时就不会中途卡住。")
                        .font(.caption)
                        .foregroundStyle(Theme.muted)
                }
                Spacer()
            }

            VStack(alignment: .leading, spacing: 12) {
                permissionRow(
                    title: "辅助功能",
                    subtitle: "在系统设置 > 隐私与安全性 > 辅助功能中允许 MixPrep，用来操作 Pro Tools 窗口、读取按钮和执行点击。",
                    ok: state.accessibilityTrusted
                )
                permissionRow(
                    title: "自动化：System Events",
                    subtitle: "允许 MixPrep 使用 macOS 自动化打开菜单、文件框和系统控件。",
                    ok: state.systemEventsAutomationOK
                )
                permissionRow(
                    title: "自动化：Pro Tools",
                    subtitle: "允许 MixPrep 向 Pro Tools 发送模板导入等控制指令。",
                    ok: state.proToolsAutomationOK
                )
            }
            .padding(14)
            .background(Theme.surface)
            .clipShape(RoundedRectangle(cornerRadius: 8))
            .overlay(RoundedRectangle(cornerRadius: 8).stroke(Theme.line, lineWidth: 1))

            if !state.message.isEmpty {
                VStack(alignment: .leading, spacing: 4) {
                    Text(state.message)
                    Text("如果已经给 MixPrep 打开了辅助功能但这里仍未通过，请先退出 MixPrep，再重新打开。仍不行时，把系统设置里的旧 MixPrep 条目删除后，点“辅助功能设置”重新添加当前 app。")
                }
                .font(.caption)
                .foregroundStyle(Theme.muted)
                .fixedSize(horizontal: false, vertical: true)
            }

            HStack(spacing: 10) {
                Button {
                    requestAccessibility()
                } label: {
                    Label("请求辅助功能", systemImage: "figure.wave")
                }
                .buttonStyle(.plain)
                .foregroundStyle(Theme.accent)

                Button {
                    requestAutomation()
                } label: {
                    Label("触发自动化授权", systemImage: "bolt.badge.checkmark")
                }
                .buttonStyle(.plain)
                .foregroundStyle(Theme.accent)
            }

            HStack(spacing: 10) {
                Button("辅助功能设置", action: openAccessibility)
                    .buttonStyle(.plain)
                    .foregroundStyle(Theme.muted)
                Button("自动化设置", action: openAutomation)
                    .buttonStyle(.plain)
                    .foregroundStyle(Theme.muted)
                Button("重查", action: recheck)
                    .buttonStyle(.plain)
                    .foregroundStyle(Theme.muted)
            }
            .font(.caption)

            HStack {
                Spacer()
                Button("稍后") {
                    close()
                }
                Button(state.ready ? "完成" : "我已授权，重查") {
                    if state.ready {
                        close()
                    } else {
                        recheck()
                    }
                }
                .buttonStyle(.borderedProminent)
                .tint(Theme.accent)
            }
        }
        .padding(22)
        .background(Theme.canvas)
    }

    private func permissionRow(title: String, subtitle: String, ok: Bool) -> some View {
        HStack(alignment: .top, spacing: 9) {
            Image(systemName: ok ? "checkmark.circle.fill" : "exclamationmark.circle.fill")
                .foregroundStyle(ok ? Theme.green : Theme.amber)
                .frame(width: 18)
            VStack(alignment: .leading, spacing: 2) {
                Text(title)
                    .font(.caption.weight(.semibold))
                Text(subtitle)
                    .font(.caption2)
                    .foregroundStyle(Theme.muted)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Spacer(minLength: 0)
        }
    }
}

enum WorkflowStepState {
    case idle
    case active
    case done
}

struct WorkflowStep: View {
    let title: String
    let subtitle: String
    let state: WorkflowStepState
    let progress: Double

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .top, spacing: 10) {
                Image(systemName: iconName)
                    .foregroundStyle(iconColor)
                    .frame(width: 20)
                VStack(alignment: .leading, spacing: 3) {
                    Text(title)
                        .font(.subheadline.weight(.medium))
                    Text(subtitle)
                        .font(.caption)
                        .foregroundStyle(Theme.muted)
                }
                Spacer()
                Text("\(Int(progress * 100))%")
                    .font(.caption2.monospacedDigit())
                    .foregroundStyle(Theme.muted)
            }
            ProgressView(value: progress)
                .tint(state == .done ? Theme.green : Theme.accent)
        }
        .padding(10)
        .background(state == .active ? Theme.accent.opacity(0.10) : Theme.surface)
        .clipShape(RoundedRectangle(cornerRadius: 8))
    }

    private var iconName: String {
        switch state {
        case .idle: return "circle"
        case .active: return "circle.dotted"
        case .done: return "checkmark.circle.fill"
        }
    }

    private var iconColor: Color {
        switch state {
        case .idle: return Theme.muted
        case .active: return Theme.accent
        case .done: return Theme.green
        }
    }
}

enum Theme {
    static let ink = adaptive(light: NSColor(red: 0.05, green: 0.13, blue: 0.22, alpha: 1), dark: NSColor(red: 0.90, green: 0.96, blue: 1.00, alpha: 1))
    static let muted = adaptive(light: NSColor(red: 0.33, green: 0.43, blue: 0.53, alpha: 1), dark: NSColor(red: 0.60, green: 0.70, blue: 0.80, alpha: 1))
    static let canvas = adaptive(light: NSColor(red: 0.92, green: 0.96, blue: 0.99, alpha: 1), dark: NSColor(red: 0.04, green: 0.09, blue: 0.15, alpha: 1))
    static let sidebar = adaptive(light: NSColor(red: 0.88, green: 0.94, blue: 0.98, alpha: 1), dark: NSColor(red: 0.05, green: 0.12, blue: 0.20, alpha: 1))
    static let surface = adaptive(light: NSColor(red: 0.98, green: 1.00, blue: 1.00, alpha: 1), dark: NSColor(red: 0.08, green: 0.16, blue: 0.25, alpha: 1))
    static let rowSurface = adaptive(light: NSColor(red: 0.94, green: 0.98, blue: 1.00, alpha: 1), dark: NSColor(red: 0.09, green: 0.19, blue: 0.30, alpha: 1))
    static let rowMuted = adaptive(light: NSColor(red: 0.89, green: 0.92, blue: 0.95, alpha: 1), dark: NSColor(red: 0.07, green: 0.12, blue: 0.18, alpha: 1))
    static let line = adaptive(light: NSColor(red: 0.74, green: 0.84, blue: 0.91, alpha: 1), dark: NSColor(red: 0.16, green: 0.28, blue: 0.39, alpha: 1))
    static let console = adaptive(light: NSColor(red: 0.05, green: 0.10, blue: 0.16, alpha: 1), dark: NSColor(red: 0.02, green: 0.05, blue: 0.09, alpha: 1))
    static let consoleText = Color(red: 0.82, green: 0.93, blue: 1.00)
    static let accent = Color(red: 0.05, green: 0.50, blue: 0.88)
    static let softBlue = Color(red: 0.46, green: 0.78, blue: 1.00)
    static let cyan = Color(red: 0.20, green: 0.78, blue: 0.95)
    static let logoTop = Color(red: 0.04, green: 0.17, blue: 0.32)
    static let logoBottom = Color(red: 0.04, green: 0.38, blue: 0.68)
    static let amber = Color(red: 0.91, green: 0.58, blue: 0.17)
    static let green = Color(red: 0.16, green: 0.64, blue: 0.42)

    private static func adaptive(light: NSColor, dark: NSColor) -> Color {
        let color = NSColor(name: nil) { appearance in
            appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua ? dark : light
        }
        return Color(nsColor: color)
    }
}

enum MixPreset: String, CaseIterable {
    case pop
    case classical
    case atmos
    case custom

    var title: String {
        switch self {
        case .pop: return "Pop"
        case .classical: return "Classical"
        case .atmos: return "Atmos"
        case .custom: return "自定义模板"
        }
    }

    var classificationPreset: String {
        switch self {
        case .custom: return "pop"
        default: return rawValue
        }
    }

    var importsBundledTemplate: Bool {
        self != .custom
    }
}

enum AudioMediaMode: String, CaseIterable {
    case copy
    case add

    var title: String {
        switch self {
        case .copy: return "Copy"
        case .add: return "Add"
        }
    }
}

struct PlanRow: Identifiable {
    let id = UUID()
    let index: Int
    var include: Bool
    let sourceName: String
    let roleText: String
    let planWarnings: [String]
    var trackName: String
    var folderName: String
    var routeName: String
    let originalAction: String
    let originalTrackName: String
    let originalFolderName: String
    let originalRouteName: String
}

struct PlanChoices {
    var trackNames: [String] = []
    var folderNames: [String] = []
    var routeNames: [String] = []
    var existingTrackNames = Set<String>()
    var nonImportTrackNames = Set<String>()
    var defaultsByTrackName: [String: PlanDefaults] = [:]
}

struct PlanDefaults {
    var folderName: String = ""
    var routeName: String = ""
}

struct OrderedStrings {
    private var seen = Set<String>()
    private(set) var values: [String] = []

    mutating func append(_ value: String) {
        let cleaned = value.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cleaned.isEmpty, !seen.contains(cleaned) else { return }
        seen.insert(cleaned)
        values.append(cleaned)
    }
}

struct AppPermissionState {
    var accessibilityTrusted = false
    var systemEventsAutomationOK = false
    var proToolsAutomationOK = false
    var message = "首次使用请先完成授权。"

    var ready: Bool {
        accessibilityTrusted && systemEventsAutomationOK && proToolsAutomationOK
    }

    var summaryText: String {
        if ready { return "授权已完成，可以运行导入流程。" }
        return "需要先完成辅助功能与自动化授权，才能安全控制 Pro Tools。"
    }
}

@MainActor
final class MixPrepRunner: ObservableObject {
    @Published var preset: MixPreset = .pop {
        didSet {
            if oldValue != preset {
                importedTemplatePreset = nil
                importedTemplateArtifactURL = nil
            }
        }
    }
    @Published var audioDirectory = ""
    @Published var workDirectory = "testing/app_workflow"
    @Published var analysisMode = "fast"
    @Published var timeoutSeconds = 60
    @Published var allowDefaultRouting = false
    @Published var stripSilence = true
    @Published var applyPan = true
    @Published var audioMediaMode: AudioMediaMode = .add
    @Published var outputText = "等待操作..."
    @Published var progressDetailText = "等待开始。"
    @Published var healthText = "检查中"
    @Published var healthOK = false
    @Published var isRunning = false
    @Published var showImportWarning = false
    @Published var report: WorkflowReport?
    @Published var planRows: [PlanRow] = []
    @Published var planChoices = PlanChoices()
    @Published var permissionState = AppPermissionState()
    @Published var showPermissionGuide = false
    @Published private var progressValues: [Double] = [0, 0, 0, 0]
    @Published private var activeStep: Int?

    private var planURL: URL?
    private var activeArtifactURL: URL?
    private var currentProcess: Process?
    private var currentTask: Task<Void, Never>?
    private var lastRunKind: RunKind?
    private var promptedAccessibilityThisLaunch = false
    private let permissionGuideShownKey = "MixPrepPermissionGuideShown"
    private var currentTemplateIndex: [String: Any]?
    private var importedTemplatePreset: MixPreset?
    private var importedTemplateArtifactURL: URL?

    enum RunKind {
        case precheck
        case apply
    }

    var lastAction: String? {
        switch lastRunKind {
        case .precheck: return "precheck"
        case .apply: return "apply"
        case nil: return nil
        }
    }

    var statusLine: String {
        if showImportWarning { return "正在把确认后的 Plan 写入当前 Pro Tools 工程" }
        if isRunning { return "正在处理当前工程" }
        if !planRows.isEmpty { return "Plan 已生成，导入前可以确认和调整" }
        return "选择分轨，生成 Plan，再确认导入"
    }

    var presetHint: String {
        if preset.importsBundledTemplate {
            return "会先把内置 \(preset.title) 模板轨道导入到当前已打开工程，再读取该工程生成 Plan。"
        }
        return "不会导入内置模板，直接读取当前已打开工程作为自定义模板。"
    }

    var summaryStatus: String { report?.status ?? (isRunning ? "运行中" : "待机") }
    var planCountText: String {
        if !planRows.isEmpty { return "\(planRows.filter(\.include).count)/\(planRows.count)" }
        guard let summary = report?.summary else { return "-" }
        return "\(summary.importCount ?? 0)"
    }
    var defaultRouteText: String {
        guard let summary = report?.summary else { return "-" }
        return "\(summary.defaultRouteCount ?? 0)"
    }
    var planValidation: PlanValidationResult {
        validatePlanRows(planRows, choices: planChoices)
    }
    var planHasBlockingIssues: Bool {
        planValidation.hasBlockingIssues
    }
    var planValidationSummary: String {
        planValidation.summaryText
    }
    var sessionFormatText: String {
        guard let format = report?.sessionFormat else { return "-" }
        return format.ok ? "48k / 24bit" : "不匹配"
    }
    var artifactLines: [String] {
        guard let artifacts = report?.artifacts else { return [] }
        return artifacts.sorted { $0.key < $1.key }.map { "\($0.key): \($0.value)" }
    }

    var permissionsReady: Bool {
        permissionState.ready
    }

    func stepState(_ index: Int) -> WorkflowStepState {
        if progressValues[index] >= 1 { return .done }
        if activeStep == index { return .active }
        return .idle
    }

    func stepProgress(_ index: Int) -> Double {
        min(max(progressValues[index], 0), 1)
    }

    func refreshHealth() {
        Task {
            let result = await runCommand(arguments: ["-m", "mixprep.cli", "session", "status", "--timeout", "3"])
            healthOK = result.exitCode == 0 && result.output.contains("available")
            healthText = healthOK ? "已连接" : "未连接"
        }
    }

    func refreshPermissions() {
        permissionState.accessibilityTrusted = AXIsProcessTrusted()
        if permissionState.ready {
            permissionState.message = "授权已完成。"
        } else if !permissionState.accessibilityTrusted {
            permissionState.message = "请先允许 MixPrep 使用“辅助功能”。"
        } else if !permissionState.systemEventsAutomationOK || !permissionState.proToolsAutomationOK {
            permissionState.message = "请点击“触发自动化授权”，并在系统弹窗中允许 MixPrep 控制 System Events 和 Pro Tools。"
        }
    }

    func requestAccessibilityPermissionIfNeeded() {
        guard !promptedAccessibilityThisLaunch, !AXIsProcessTrusted() else { return }
        promptedAccessibilityThisLaunch = true
        requestAccessibilityPermission()
    }

    func requestAccessibilityPermission() {
        let options = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary
        permissionState.accessibilityTrusted = AXIsProcessTrustedWithOptions(options)
        permissionState.message = permissionState.accessibilityTrusted
            ? "辅助功能已授权。请继续触发自动化授权。"
            : "系统已弹出或打开辅助功能授权提示，请允许 MixPrep。授权后回到这里点击“重查”。"
    }

    func requestAutomationPermissionProbe() {
        let systemEventsOK = runAppleScriptProbe("""
        tell application "System Events"
            count processes
        end tell
        """)
        let proToolsOK = runAppleScriptProbe("""
        tell application "Pro Tools"
            get name
        end tell
        """)
        permissionState.systemEventsAutomationOK = systemEventsOK
        permissionState.proToolsAutomationOK = proToolsOK
        if systemEventsOK && proToolsOK {
            permissionState.message = "自动化授权已通过。"
        } else {
            permissionState.message = "如果刚刚出现系统弹窗，请选择允许。若没有弹窗，请到“自动化设置”里允许 MixPrep 控制 System Events 和 Pro Tools。"
        }
        refreshPermissions()
    }

    func openAccessibilitySettings() {
        openSettings("x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility")
    }

    func openAutomationSettings() {
        openSettings("x-apple.systempreferences:com.apple.preference.security?Privacy_Automation")
    }

    func presentPermissionGuideOnFirstLaunch() {
        refreshPermissions()
        guard !permissionsReady else { return }
        guard !UserDefaults.standard.bool(forKey: permissionGuideShownKey) else { return }
        UserDefaults.standard.set(true, forKey: permissionGuideShownKey)
        showPermissionGuide = true
    }

    func closePermissionGuide() {
        showPermissionGuide = false
    }

    private func promptForMissingPermissions() {
        refreshPermissions()
        outputText = "请先完成授权：辅助功能、System Events 自动化、Pro Tools 自动化。"
        progressDetailText = "授权未完成。"
        showPermissionGuide = true
    }

    func clearPlan() {
        planRows = []
        planChoices = PlanChoices()
        outputText = "Plan 已隐藏。再次生成 Plan 可重新进入确认界面。"
    }

    func runPrecheck() {
        guard !isRunning else { return }
        guard permissionsReady else {
            promptForMissingPermissions()
            return
        }
        guard !audioDirectory.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            outputText = "请选择分轨文件夹。"
            return
        }

        lastRunKind = .precheck
        isRunning = true
        showImportWarning = false
        report = nil
        planRows = []
        planChoices = PlanChoices()
        setProgress(active: 0, values: [0.25, 0, 0, 0])
        progressDetailText = preset.importsBundledTemplate ? "1/6 正在导入内置模板轨道..." : "1/5 正在读取当前打开工程..."
        outputText = preset.importsBundledTemplate ? "正在导入内置模板轨道，然后生成 Plan...\n" : "正在读取当前工程、识别分轨并生成 Plan...\n"

        currentTask = Task {
            let reusableTemplateImport = reusableTemplateImportArtifact()
            let artifactDir = reusableTemplateImport ?? makeRunArtifactDirectory()
            activeArtifactURL = artifactDir
            var combinedOutput = ""
            if preset.importsBundledTemplate && reusableTemplateImport != nil {
                combinedOutput += """
                template_import_exit_code: 0

                已检测到本次运行中内置模板已经导入成功，重试 Plan 时跳过模板导入，避免重复导入轨道。

                """
            } else if preset.importsBundledTemplate {
                showImportWarning = true
                let templateImportOutput = artifactDir.appendingPathComponent("template_track_import.json")
                let importResult = await runCommand(arguments: [
                    "-m", "mixprep.cli",
                    "preset", "import-template-tracks",
                    preset.rawValue,
                    "--output", templateImportOutput.path,
                    "--timeout", "\(timeoutSeconds)",
                ])
                combinedOutput += """
                template_import_exit_code: \(importResult.exitCode)

                \(importResult.output)

                """
                showImportWarning = false
                if importResult.exitCode != 0 {
                    setProgress(active: nil, values: [0.35, 0, 0, 0])
                    progressDetailText = "内置模板轨道导入失败，已停止。"
                    outputText = combinedOutput
                    isRunning = false
                    refreshHealth()
                    return
                }
                importedTemplatePreset = preset
                importedTemplateArtifactURL = artifactDir
            }

            let workDir = artifactDir.path
            var args = basePrepareArguments(workDir: workDir)
            args.append("--dry-run")

            setProgress(active: 1, values: [1, 0.35, 0, 0])
            progressDetailText = audioMediaMode == .copy
                ? "2/6 正在复制分轨、识别内容并生成分类..."
                : "2/6 正在引用原始分轨、识别内容并生成分类..."
            let result = await runCommand(arguments: args)
            progressDetailText = "正在读取 Plan、报告和可选路由列表..."
            let reportURL = URL(fileURLWithPath: workDir).appendingPathComponent("workflow_report.json")
            let planFile = URL(fileURLWithPath: workDir).appendingPathComponent("template_import_plan.json")
            let indexFile = URL(fileURLWithPath: workDir).appendingPathComponent("template_index.json")
            let loadedReport = WorkflowReport.load(from: reportURL)
            currentTemplateIndex = loadJSONObject(from: indexFile)
            let loadedRows = loadPlanRows(from: planFile)

            report = loadedReport
            planURL = loadedRows.isEmpty ? nil : planFile
            planRows = loadedRows
            planChoices = loadPlanChoices(planURL: planFile, indexURL: indexFile, rows: loadedRows)
            setProgress(active: nil, values: result.exitCode == 0 ? [1, 1, 1, 0] : [0.35, 0.35, 0.35, 0])
            progressDetailText = result.exitCode == 0
                ? "Plan 已生成：可以检查每条音频的目标轨、文件夹和路由。"
                : "Plan 生成失败：请查看日志里的错误信息。"
            outputText = """
            exit_code: \(result.exitCode)

            \(combinedOutput)

            \(result.output)

            \(loadedReport?.prettyJSON ?? "")
            """
            isRunning = false
            refreshHealth()
        }
    }

    func applyReviewedPlan() {
        guard !isRunning else { return }
        guard permissionsReady else {
            promptForMissingPermissions()
            return
        }
        guard let originalPlanURL = planURL else {
            outputText = "请先生成 Plan。"
            return
        }
        let validation = planValidation
        if validation.hasBlockingIssues {
            progressDetailText = validation.summaryText
            outputText = """
            Plan 校验未通过，已停止导入。

            \(validation.issues.filter { $0.severity == .error }.map(\.message).joined(separator: "\n"))
            """
            return
        }
        guard let reviewedURL = writeReviewedPlan(from: originalPlanURL) else {
            outputText = "无法写入确认后的 Plan。"
            return
        }

        lastRunKind = .apply
        isRunning = true
        showImportWarning = true
        setProgress(active: 3, values: [1, 1, 1, 0.18])
        progressDetailText = "正在创建/匹配轨道并按 \(audioMediaMode.title) 模式导入音频..."
        outputText = "正在按确认后的 Plan 写入 Pro Tools...\n"

        currentTask = Task {
            let artifactURL = activeArtifactURL ?? makeRunArtifactDirectory()
            activeArtifactURL = artifactURL
            let outputURL = artifactURL.appendingPathComponent("apply_import_result.json")
            var args = [
                "-m", "mixprep.cli",
                "preset", "apply-import-plan",
                reviewedURL.path,
                "--output", outputURL.path,
                "--import-audio",
                "--audio-media-mode", audioMediaMode.rawValue,
                "--timeout", "\(timeoutSeconds)",
            ]
            if allowDefaultRouting { args.append("--allow-default-routing") }
            if stripSilence { args.append("--strip-silence") }
            args.append(applyPan ? "--apply-pan" : "--skip-pan")

            let result = await runCommand(arguments: args)
            setProgress(active: nil, values: result.exitCode == 0 ? [1, 1, 1, 1] : [1, 1, 1, 0.55])
            progressDetailText = result.exitCode == 0
                ? "导入完成。若发现 Plan 不正确，请先在 Pro Tools 撤销/回到保存点，再修改左侧 Plan 后重新确认导入。"
                : "导入失败或中断，请查看日志。左侧 Plan 仍可修改后重试。"
            showImportWarning = false
            outputText = """
            exit_code: \(result.exitCode)

            \(result.output)

            \(loadText(from: outputURL))
            """
            isRunning = false
            refreshHealth()
        }
    }

    func stopCurrentProcess() {
        currentProcess?.terminate()
        currentTask?.cancel()
        currentProcess = nil
        currentTask = nil
        isRunning = false
        showImportWarning = false
        setProgress(active: nil, values: progressValues)
        progressDetailText = "当前任务已终止。"
        outputText += "\n\n用户已终止当前任务。"
    }

    func restartLastProcess() {
        guard !isRunning else { return }
        switch lastRunKind {
        case .precheck:
            runPrecheck()
        case .apply:
            applyReviewedPlan()
        case nil:
            outputText = "还没有可重启的任务。"
        }
    }

    func exportFeedbackLog() {
        let formatter = DateFormatter()
        formatter.dateFormat = "yyyyMMdd_HHmmss"
        let base = activeArtifactURL?.deletingLastPathComponent()
            ?? URL(fileURLWithPath: expanded(workDirectory), isDirectory: true)
        let exportDir = base.appendingPathComponent("feedback_\(formatter.string(from: Date()))", isDirectory: true)
        do {
            try FileManager.default.createDirectory(at: exportDir, withIntermediateDirectories: true)
            try outputText.write(to: exportDir.appendingPathComponent("app_log.txt"), atomically: true, encoding: .utf8)
            let summary: [String: Any] = [
                "preset": preset.rawValue,
                "audio_directory": expanded(audioDirectory),
                "work_directory": expanded(workDirectory),
                "analysis_mode": analysisMode,
                "audio_media_mode": audioMediaMode.rawValue,
                "allow_default_routing": allowDefaultRouting,
                "strip_silence": stripSilence,
                "apply_pan": applyPan,
                "progress": progressDetailText,
                "plan_rows": planRows.map { row in
                    [
                        "index": row.index,
                        "include": row.include,
                        "source_name": row.sourceName,
                        "role": row.roleText,
                        "warnings": row.planWarnings,
                        "track": row.trackName,
                        "folder": row.folderName,
                        "route": row.routeName,
                        "original_track": row.originalTrackName,
                        "original_folder": row.originalFolderName,
                        "original_route": row.originalRouteName,
                    ] as [String: Any]
                },
            ]
            try JSONSerialization.data(withJSONObject: summary, options: [.prettyPrinted, .sortedKeys])
                .write(to: exportDir.appendingPathComponent("app_state.json"))
            if let artifactURL = activeArtifactURL {
                try copyArtifactFiles(from: artifactURL, to: exportDir)
            }
            progressDetailText = "反馈日志已导出：\(exportDir.path)"
            outputText += "\n\n反馈日志已导出：\(exportDir.path)\n"
        } catch {
            progressDetailText = "反馈日志导出失败。"
            outputText += "\n\n反馈日志导出失败：\(error.localizedDescription)\n"
        }
    }

    private func basePrepareArguments(workDir: String) -> [String] {
        var args = [
            "-m", "mixprep.cli",
            "preset", "prepare-import",
            "--audio-dir", expanded(audioDirectory),
            "--work-dir", workDir,
            "--preset", preset.classificationPreset,
            "--label", "app_\(preset.rawValue)",
            "--analysis-mode", analysisMode,
            "--timeout", "\(timeoutSeconds)",
        ]
        if allowDefaultRouting { args.append("--allow-default-routing") }
        args.append("--audio-media-mode")
        args.append(audioMediaMode.rawValue)
        args.append(stripSilence ? "--strip-silence" : "--no-strip-silence")
        args.append(applyPan ? "--apply-pan" : "--skip-pan")
        return args
    }

    private func reusableTemplateImportArtifact() -> URL? {
        guard preset.importsBundledTemplate else { return nil }
        guard importedTemplatePreset == preset, let artifactURL = importedTemplateArtifactURL else { return nil }
        let marker = artifactURL.appendingPathComponent("template_track_import.json")
        guard templateImportSucceeded(at: marker) else { return nil }
        return artifactURL
    }

    private func templateImportSucceeded(at url: URL) -> Bool {
        guard
            let data = try? Data(contentsOf: url),
            let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
            let status = object["status"] as? String
        else {
            return false
        }
        return status == "imported"
    }

    private func setProgress(active: Int?, values: [Double]) {
        activeStep = active
        progressValues = values
    }

    private func loadPlanRows(from url: URL) -> [PlanRow] {
        guard
            let data = try? Data(contentsOf: url),
            let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
            let imports = object["imports"] as? [[String: Any]]
        else {
            return []
        }
        return imports.enumerated().map { index, item in
            let sourcePath = item["source_path"] as? String ?? ""
            let sourceName = URL(fileURLWithPath: sourcePath).lastPathComponent
            let role = item["detected_role"] as? String ?? item["role"] as? String ?? "unknown"
            let action = item["action"] as? String ?? ""
            let track = item["target_track_name"] as? String
                ?? item["create_track_name"] as? String
                ?? item["track_name"] as? String
                ?? ""
            let folder = item["target_folder_name"] as? String
                ?? item["parent_folder_name"] as? String
                ?? ""
            let route = routeDisplayName(for: item, in: object)
            return PlanRow(
                index: index,
                include: action != "skip",
                sourceName: sourceName.isEmpty ? "未命名音频" : sourceName,
                roleText: role,
                planWarnings: item["warnings"] as? [String] ?? [],
                trackName: track,
                folderName: folder,
                routeName: route,
                originalAction: action,
                originalTrackName: track,
                originalFolderName: folder,
                originalRouteName: route
            )
        }
    }

    private func loadPlanChoices(planURL: URL, indexURL: URL, rows: [PlanRow]) -> PlanChoices {
        var tracks = OrderedStrings()
        var folders = OrderedStrings()
        var routes = OrderedStrings()
        var existingTrackNames = Set<String>()
        var nonImportTrackNames = Set<String>()
        var defaultsByTrackName: [String: PlanDefaults] = [:]

        if
            let data = try? Data(contentsOf: indexURL),
            let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
            let indexTracks = object["tracks"] as? [[String: Any]]
        {
            for track in indexTracks {
                let name = (track["name"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
                let folder = (track["parent_folder_name"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
                let route = templateTrackOutputName(name) ?? ""
                let typeText = (track["type"] as? String ?? "").lowercased()
                let roleText = (track["role"] as? String ?? "").lowercased()
                let isImportTarget = typeText.contains("audio") || typeText.contains("instrument")
                if isImportTarget {
                    addString(name, to: &tracks)
                } else if !name.isEmpty {
                    nonImportTrackNames.insert(name)
                }
                addString(folder, to: &folders)
                addString(route, to: &routes)
                if !name.isEmpty && isImportTarget {
                    existingTrackNames.insert(name)
                    defaultsByTrackName[name] = PlanDefaults(folderName: folder, routeName: route)
                }
                if typeText.contains("folder") || roleText.contains("folder") {
                    addString(name, to: &folders)
                    addString(name, to: &routes)
                }
            }
        }

        if
            let data = try? Data(contentsOf: planURL),
            let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
            let imports = object["imports"] as? [[String: Any]]
        {
            for item in imports {
                addString(item["target_track_name"], to: &tracks)
                addString(item["create_track_name"], to: &tracks)
                addString(item["track_name"], to: &tracks)
                addString(item["target_folder_name"], to: &folders)
                addString(item["parent_folder_name"], to: &folders)
                addString(routeDisplayName(for: item, in: object), to: &routes)
            }
        }
        for row in rows {
            addString(row.trackName, to: &tracks)
            addString(row.folderName, to: &folders)
            addString(row.routeName, to: &routes)
        }

        return PlanChoices(
            trackNames: tracks.values,
            folderNames: folders.values,
            routeNames: routes.values,
            existingTrackNames: existingTrackNames,
            nonImportTrackNames: nonImportTrackNames,
            defaultsByTrackName: defaultsByTrackName
        )
    }

    private func addString(_ value: Any?, to strings: inout OrderedStrings) {
        guard let text = value as? String else { return }
        let cleaned = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if !cleaned.isEmpty {
            strings.append(cleaned)
        }
    }

    private func routeDisplayName(for item: [String: Any], in planObject: [String: Any]) -> String {
        if let display = item["route_display_name"] as? String, !display.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            return display
        }
        let source = item["route_signalpath_source"] as? String ?? ""
        if source == "existing_track_main_output",
           let trackName = item["target_track_name"] as? String,
           let output = templateTrackOutputName(trackName) {
            return output
        }
        return item["route_reference_track_name"] as? String
            ?? item["route_name"] as? String
            ?? ""
    }

    private func templateTrackOutputName(_ trackName: String) -> String? {
        guard let tracks = currentTemplateIndex?["tracks"] as? [[String: Any]] else { return nil }
        for track in tracks where (track["name"] as? String) == trackName {
            let output = (track["main_output"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            if !output.isEmpty {
                return output
            }
            return inferredTemplateOutputName(for: track, allTracks: tracks)
        }
        return nil
    }

    private func inferredTemplateOutputName(for track: [String: Any], allTracks: [[String: Any]]) -> String? {
        let name = (track["name"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let parent = (track["parent_folder_name"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        guard !name.isEmpty else { return nil }
        if !parent.isEmpty {
            if let nearbyBus = nearestBusTrackName(for: name, parent: parent, allTracks: allTracks) {
                return nearbyBus
            }
            return parent
        }
        let shared = track["shares_output_signalpath_with"] as? [String] ?? []
        if let receiver = shared.first(where: { templateFolderExists($0) }) {
            return receiver
        }
        return nil
    }

    private func nearestBusTrackName(for trackName: String, parent: String, allTracks: [[String: Any]]) -> String? {
        let prefix = trackName
            .split(whereSeparator: { !$0.isLetter && !$0.isNumber })
            .first
            .map(String.init)?
            .trimmingCharacters(in: CharacterSet.decimalDigits)
            .lowercased() ?? ""
        guard prefix.count >= 2 else { return nil }
        let sameParent = allTracks.filter { ($0["parent_folder_name"] as? String) == parent }
        for candidate in sameParent {
            let candidateName = (candidate["name"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            let typeText = (candidate["type"] as? String ?? "").lowercased()
            let normalized = candidateName.lowercased()
            if candidateName != trackName,
               (typeText.contains("aux") || normalized.contains("bus")),
               normalized.contains(prefix),
               normalized.contains("bus") {
                return candidateName
            }
        }
        return nil
    }

    private func writeReviewedPlan(from originalURL: URL) -> URL? {
        guard
            let data = try? Data(contentsOf: originalURL),
            var object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
            var imports = object["imports"] as? [[String: Any]]
        else {
            return nil
        }

        let rowsByIndex = Dictionary(uniqueKeysWithValues: planRows.map { ($0.index, $0) })
        for index in imports.indices {
            guard let row = rowsByIndex[index] else { continue }
            if !row.include {
                imports[index]["action"] = "skip"
                imports[index].removeValue(forKey: "target_track_name")
                imports[index].removeValue(forKey: "create_track_name")
                continue
            }
            let trackName = row.trackName.trimmingCharacters(in: .whitespacesAndNewlines)
            let folderName = row.folderName.trimmingCharacters(in: .whitespacesAndNewlines)
            let routeName = row.routeName.trimmingCharacters(in: .whitespacesAndNewlines)
            if !trackName.isEmpty {
                if templateImportTrackExists(trackName) {
                    imports[index]["action"] = "use_existing_track"
                    imports[index]["target_track_name"] = trackName
                    imports[index].removeValue(forKey: "create_track_name")
                } else {
                    imports[index]["action"] = "create_audio_track"
                    imports[index]["create_track_name"] = trackName
                    imports[index].removeValue(forKey: "target_track_name")
                }
            }
            if !folderName.isEmpty {
                imports[index]["target_folder_name"] = folderName
                imports[index]["parent_folder_name"] = folderName
                if templateFolderExists(folderName) {
                    imports[index]["target_folder_action"] = "use_existing_folder"
                } else {
                    imports[index]["target_folder_action"] = "create_basic_folder"
                }
            }
            if !routeName.isEmpty {
                imports[index]["route_display_name"] = routeName
                imports[index]["route_reference_track_name"] = routeName
                if routeName != row.originalRouteName {
                    imports[index]["route_signalpath_id"] = nil
                    imports[index]["route_signalpath_source"] = "ui_named_output_bus"
                }
            }
        }

        object["imports"] = imports
        object["reviewed_by_app"] = true
        let reviewedURL = originalURL.deletingLastPathComponent().appendingPathComponent("template_import_plan.reviewed.json")
        guard
            let output = try? JSONSerialization.data(withJSONObject: object, options: [.prettyPrinted, .sortedKeys])
        else {
            return nil
        }
        do {
            try output.write(to: reviewedURL)
            return reviewedURL
        } catch {
            return nil
        }
    }

    private func templateTrackExists(_ trackName: String) -> Bool {
        templateTrack(trackName) != nil
    }

    private func templateImportTrackExists(_ trackName: String) -> Bool {
        guard let track = templateTrack(trackName) else { return false }
        let typeText = (track["type"] as? String ?? "").lowercased()
        return typeText.contains("audio") || typeText.contains("instrument")
    }

    private func templateFolderExists(_ folderName: String) -> Bool {
        guard let tracks = currentTemplateIndex?["tracks"] as? [[String: Any]] else { return false }
        return tracks.contains { track in
            guard (track["name"] as? String) == folderName else { return false }
            let typeText = (track["type"] as? String ?? "").lowercased()
            let roleText = (track["role"] as? String ?? "").lowercased()
            return typeText.contains("folder") || roleText.contains("folder")
        }
    }

    private func templateTrack(_ trackName: String) -> [String: Any]? {
        guard let tracks = currentTemplateIndex?["tracks"] as? [[String: Any]] else { return nil }
        return tracks.first { ($0["name"] as? String) == trackName }
    }

    private func makeRunArtifactDirectory() -> URL {
        let base = URL(fileURLWithPath: expanded(workDirectory), isDirectory: true)
        let formatter = DateFormatter()
        formatter.dateFormat = "yyyyMMdd_HHmmss"
        let runRoot = base.appendingPathComponent("MixPrep_\(formatter.string(from: Date()))", isDirectory: true)
        let artifacts = runRoot.appendingPathComponent("artifacts", isDirectory: true)
        try? FileManager.default.createDirectory(at: artifacts, withIntermediateDirectories: true)
        return artifacts
    }

    private func expanded(_ value: String) -> String {
        NSString(string: value).expandingTildeInPath
    }

    private func loadText(from url: URL) -> String {
        guard let data = try? Data(contentsOf: url) else { return "" }
        return String(data: data, encoding: .utf8) ?? ""
    }

    private func loadJSONObject(from url: URL) -> [String: Any]? {
        guard
            let data = try? Data(contentsOf: url),
            let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
        else {
            return nil
        }
        return object
    }

    private func copyArtifactFiles(from sourceDir: URL, to exportDir: URL) throws {
        let fileNames = [
            "workflow_report.json",
            "template_index.json",
            "classification.json",
            "template_import_plan.json",
            "template_import_plan.reviewed.json",
            "template_track_import.json",
            "apply_import_result.json",
        ]
        for fileName in fileNames {
            let source = sourceDir.appendingPathComponent(fileName)
            guard FileManager.default.fileExists(atPath: source.path) else { continue }
            let destination = exportDir.appendingPathComponent(fileName)
            if FileManager.default.fileExists(atPath: destination.path) {
                try FileManager.default.removeItem(at: destination)
            }
            try FileManager.default.copyItem(at: source, to: destination)
        }
    }

    private func runAppleScriptProbe(_ source: String) -> Bool {
        var error: NSDictionary?
        guard let script = NSAppleScript(source: source) else { return false }
        _ = script.executeAndReturnError(&error)
        return error == nil
    }

    private func openSettings(_ value: String) {
        guard let url = URL(string: value) else { return }
        NSWorkspace.shared.open(url)
    }

    private func runCommand(arguments: [String]) async -> CommandResult {
        await Task.detached {
            let runtime = findMixPrepRuntime()
            let process = Process()
            let quietEnvironment = ProcessInfo.processInfo.environment.merging([
                "GRPC_VERBOSITY": "ERROR",
                "GLOG_minloglevel": "2",
            ]) { _, new in new }
            if let bundledCLI = runtime.bundledCLI {
                process.executableURL = bundledCLI
                process.arguments = cliArguments(fromPythonArguments: arguments)
                process.currentDirectoryURL = runtime.root
                process.environment = quietEnvironment
            } else {
                let python = runtime.root.appendingPathComponent(".venv/bin/python")
                process.executableURL = python
                process.arguments = arguments
                process.currentDirectoryURL = runtime.root
                process.environment = quietEnvironment.merging(["PYTHONPATH": runtime.root.appendingPathComponent("src").path]) { _, new in new }
            }

            let pipe = Pipe()
            process.standardOutput = pipe
            process.standardError = pipe
            let outputBuffer = ProcessOutputBuffer()
            pipe.fileHandleForReading.readabilityHandler = { handle in
                let data = handle.availableData
                guard !data.isEmpty, let text = String(data: data, encoding: .utf8), !text.isEmpty else { return }
                outputBuffer.append(text)
                Task { @MainActor in
                    self.outputText += text
                }
            }
            do {
                await MainActor.run {
                    self.currentProcess = process
                }
                try process.run()
                process.waitUntilExit()
            } catch {
                pipe.fileHandleForReading.readabilityHandler = nil
                return CommandResult(exitCode: 1, output: error.localizedDescription)
            }
            pipe.fileHandleForReading.readabilityHandler = nil
            let remaining = pipe.fileHandleForReading.readDataToEndOfFile()
            if let text = String(data: remaining, encoding: .utf8), !text.isEmpty {
                outputBuffer.append(text)
                await MainActor.run {
                    self.outputText += text
                }
            }
            await MainActor.run {
                if self.currentProcess === process {
                    self.currentProcess = nil
                }
            }
            return CommandResult(exitCode: Int(process.terminationStatus), output: outputBuffer.value())
        }.value
    }
}

struct MixPrepRuntime {
    let root: URL
    let bundledCLI: URL?
}

struct CommandResult {
    let exitCode: Int
    let output: String
}

final class ProcessOutputBuffer: @unchecked Sendable {
    private let lock = NSLock()
    private var text = ""

    func append(_ value: String) {
        lock.lock()
        text += value
        lock.unlock()
    }

    func value() -> String {
        lock.lock()
        let current = text
        lock.unlock()
        return current
    }
}

struct WorkflowReport: Codable {
    let summary: WorkflowSummary?
    let artifacts: [String: String]?
    let sessionFormat: SessionFormat?
    let status: String?

    enum CodingKeys: String, CodingKey {
        case summary
        case artifacts
        case sessionFormat = "session_format"
        case status
    }

    var prettyJSON: String {
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
        guard let data = try? encoder.encode(self) else { return "" }
        return String(data: data, encoding: .utf8) ?? ""
    }

    static func load(from url: URL) -> WorkflowReport? {
        guard let data = try? Data(contentsOf: url) else { return nil }
        return try? JSONDecoder().decode(WorkflowReport.self, from: data)
    }
}

struct WorkflowSummary: Codable {
    let importCount: Int?
    let defaultRouteCount: Int?

    enum CodingKeys: String, CodingKey {
        case importCount = "import_count"
        case defaultRouteCount = "default_route_count"
    }
}

struct SessionFormat: Codable {
    let ok: Bool
}

func findMixPrepRuntime() -> MixPrepRuntime {
    if let resourceURL = Bundle.main.resourceURL {
        let runtimeRoot = resourceURL.appendingPathComponent("MixPrepRuntime", isDirectory: true)
        let bundledCLI = runtimeRoot.appendingPathComponent("bin/mixprep-cli")
        if FileManager.default.fileExists(atPath: bundledCLI.path) {
            return MixPrepRuntime(root: runtimeRoot, bundledCLI: bundledCLI)
        }
    }
    let root = findRepositoryRoot()
    return MixPrepRuntime(root: root, bundledCLI: nil)
}

func cliArguments(fromPythonArguments arguments: [String]) -> [String] {
    if arguments.count >= 2 && arguments[0] == "-m" && arguments[1] == "mixprep.cli" {
        return Array(arguments.dropFirst(2))
    }
    return arguments
}

func findRepositoryRoot() -> URL {
    var url = Bundle.main.bundleURL
    for _ in 0..<8 {
        let candidate = url.appendingPathComponent("pyproject.toml")
        let python = url.appendingPathComponent(".venv/bin/python")
        if FileManager.default.fileExists(atPath: candidate.path) && FileManager.default.fileExists(atPath: python.path) {
            return url
        }
        url.deleteLastPathComponent()
    }
    return URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
}
