import {
    ApiError,
    apiRequest,
    getAccessToken,
    logout,
    redirectToLogin,
} from "./api.js";

const state = {
    user: null,
    organizations: [],
    organization: null,
    projects: [],
    project: null,
    members: [],
    assets: [],
    scans: [],
    findings: [],
    notifications: [],
    audit: [],
    sla: [],
    currentSection: "dashboard",
    currentFinding: null,
    pollTimers: new Map(),
};

const terminalScanStatuses = new Set(["COMPLETED", "PARTIALLY_COMPLETED", "FAILED"]);
const terminalFindingStatuses = new Set(["CLOSED", "FALSE_POSITIVE", "ACCEPTED_RISK"]);
const managerRoles = new Set(["OWNER", "SECURITY_MANAGER"]);
const commentRoles = new Set(["OWNER", "SECURITY_MANAGER", "ANALYST", "DEVELOPER"]);
const findingStatusLabels = Object.freeze({
    NEW: "Новая",
    CONFIRMED: "Подтверждена",
    ASSIGNED: "Назначена",
    IN_PROGRESS: "В работе",
    FIXED: "Исправлена",
    VERIFICATION: "На проверке",
    CLOSED: "Закрыта",
    FALSE_POSITIVE: "Ложное срабатывание",
    ACCEPTED_RISK: "Принятый риск",
    REOPENED: "Переоткрыта",
});
const taskStatusLabels = Object.freeze({
    OPEN: "Открыта",
    IN_PROGRESS: "В работе",
    DONE: "Выполнена",
    CANCELLED: "Отменена",
});
const transitionDescriptions = Object.freeze({
    CONFIRMED: "Результат сканирования проверен и признан реальной проблемой.",
    ASSIGNED: "Проблема передана ответственному исполнителю.",
    IN_PROGRESS: "Ответственный исполнитель начал работу над проблемой.",
    FIXED: "Исполнитель сообщил об исправлении. Требуется проверка.",
    VERIFICATION: "Исправление проверяется специалистом безопасности.",
    CLOSED: "Проблема исправлена и подтверждена проверкой.",
    FALSE_POSITIVE: "Результат признан ложным срабатыванием.",
    ACCEPTED_RISK: "Организация временно принимает связанный риск.",
    REOPENED: "Проблема снова открыта для дальнейшей работы.",
});
const transitionButtonLabels = Object.freeze({
    CONFIRMED: "Подтвердить проблему",
    ASSIGNED: "Передать в работу",
    IN_PROGRESS: "Начать работу",
    FIXED: "Сообщить об исправлении",
    VERIFICATION: "Отправить на проверку",
    CLOSED: "Закрыть проблему",
    FALSE_POSITIVE: "Признать ложным срабатыванием",
    ACCEPTED_RISK: "Принять риск",
    REOPENED: "Переоткрыть проблему",
});

const elements = {
    organization: document.getElementById("organization-select"),
    project: document.getElementById("project-select"),
    user: document.getElementById("current-user"),
    error: document.getElementById("global-error"),
    message: document.getElementById("global-message"),
    panel: document.getElementById("finding-panel"),
    backdrop: document.getElementById("panel-backdrop"),
    panelError: document.getElementById("finding-panel-error"),
};

function createElement(tag, className = "", text = "") {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== "" && text !== null && text !== undefined) node.textContent = String(text);
    return node;
}

function setText(id, value) {
    document.getElementById(id).textContent = value === null || value === undefined ? "—" : String(value);
}

function showGlobalError(error) {
    const message = error instanceof ApiError ? error.message : "Не удалось выполнить запрос.";
    elements.error.textContent = message;
    elements.error.hidden = false;
    elements.message.hidden = true;
}

function showMessage(message) {
    elements.message.textContent = message;
    elements.message.hidden = false;
    elements.error.hidden = true;
    window.setTimeout(() => { elements.message.hidden = true; }, 3500);
}

function showPanelError(error) {
    elements.panelError.textContent = error.message || "Не удалось выполнить действие.";
    elements.panelError.hidden = false;
}

function clearErrors() {
    elements.error.hidden = true;
    elements.panelError.hidden = true;
}

function formatDate(value) {
    if (!value) return "—";
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString();
}

function toInputDateTime(value) {
    if (!value) return "";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "";
    const local = new Date(date.getTime() - date.getTimezoneOffset() * 60000);
    return local.toISOString().slice(0, 16);
}

function toIsoDateTime(value) {
    if (!value) return null;
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? null : date.toISOString();
}

function findingStatusLabel(value) {
    return findingStatusLabels[value] || value || "—";
}

function taskStatusLabel(value) {
    return taskStatusLabels[value] || value || "—";
}

function badge(value, type = "status", label = value) {
    const normalized = String(value || "unknown").toLowerCase().replace(/[^a-z0-9_]+/g, "_");
    return createElement("span", `badge badge-${type === "severity" ? normalized : normalized}`, label || "—");
}

function findingStatusBadge(value) {
    return badge(value, "status", findingStatusLabel(value));
}

function currentMembership() {
    if (!state.user) return null;
    return state.members.find((member) => Number(member.user_id) === Number(state.user.id)) || null;
}

function currentUserHasRole(roles) {
    const membership = currentMembership();
    return membership !== null && roles.has(membership.role);
}

function emptyRow(columnCount, message) {
    const row = document.createElement("tr");
    const cell = createElement("td", "empty-row", message);
    cell.colSpan = columnCount;
    row.append(cell);
    return row;
}

function appendCell(row, value) {
    const cell = document.createElement("td");
    if (value instanceof Node) cell.append(value);
    else cell.textContent = value === null || value === undefined || value === "" ? "—" : String(value);
    row.append(cell);
    return cell;
}

function organizationPath(suffix = "") {
    if (!state.organization) throw new ApiError("Сначала выберите Organization.");
    return `/api/organizations/${encodeURIComponent(state.organization.id)}/${suffix}`;
}

function projectPath(suffix = "") {
    if (!state.project) throw new ApiError("Сначала выберите Project.");
    return organizationPath(`projects/${encodeURIComponent(state.project.id)}/${suffix}`);
}

function memberLabel(userId) {
    const member = state.members.find((item) => Number(item.user_id) === Number(userId));
    if (!member) return userId ? `User #${userId}` : "—";
    return member.email ? `${member.username} · ${member.email}` : member.username;
}

function assetLabel(assetId) {
    return state.assets.find((item) => item.id === assetId)?.name || (assetId ? "Unknown asset" : "—");
}

function fillSelect(select, items, labelCallback, placeholder) {
    select.replaceChildren();
    if (!items.length) {
        const option = createElement("option", "", placeholder);
        option.value = "";
        select.append(option);
        select.disabled = true;
        return;
    }
    select.disabled = false;
    items.forEach((item) => {
        const option = createElement("option", "", labelCallback(item));
        option.value = item.id;
        select.append(option);
    });
}

function renderMemberSelect(select) {
    select.replaceChildren();
    const activeMembers = state.members.filter((member) => member.is_active);
    activeMembers.forEach((member) => {
        const option = createElement("option", "", `${member.username} · ${member.email} (${member.role})`);
        option.value = member.user_id;
        select.append(option);
    });
    select.disabled = !activeMembers.length;
}

async function loadMembers() {
    state.members = state.organization ? await apiRequest(organizationPath("members/")) : [];
}

async function loadProjects() {
    state.projects = state.organization ? await apiRequest(organizationPath("projects/")) : [];
    fillSelect(elements.project, state.projects, (item) => item.name, "Нет доступных проектов");
    state.project = state.projects[0] || null;
    if (state.project) elements.project.value = state.project.id;
}

async function loadProjectCollections() {
    if (!state.project) {
        state.assets = [];
        state.scans = [];
        state.findings = [];
        return;
    }
    [state.assets, state.scans, state.findings] = await Promise.all([
        apiRequest(projectPath("assets/")),
        apiRequest(projectPath("scans/")),
        apiRequest(projectPath("findings/")),
    ]);
}

async function loadOrganizationCollections() {
    if (!state.organization) {
        state.audit = [];
        state.sla = [];
        return;
    }
    [state.audit, state.sla] = await Promise.all([
        apiRequest(organizationPath("audit-events/")),
        apiRequest(organizationPath("sla-policies/")),
    ]);
}

async function loadNotifications() {
    state.notifications = await apiRequest("/api/notifications/");
}

async function loadAllData() {
    clearErrors();
    await Promise.all([
        loadProjectCollections(),
        loadOrganizationCollections(),
        loadNotifications(),
    ]);
    renderAll();
}

function renderSummary() {
    const now = Date.now();
    const overdue = state.findings.filter((finding) => (
        finding.due_at && new Date(finding.due_at).getTime() < now && !terminalFindingStatuses.has(finding.status)
    )).length;
    setText("summary-assets", state.assets.length);
    setText("summary-scans", state.scans.length);
    setText("summary-findings", state.findings.length);
    setText("summary-critical", state.findings.filter((item) => item.severity === "CRITICAL").length);
    setText("summary-high", state.findings.filter((item) => item.severity === "HIGH").length);
    setText("summary-overdue", overdue);
    setText("summary-unread", state.notifications.filter((item) => !item.read_at).length);

    const latestScans = document.getElementById("latest-scans");
    latestScans.replaceChildren();
    state.scans.slice(0, 5).forEach((scan) => {
        const item = createElement("div", "compact-item");
        item.append(createElement("span", "", scan.original_filename));
        item.append(badge(scan.status));
        latestScans.append(item);
    });
    if (!state.scans.length) latestScans.append(createElement("p", "muted", "Scans отсутствуют."));

    const latestFindings = document.getElementById("latest-findings");
    latestFindings.replaceChildren();
    state.findings.slice(0, 5).forEach((finding) => {
        const item = createElement("div", "compact-item");
        const button = createElement("button", "", finding.title);
        button.type = "button";
        button.addEventListener("click", () => openFinding(finding.id));
        item.append(button, badge(finding.severity, "severity"));
        latestFindings.append(item);
    });
    if (!state.findings.length) latestFindings.append(createElement("p", "muted", "Findings отсутствуют."));
}

function renderAssets() {
    const body = document.getElementById("assets-table");
    body.replaceChildren();
    state.assets.forEach((asset) => {
        const row = document.createElement("tr");
        appendCell(row, asset.name);
        appendCell(row, asset.asset_type);
        appendCell(row, asset.identifier);
        appendCell(row, badge(asset.criticality, "severity"));
        appendCell(row, asset.internet_exposed ? "Yes" : "No");
        appendCell(row, asset.is_active ? "Active" : "Inactive");
        body.append(row);
    });
    if (!state.assets.length) body.append(emptyRow(6, "Assets отсутствуют."));
}

function renderScans() {
    const body = document.getElementById("scans-table");
    body.replaceChildren();
    state.scans.forEach((scan) => {
        const row = document.createElement("tr");
        appendCell(row, scan.original_filename);
        appendCell(row, scan.scanner || "Pending");
        appendCell(row, badge(scan.status));
        appendCell(row, `${scan.processed_findings}/${scan.total_findings} · errors ${scan.error_findings}`);
        appendCell(row, formatDate(scan.created_at));
        appendCell(row, scan.error_message || "—");
        body.append(row);
    });
    if (!state.scans.length) body.append(emptyRow(6, "Scans отсутствуют."));
}

function filteredFindings() {
    const severity = document.getElementById("finding-severity-filter").value;
    const status = document.getElementById("finding-status-filter").value;
    const search = document.getElementById("finding-search").value.trim().toLocaleLowerCase();
    return state.findings.filter((finding) => (
        (!severity || finding.severity === severity)
        && (!status || finding.status === status)
        && (!search || finding.title.toLocaleLowerCase().includes(search))
    ));
}

function renderFindings() {
    const body = document.getElementById("findings-table");
    body.replaceChildren();
    filteredFindings().forEach((finding) => {
        const row = document.createElement("tr");
        const button = createElement("button", "row-button", finding.title);
        button.type = "button";
        button.addEventListener("click", () => openFinding(finding.id));
        appendCell(row, button);
        appendCell(row, badge(finding.severity, "severity"));
        appendCell(row, findingStatusBadge(finding.status));
        appendCell(row, assetLabel(finding.asset_id));
        appendCell(row, memberLabel(finding.assigned_to_id));
        appendCell(row, formatDate(finding.due_at));
        appendCell(row, finding.times_detected);
        appendCell(row, finding.version);
        body.append(row);
    });
    if (!filteredFindings().length) body.append(emptyRow(8, "Findings не найдены."));
}

function renderNotifications() {
    const unreadOnly = document.getElementById("notifications-unread-only").checked;
    const notifications = state.notifications.filter((item) => !unreadOnly || !item.read_at);
    const body = document.getElementById("notifications-table");
    body.replaceChildren();
    notifications.forEach((notification) => {
        const row = document.createElement("tr");
        appendCell(row, notification.notification_type);
        appendCell(row, notification.title);
        appendCell(row, notification.message);
        appendCell(row, formatDate(notification.created_at));
        appendCell(row, notification.read_at ? "Read" : badge("Unread", "warning"));
        const actionCell = document.createElement("td");
        if (!notification.read_at) {
            const button = createElement("button", "button button-secondary button-small", "Mark as read");
            button.type = "button";
            button.addEventListener("click", () => markNotificationRead(notification.id));
            actionCell.append(button);
        }
        row.append(actionCell);
        body.append(row);
    });
    if (!notifications.length) body.append(emptyRow(6, "Уведомления отсутствуют."));
}

function jsonPre(value) {
    const pre = createElement("pre", "json-cell");
    pre.textContent = JSON.stringify(value || {}, null, 2);
    return pre;
}

function renderAudit() {
    const body = document.getElementById("audit-table");
    body.replaceChildren();
    state.audit.forEach((event) => {
        const row = document.createElement("tr");
        appendCell(row, event.action);
        appendCell(row, memberLabel(event.actor_id));
        appendCell(row, `${event.object_type} · ${event.object_id}`);
        appendCell(row, jsonPre(event.old_values));
        appendCell(row, jsonPre(event.new_values));
        appendCell(row, formatDate(event.created_at));
        appendCell(row, event.request_id || "—");
        body.append(row);
    });
    if (!state.audit.length) body.append(emptyRow(7, "Audit events отсутствуют."));
}

function renderSla() {
    const body = document.getElementById("sla-table");
    body.replaceChildren();
    state.sla.forEach((policy) => {
        const row = document.createElement("tr");
        appendCell(row, badge(policy.severity, "severity"));
        appendCell(row, policy.remediation_days);
        appendCell(row, policy.warning_hours);
        appendCell(row, policy.is_active ? "Active" : "Inactive");
        body.append(row);
    });
    if (!state.sla.length) body.append(emptyRow(4, "SLA policies отсутствуют."));
}

function renderAll() {
    renderSummary();
    renderAssets();
    renderScans();
    renderFindings();
    renderNotifications();
    renderAudit();
    renderSla();
}

function findingDetailPath(findingId, suffix = "") {
    return projectPath(`findings/${encodeURIComponent(findingId)}/${suffix}`);
}

function detailField(label, value, wide = false) {
    const wrapper = createElement("dl", wide ? "detail-field detail-wide" : "detail-field");
    wrapper.append(createElement("dt", "", label), createElement("dd", "", value || "—"));
    return wrapper;
}

function resetFindingActionForms() {
    ["transition-form", "assignment-form", "deadline-form", "comment-form", "task-form"].forEach((id) => {
        document.getElementById(id).reset();
    });
    ["assignment-form", "deadline-form", "comment-form", "task-form"].forEach((id) => {
        document.getElementById(id).hidden = true;
    });
    document.getElementById("task-resolution-reason").value = "";
    document.getElementById("task-completion-comment").value = "";
    document.getElementById("task-completion-fields").hidden = true;

    const transitionForm = document.getElementById("transition-form");
    const transitionSelect = transitionForm.elements.status;
    transitionSelect.replaceChildren();
    const placeholder = createElement("option", "", "Выберите следующий статус");
    placeholder.value = "";
    placeholder.selected = true;
    transitionSelect.append(placeholder);
    transitionSelect.disabled = true;
    document.getElementById("transition-resolution-field").hidden = true;
    document.getElementById("transition-risk-expiry-field").hidden = true;
    transitionForm.elements.resolution_reason.required = false;
    transitionForm.elements.accepted_risk_expires_at.required = false;
    document.getElementById("transition-helper").textContent = "Доступные действия загружаются с backend.";
    const submit = document.getElementById("transition-submit");
    submit.textContent = "Применить переход";
    submit.disabled = true;
}

function updateTransitionControls() {
    const form = document.getElementById("transition-form");
    const status = form.elements.status.value;
    const showReason = ["FALSE_POSITIVE", "ACCEPTED_RISK"].includes(status);
    const showRiskExpiry = status === "ACCEPTED_RISK";
    const reasonField = document.getElementById("transition-resolution-field");
    const riskField = document.getElementById("transition-risk-expiry-field");
    const reasonInput = form.elements.resolution_reason;
    const riskInput = form.elements.accepted_risk_expires_at;

    reasonField.hidden = !showReason;
    riskField.hidden = !showRiskExpiry;
    reasonInput.required = showReason;
    riskInput.required = showRiskExpiry;
    if (!showReason) reasonInput.value = "";
    if (!showRiskExpiry) riskInput.value = "";

    document.getElementById("transition-helper").textContent = status
        ? transitionDescriptions[status] || "Backend проверит допустимость выбранного перехода."
        : (form.elements.status.disabled ? "Нет доступных переходов." : "Выберите следующее действие.");
    const submit = document.getElementById("transition-submit");
    submit.textContent = transitionButtonLabels[status] || "Применить переход";
    submit.disabled = !status || form.elements.status.disabled || submit.dataset.busy === "true";
}

function renderTransitionControls(finding) {
    const form = document.getElementById("transition-form");
    const select = form.elements.status;
    select.replaceChildren();
    const transitions = Array.isArray(finding.available_transitions) ? finding.available_transitions : [];
    if (!transitions.length) {
        const empty = createElement("option", "", "Нет доступных переходов");
        empty.value = "";
        empty.selected = true;
        select.append(empty);
        select.disabled = true;
        updateTransitionControls();
        return;
    }

    const placeholder = createElement("option", "", "Выберите следующий статус");
    placeholder.value = "";
    placeholder.selected = true;
    placeholder.disabled = true;
    select.append(placeholder);
    transitions.forEach((status) => {
        const option = createElement("option", "", findingStatusLabel(status));
        option.value = status;
        select.append(option);
    });
    select.disabled = false;
    select.value = "";
    updateTransitionControls();
}

function renderFindingDetail(finding) {
    const container = document.getElementById("finding-detail");
    container.replaceChildren(
        detailField("Severity", finding.severity), detailField("Статус", findingStatusLabel(finding.status)),
        detailField("Asset", assetLabel(finding.asset_id)), detailField("Assigned", memberLabel(finding.assigned_to_id)),
        detailField("Protocol", finding.protocol), detailField("Port", finding.port),
        detailField("Endpoint", finding.endpoint, true), detailField("Description", finding.description, true),
        detailField("Recommendation", finding.recommendation, true), detailField("Evidence", finding.evidence, true),
        detailField("First seen", formatDate(finding.first_seen_at)), detailField("Last seen", formatDate(finding.last_seen_at)),
        detailField("Times detected", finding.times_detected), detailField("Due at", formatDate(finding.due_at)),
        detailField("Resolution reason", finding.resolution_reason, true),
        detailField("Accepted risk expires at", formatDate(finding.accepted_risk_expires_at)),
        detailField("Version", finding.version),
    );
    setText("finding-panel-title", finding.title);
    setText("finding-technical-id", finding.id);
    const deadlineForm = document.getElementById("deadline-form");
    deadlineForm.elements.due_at.value = toInputDateTime(finding.due_at);
    deadlineForm.elements.clear_deadline.checked = false;
}

function renderComments(comments) {
    const list = document.getElementById("comments-list");
    list.replaceChildren();
    comments.forEach((comment) => {
        const card = createElement("article", "item-card");
        const header = createElement("div", "item-card-header");
        header.append(createElement("strong", "", memberLabel(comment.author_id)), createElement("span", "muted", formatDate(comment.created_at)));
        card.append(header, createElement("p", "", comment.body));
        list.append(card);
    });
    if (!comments.length) list.append(createElement("p", "muted", "Комментариев пока нет."));
}

function taskActionButton(task, action, label, style = "button-secondary") {
    const button = createElement("button", `button ${style} button-small`, label);
    button.type = "button";
    button.addEventListener("click", () => performTaskAction(task.id, action, button));
    return button;
}

function canWorkTask(task, finding) {
    if (currentUserHasRole(managerRoles)) return true;
    const membership = currentMembership();
    return membership?.role === "DEVELOPER"
        && Number(task.assigned_to_id) === Number(state.user?.id)
        && Number(finding.assigned_to_id) === Number(state.user?.id);
}

function renderTasks(tasks, finding) {
    const list = document.getElementById("tasks-list");
    list.replaceChildren();
    tasks.forEach((task) => {
        const card = createElement("article", "item-card");
        const header = createElement("div", "item-card-header");
        header.append(createElement("strong", "", task.title), badge(task.status, "status", taskStatusLabel(task.status)));
        card.append(header);
        card.append(createElement("p", "", task.description || "Без описания"));
        card.append(createElement("p", "muted", `Assignee: ${memberLabel(task.assigned_to_id)} · Due: ${formatDate(task.due_at)}`));
        const actions = createElement("div", "item-actions");
        if (task.status === "OPEN" && finding.status === "ASSIGNED" && canWorkTask(task, finding)) {
            actions.append(taskActionButton(task, "start", "Начать"));
        }
        if (task.status === "IN_PROGRESS" && finding.status === "IN_PROGRESS" && canWorkTask(task, finding)) {
            actions.append(taskActionButton(task, "complete", "Завершить", "button-primary"));
        }
        if (["OPEN", "IN_PROGRESS"].includes(task.status) && currentUserHasRole(managerRoles)) {
            actions.append(taskActionButton(task, "cancel", "Отменить", "button-danger"));
        }
        if (actions.childElementCount) card.append(actions);
        list.append(card);
    });
    if (!tasks.length) list.append(createElement("p", "muted", "Remediation tasks отсутствуют."));
}

function renderFindingActionForms(finding, tasks) {
    const isManager = currentUserHasRole(managerRoles);
    const assignmentForm = document.getElementById("assignment-form");
    const deadlineForm = document.getElementById("deadline-form");
    const commentForm = document.getElementById("comment-form");
    const taskForm = document.getElementById("task-form");
    const assignmentSelect = assignmentForm.elements.assigned_to_id;
    const taskAssigneeSelect = taskForm.elements.assigned_to_id;
    renderMemberSelect(assignmentSelect);
    renderMemberSelect(taskAssigneeSelect);
    if (finding.assigned_to_id) assignmentSelect.value = String(finding.assigned_to_id);

    assignmentForm.hidden = !isManager || !["CONFIRMED", "REOPENED", "ASSIGNED", "IN_PROGRESS"].includes(finding.status);
    deadlineForm.hidden = !isManager;
    commentForm.hidden = !currentUserHasRole(commentRoles);

    const hasActiveTask = tasks.some((task) => ["OPEN", "IN_PROGRESS"].includes(task.status));
    taskForm.hidden = !isManager
        || !["CONFIRMED", "REOPENED", "ASSIGNED"].includes(finding.status)
        || hasActiveTask;
    document.getElementById("task-completion-fields").hidden = !tasks.some((task) => (
        task.status === "IN_PROGRESS"
        && finding.status === "IN_PROGRESS"
        && canWorkTask(task, finding)
    ));
}

async function refreshFindingDetail(findingId) {
    if (elements.panel.hidden || state.currentFinding?.id !== findingId) return null;
    clearErrors();
    const [finding, comments, tasks] = await Promise.all([
        apiRequest(findingDetailPath(findingId)),
        apiRequest(findingDetailPath(findingId, "comments/")),
        apiRequest(findingDetailPath(findingId, "remediation-tasks/")),
    ]);
    if (elements.panel.hidden || state.currentFinding?.id !== findingId) return null;
    state.currentFinding = finding;
    resetFindingActionForms();
    renderFindingDetail(finding);
    renderTransitionControls(finding);
    renderComments(comments);
    renderTasks(tasks, finding);
    renderFindingActionForms(finding, tasks);
    return finding;
}

async function openFinding(findingId) {
    resetFindingActionForms();
    state.currentFinding = { id: findingId };
    elements.panel.hidden = false;
    elements.backdrop.hidden = false;
    setText("finding-panel-title", "Загрузка…");
    document.getElementById("finding-detail").replaceChildren();
    document.getElementById("comments-list").replaceChildren();
    document.getElementById("tasks-list").replaceChildren();
    try {
        await refreshFindingDetail(findingId);
    } catch (error) {
        showPanelError(error);
    }
}

function closeFinding() {
    elements.panel.hidden = true;
    elements.backdrop.hidden = true;
    state.currentFinding = null;
    resetFindingActionForms();
}

function stopAllScanPolling() {
    state.pollTimers.forEach((timer) => window.clearTimeout(timer));
    state.pollTimers.clear();
}

async function refreshFindingsAfterAction() {
    state.findings = await apiRequest(projectPath("findings/"));
    renderFindings();
    renderSummary();
}

async function withActionButton(button, busyLabel, action) {
    if (!button || button.dataset.busy === "true") return false;
    const originalLabel = button.textContent;
    button.dataset.busy = "true";
    button.disabled = true;
    button.textContent = busyLabel;
    try {
        return await action();
    } finally {
        if (button.isConnected) {
            delete button.dataset.busy;
            if (button.id === "transition-submit") updateTransitionControls();
            else {
                button.textContent = originalLabel;
                button.disabled = false;
            }
        }
    }
}

async function handleFindingActionError(error, findingId) {
    if (error.status === 409) {
        try {
            await refreshFindingDetail(findingId);
        } catch (refreshError) {
            showPanelError(refreshError);
            return;
        }
        showPanelError(new ApiError("Finding была изменена другим пользователем. Данные обновлены.", 409));
        return;
    }
    showPanelError(error);
}

async function runVersionedFindingAction(endpointSuffix, method, bodyBuilder, button) {
    if (!state.currentFinding) return;
    const findingId = state.currentFinding.id;
    const findingSnapshot = state.currentFinding;
    return withActionButton(button, "Сохранение…", async () => {
        try {
            clearErrors();
            const body = bodyBuilder(findingSnapshot);
            await apiRequest(findingDetailPath(findingId, endpointSuffix), {
                method,
                body: JSON.stringify(body),
            });
            await refreshFindingDetail(findingId);
            await refreshFindingsAfterAction();
            showMessage("Finding обновлён.");
            return true;
        } catch (error) {
            await handleFindingActionError(error, findingId);
            return false;
        }
    });
}

async function performTaskAction(taskId, action, button) {
    if (!state.currentFinding) return;
    const findingId = state.currentFinding.id;
    const version = state.currentFinding.version;
    return withActionButton(button, "Сохранение…", async () => {
        try {
            clearErrors();
            const payload = { version };
            if (action === "complete") {
                const reason = document.getElementById("task-resolution-reason").value.trim();
                const comment = document.getElementById("task-completion-comment").value.trim();
                if (reason) payload.resolution_reason = reason;
                if (comment) payload.comment = comment;
            }
            await apiRequest(findingDetailPath(findingId, `remediation-tasks/${encodeURIComponent(taskId)}/${action}/`), {
                method: "POST",
                body: JSON.stringify(payload),
            });
            await refreshFindingDetail(findingId);
            await refreshFindingsAfterAction();
            showMessage(`Remediation task: ${action}.`);
            return true;
        } catch (error) {
            await handleFindingActionError(error, findingId);
            return false;
        }
    });
}

async function markNotificationRead(notificationId) {
    try {
        await apiRequest(`/api/notifications/${encodeURIComponent(notificationId)}/read/`, { method: "POST" });
        await loadNotifications();
        renderNotifications();
        renderSummary();
    } catch (error) { showGlobalError(error); }
}

async function pollScan(scanId) {
    if (state.pollTimers.has(scanId)) return;
    const scanDetailPath = projectPath(`scans/${encodeURIComponent(scanId)}/`);
    const findingsPath = projectPath("findings/");
    const poll = async () => {
        try {
            const scan = await apiRequest(scanDetailPath);
            const index = state.scans.findIndex((item) => item.id === scan.id);
            if (index >= 0) state.scans[index] = scan;
            else state.scans.unshift(scan);
            renderScans();
            renderSummary();
            document.getElementById("scan-upload-status").textContent = `Scan: ${scan.status}`;
            if (terminalScanStatuses.has(scan.status)) {
                window.clearTimeout(state.pollTimers.get(scanId));
                state.pollTimers.delete(scanId);
                state.findings = await apiRequest(findingsPath);
                renderFindings();
                renderSummary();
                return;
            }
            const timer = window.setTimeout(poll, 2000);
            state.pollTimers.set(scanId, timer);
        } catch (error) {
            state.pollTimers.delete(scanId);
            showGlobalError(error);
        }
    };
    state.pollTimers.set(scanId, window.setTimeout(poll, 2000));
}

function selectSection(section) {
    state.currentSection = section;
    document.querySelectorAll(".content-section").forEach((node) => {
        const selected = node.id === `section-${section}`;
        node.classList.toggle("active", selected);
        node.hidden = !selected;
    });
    document.querySelectorAll(".nav-item[data-section]").forEach((button) => {
        button.classList.toggle("active", button.dataset.section === section);
    });
}

function bindEvents() {
    document.querySelectorAll(".nav-item[data-section]").forEach((button) => {
        button.addEventListener("click", () => selectSection(button.dataset.section));
    });
    document.getElementById("logout-button").addEventListener("click", logout);
    document.getElementById("refresh-button").addEventListener("click", async () => {
        try { await loadAllData(); showMessage("Данные обновлены."); } catch (error) { showGlobalError(error); }
    });
    elements.organization.addEventListener("change", async () => {
        stopAllScanPolling();
        state.organization = state.organizations.find((item) => item.id === elements.organization.value) || null;
        state.project = null;
        try {
            await Promise.all([loadProjects(), loadMembers()]);
            await loadAllData();
            closeFinding();
        } catch (error) { showGlobalError(error); }
    });
    elements.project.addEventListener("change", async () => {
        stopAllScanPolling();
        state.project = state.projects.find((item) => item.id === elements.project.value) || null;
        try { await loadProjectCollections(); renderAll(); closeFinding(); } catch (error) { showGlobalError(error); }
    });
    ["finding-severity-filter", "finding-status-filter", "finding-search"].forEach((id) => {
        document.getElementById(id).addEventListener("input", renderFindings);
    });
    document.getElementById("notifications-unread-only").addEventListener("change", renderNotifications);
    document.getElementById("notifications-read-all").addEventListener("click", async () => {
        try {
            await apiRequest("/api/notifications/read-all/", { method: "POST" });
            await loadNotifications();
            renderNotifications();
            renderSummary();
        } catch (error) { showGlobalError(error); }
    });
    document.getElementById("finding-panel-close").addEventListener("click", closeFinding);
    elements.backdrop.addEventListener("click", closeFinding);
    document.querySelector("#transition-form select[name='status']").addEventListener("change", updateTransitionControls);

    document.getElementById("asset-form").addEventListener("submit", async (event) => {
        event.preventDefault();
        const form = event.currentTarget;
        const data = new FormData(form);
        const payload = {
            name: data.get("name").trim(), asset_type: data.get("asset_type"),
            identifier: data.get("identifier").trim(), criticality: data.get("criticality"),
            internet_exposed: data.get("internet_exposed") === "on", description: data.get("description").trim(),
        };
        try {
            await apiRequest(projectPath("assets/"), { method: "POST", body: JSON.stringify(payload) });
            form.reset();
            state.assets = await apiRequest(projectPath("assets/"));
            renderAssets(); renderFindings(); renderSummary();
            showMessage("Asset создан.");
        } catch (error) { showGlobalError(error); }
    });

    document.getElementById("scan-form").addEventListener("submit", async (event) => {
        event.preventDefault();
        const form = event.currentTarget;
        const fileInput = document.getElementById("scan-file");
        const file = fileInput.files[0];
        if (!file || !file.name.toLocaleLowerCase().endsWith(".json")) {
            showGlobalError(new ApiError("Выберите один JSON-файл."));
            return;
        }
        const data = new FormData();
        data.append("file", file, file.name);
        try {
            document.getElementById("scan-upload-status").textContent = "Загрузка…";
            const scan = await apiRequest(projectPath("scans/"), { method: "POST", body: data });
            state.scans.unshift(scan);
            renderScans(); renderSummary();
            form.reset();
            document.getElementById("scan-upload-status").textContent = `Scan: ${scan.status}`;
            pollScan(scan.id);
        } catch (error) { showGlobalError(error); document.getElementById("scan-upload-status").textContent = ""; }
    });

    document.getElementById("transition-form").addEventListener("submit", async (event) => {
        event.preventDefault();
        const form = event.currentTarget;
        const data = new FormData(form);
        const status = data.get("status");
        const reason = data.get("resolution_reason").trim();
        const comment = data.get("comment").trim();
        const expires = toIsoDateTime(data.get("accepted_risk_expires_at"));
        if (!status) {
            showPanelError(new ApiError("Выберите доступный переход."));
            return;
        }
        if (["FALSE_POSITIVE", "ACCEPTED_RISK"].includes(status) && !reason) {
            showPanelError(new ApiError("Укажите причину решения."));
            return;
        }
        if (status === "ACCEPTED_RISK" && (!expires || new Date(expires).getTime() <= Date.now())) {
            showPanelError(new ApiError("Дата принятия риска должна находиться в будущем."));
            return;
        }
        await runVersionedFindingAction("transition/", "POST", (fresh) => {
            const payload = { status, version: fresh.version };
            if (["FALSE_POSITIVE", "ACCEPTED_RISK"].includes(status)) payload.resolution_reason = reason;
            if (comment) payload.comment = comment;
            if (status === "ACCEPTED_RISK") payload.accepted_risk_expires_at = expires;
            return payload;
        }, document.getElementById("transition-submit"));
    });
    document.getElementById("assignment-form").addEventListener("submit", async (event) => {
        event.preventDefault();
        const assignedTo = Number(new FormData(event.currentTarget).get("assigned_to_id"));
        await runVersionedFindingAction(
            "assign/",
            "POST",
            (fresh) => ({ assigned_to_id: assignedTo, version: fresh.version }),
            event.currentTarget.querySelector("button[type='submit']"),
        );
    });
    document.getElementById("deadline-form").addEventListener("submit", async (event) => {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        const clear = data.get("clear_deadline") === "on";
        const dueAt = clear ? null : toIsoDateTime(data.get("due_at"));
        if (!clear && !dueAt) { showPanelError(new ApiError("Укажите deadline или выберите очистку.")); return; }
        await runVersionedFindingAction(
            "deadline/",
            "PATCH",
            (fresh) => ({ due_at: dueAt, version: fresh.version }),
            event.currentTarget.querySelector("button[type='submit']"),
        );
    });
    document.getElementById("comment-form").addEventListener("submit", async (event) => {
        event.preventDefault();
        if (!state.currentFinding) return;
        const form = event.currentTarget;
        const body = new FormData(form).get("body").trim();
        const findingId = state.currentFinding.id;
        const button = form.querySelector("button[type='submit']");
        await withActionButton(button, "Сохранение…", async () => {
            try {
                await apiRequest(findingDetailPath(findingId, "comments/"), { method: "POST", body: JSON.stringify({ body }) });
                await refreshFindingDetail(findingId);
                showMessage("Комментарий добавлен.");
            } catch (error) {
                await handleFindingActionError(error, findingId);
            }
        });
    });
    document.getElementById("task-form").addEventListener("submit", async (event) => {
        event.preventDefault();
        const form = event.currentTarget;
        const data = new FormData(form);
        await runVersionedFindingAction("remediation-tasks/", "POST", (fresh) => {
            const payload = {
                assigned_to_id: Number(data.get("assigned_to_id")), title: data.get("title").trim(),
                description: data.get("description").trim(), version: fresh.version,
            };
            const dueAt = toIsoDateTime(data.get("due_at"));
            if (dueAt) payload.due_at = dueAt;
            return payload;
        }, form.querySelector("button[type='submit']"));
    });
}

async function initialize() {
    if (!getAccessToken()) {
        redirectToLogin();
        return;
    }
    bindEvents();
    try {
        state.user = await apiRequest("/api/auth/me/");
        elements.user.textContent = state.user.email ? `${state.user.username} · ${state.user.email}` : state.user.username;
        state.organizations = await apiRequest("/api/organizations/");
        fillSelect(elements.organization, state.organizations, (item) => item.name, "Нет доступных организаций");
        state.organization = state.organizations[0] || null;
        if (state.organization) elements.organization.value = state.organization.id;
        await Promise.all([loadProjects(), loadMembers()]);
        await loadAllData();
    } catch (error) {
        showGlobalError(error);
    }
}

initialize();
