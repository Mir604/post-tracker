let state = {
    currentPage: 'feed',
    sources: [],
    items: [],
    folderItems: [],
    readLaterItems: [],
    folders: [],
    tasks: [],
    platformCredentials: [],
    currentFilter: {
        query: '',
        source_id: '',
        platform: '',
        status: '',
        start_date: '',
        end_date: ''
    },
    currentActionItemId: null,
    currentDetailItemId: null,
    currentDetailItem: null,
    taskPollTimer: null
};

const PAGE_SIZE = 100;
const itemPages = {
    feed: {offset: 0, total: 0, request: 0, loaded: false, loading: false},
    readlater: {offset: 0, total: 0, request: 0, loaded: false, loading: false}
};
let detailRequest = 0;
let folderRequest = 0;

const FEED_GROUP_COLLAPSE_STORAGE_KEY = 'feed-group-collapse-state';
const t = (key, params = {}) => window.I18n ? window.I18n.t(key, params) : key;
const getLocale = () => window.I18n ? window.I18n.getLanguage() : 'en-US';
const datePickerState = {
    input: null,
    panel: null,
    viewDate: null
};

const els = {
    filterPlatform: document.getElementById('filter-platform'),
    filterSource: document.getElementById('filter-source'),
    filterStatus: document.getElementById('filter-status'),
    resultsContainer: document.getElementById('feed-results'),
    searchInput: document.getElementById('search-input'),
    btnSearch: document.getElementById('btn-search'),
    filterStart: document.getElementById('filter-start'),
    filterEnd: document.getElementById('filter-end'),
    btnSyncAll: document.getElementById('btn-sync-all'),
    btnThemeToggle: document.getElementById('btn-theme-toggle'),
    modalAdd: document.getElementById('modal-add'),
    inputSourcePlatform: document.getElementById('input-source-platform'),
    inputUrl: document.getElementById('input-source-url'),
    inputAddCookie: document.getElementById('input-add-cookie'),
    btnSubmitAdd: document.getElementById('btn-submit-add'),
    modalConfig: document.getElementById('modal-config'),
    inputConfigId: document.getElementById('input-config-cid'),
    inputConfigCookie: document.getElementById('input-config-cookie'),
    clearConfigCookie: document.getElementById('clear-config-cookie'),
    selectSyncMode: document.getElementById('select-sync-mode'),
    customSyncFields: document.getElementById('custom-sync-fields'),
    inputDelayMin: document.getElementById('input-delay-min'),
    inputDelayMax: document.getElementById('input-delay-max'),
    inputMaxPages: document.getElementById('input-max-pages'),
    inputDownloadPath: document.getElementById('input-download-path'),
    btnSubmitConfig: document.getElementById('btn-submit-config'),
    modalItemDetails: document.getElementById('modal-item-details'),
    readlaterContainer: document.getElementById('readlater-results'),
    readlaterCount: document.getElementById('readlater-count'),
    folderListContainer: document.getElementById('folder-list-container'),
    folderResults: document.getElementById('folder-results'),
    folderItemsTitle: document.getElementById('folder-items-title'),
    btnNewFolder: document.getElementById('btn-new-folder'),
    sourcesTableBody: document.getElementById('sources-table-body'),
    lastSyncTime: document.getElementById('last-sync-time')
};

document.addEventListener('DOMContentLoaded', () => {
    if (window.I18n) window.I18n.applyTranslations();
    initTheme();
    loadSources();
    loadFolders();
    loadPlatformCredentials();
    loadProxySettings();
    performSearch();
    setupNavigation();
    setupEventListeners();
    setupLanguageSwitcher();
});

document.addEventListener('posttracker:languagechange', refreshLocalizedUi);

function setupLanguageSwitcher() {
    const selector = document.getElementById('setting-language-select');
    if (!selector || !window.I18n) return;
    selector.value = window.I18n.getLanguage();
    selector.addEventListener('change', event => window.I18n.setLanguage(event.target.value));
}

function refreshLocalizedUi() {
    if (window.I18n) window.I18n.applyTranslations();
    updateThemePageButton();
    updateSourceFilter();
    updateLastSyncSummary();
    renderFoldersSidebar();
    renderPlatformCredentials();
    refreshOpenDatePicker();
    renderFeedGroups();
    updatePagination('feed');
    if (state.currentPage === 'sources') renderSourcesTable();
    if (state.currentPage === 'readlater') {
        renderReadLaterRows();
        updatePagination('readlater');
    }
    if (state.currentPage === 'folders') renderFlatItems(state.folderItems, els.folderResults, true);
    if (state.currentPage === 'tasks') renderTaskCenter();
    if (state.currentDetailItem && !els.modalItemDetails.classList.contains('hidden')) {
        renderItemDetails(state.currentDetailItem);
    }
}

function setupNavigation() {
    document.querySelectorAll('#main-nav .nav-item').forEach(item => {
        item.addEventListener('click', (event) => {
            const page = event.currentTarget.getAttribute('data-page');
            if (!page) return;
            document.querySelectorAll('#main-nav .nav-item').forEach(nav => nav.classList.remove('active'));
            event.currentTarget.classList.add('active');
            state.currentPage = page;

            document.querySelectorAll('.page-view').forEach(view => view.classList.add('hidden'));
            const targetPage = document.getElementById(`page-${page}`);
            if (targetPage) targetPage.classList.remove('hidden');

            if (page === 'readlater') renderReadLater();
            if (page === 'feed') loadItemPage('feed');
            if (page === 'sources') renderSourcesTable();
            if (page === 'tasks') loadTasks();
            if (page !== 'tasks') stopTaskPolling();
        });
    });

    document.querySelectorAll('#settings-nav .nav-item').forEach(item => {
        item.addEventListener('click', (event) => {
            const setting = event.currentTarget.getAttribute('data-setting');
            document.querySelectorAll('#settings-nav .nav-item').forEach(nav => nav.classList.remove('active'));
            event.currentTarget.classList.add('active');
            document.querySelectorAll('.setting-section').forEach(section => section.classList.add('hidden'));
            const targetSection = document.getElementById(`setting-${setting}`);
            if (targetSection) targetSection.classList.remove('hidden');
            if (setting === 'credentials') loadPlatformCredentials();
            if (setting === 'network') loadProxySettings();
        });
    });
}

function setupEventListeners() {
    for (const view of Object.keys(itemPages)) {
        const pager = document.getElementById(`${view}-pagination`);
        pager.addEventListener('click', event => {
            const button = event.target.closest('button[data-step]');
            if (!button || button.disabled) return;
            const offset = itemPages[view].offset + Number(button.dataset.step) * PAGE_SIZE;
            loadItemPage(view, offset);
        });
    }
    els.clearConfigCookie.addEventListener('change', () => {
        els.inputConfigCookie.disabled = els.clearConfigCookie.checked;
    });
    if (els.btnSearch) els.btnSearch.addEventListener('click', performSearch);
    if (els.searchInput) els.searchInput.addEventListener('keypress', event => {
        if (event.key === 'Enter') performSearch();
    });
    if (els.filterPlatform) els.filterPlatform.addEventListener('change', performSearch);
    if (els.filterSource) els.filterSource.addEventListener('change', performSearch);
    if (els.filterStatus) els.filterStatus.addEventListener('change', performSearch);
    if (els.filterStart) els.filterStart.addEventListener('change', performSearch);
    if (els.filterEnd) els.filterEnd.addEventListener('change', performSearch);
    setupLocalizedDateInput(els.filterStart);
    setupLocalizedDateInput(els.filterEnd);
    document.addEventListener('click', handleDatePickerOutsideClick);
    document.addEventListener('keydown', handleDatePickerKeydown);
    window.addEventListener('resize', closeLocalizedDatePicker);
    if (els.btnSyncAll) els.btnSyncAll.addEventListener('click', syncAll);
    if (els.btnThemeToggle) els.btnThemeToggle.addEventListener('click', toggleTheme);
    if (els.btnSubmitAdd) els.btnSubmitAdd.addEventListener('click', addSource);
    if (els.btnSubmitConfig) els.btnSubmitConfig.addEventListener('click', submitConfig);
    if (els.btnNewFolder) els.btnNewFolder.addEventListener('click', createFolder);

    if (els.selectSyncMode) {
        els.selectSyncMode.addEventListener('change', event => {
            if (event.target.value === 'custom') els.customSyncFields.classList.remove('hidden');
            else els.customSyncFields.classList.add('hidden');
        });
    }

    const btnPageTheme = document.getElementById('btn-page-theme-toggle');
    if (btnPageTheme) {
        btnPageTheme.addEventListener('click', () => {
            toggleTheme();
            updateThemePageButton();
        });
        updateThemePageButton();
    }

    const inputGlobalDl = document.getElementById('setting-global-dl-path');
    const btnSaveDl = document.getElementById('btn-save-dl-path');
    if (inputGlobalDl && btnSaveDl) {
        fetch('/api/settings/global_download_path')
            .then(response => response.json())
            .then(json => {
                if (json.status === 'success' && json.data.value) inputGlobalDl.value = json.data.value;
            })
            .catch(() => {});

        btnSaveDl.addEventListener('click', async () => {
            const path = inputGlobalDl.value.trim();
            try {
                const response = await fetch('/api/settings', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({key: 'global_download_path', value: path})
                });
                if (response.ok) showToast(t('toast.pathSaved'), 'success');
            } catch (error) {
                showToast(t('toast.saveFailed'), 'error');
            }
        });
    }

    const btnSavePlatformCredential = document.getElementById('btn-save-platform-credential');
    if (btnSavePlatformCredential) {
        btnSavePlatformCredential.addEventListener('click', submitPlatformCredential);
    }

    const btnExportDb = document.getElementById('btn-export-db');
    if (btnExportDb) {
        btnExportDb.addEventListener('click', exportDatabase);
    }

    const btnSaveProxy = document.getElementById('btn-save-proxy');
    if (btnSaveProxy) {
        btnSaveProxy.addEventListener('click', saveProxySettings);
    }
}

function setupLocalizedDateInput(input) {
    if (!input) return;
    input.readOnly = true;
    input.setAttribute('aria-haspopup', 'dialog');
    input.addEventListener('focus', () => openLocalizedDatePicker(input));
    input.addEventListener('click', event => {
        event.stopPropagation();
        openLocalizedDatePicker(input);
    });
    input.addEventListener('keydown', event => {
        if (event.key === 'Enter' || event.key === ' ' || event.key === 'ArrowDown') {
            event.preventDefault();
            openLocalizedDatePicker(input);
        }
    });
}

function openLocalizedDatePicker(input) {
    const selectedDate = parseDateInputValue(input.value);
    const today = new Date();
    datePickerState.input = input;
    datePickerState.viewDate = selectedDate
        ? new Date(selectedDate.getFullYear(), selectedDate.getMonth(), 1)
        : new Date(today.getFullYear(), today.getMonth(), 1);
    ensureLocalizedDatePicker();
    renderLocalizedDatePicker();
    positionLocalizedDatePicker();
}

function ensureLocalizedDatePicker() {
    if (datePickerState.panel) return;
    const panel = document.createElement('div');
    panel.className = 'localized-date-picker';
    panel.setAttribute('role', 'dialog');
    panel.addEventListener('click', event => {
        event.stopPropagation();
        const button = event.target.closest('button');
        if (!button) return;
        const action = button.dataset.datePickerAction;
        if (action === 'previous') {
            datePickerState.viewDate.setMonth(datePickerState.viewDate.getMonth() - 1);
            renderLocalizedDatePicker();
            return;
        }
        if (action === 'next') {
            datePickerState.viewDate.setMonth(datePickerState.viewDate.getMonth() + 1);
            renderLocalizedDatePicker();
            return;
        }
        if (action === 'clear') {
            selectLocalizedDate('');
            return;
        }
        if (action === 'today') {
            selectLocalizedDate(formatDateInputValue(new Date()));
            return;
        }
        if (button.dataset.date) selectLocalizedDate(button.dataset.date);
    });
    document.body.appendChild(panel);
    datePickerState.panel = panel;
}

function renderLocalizedDatePicker() {
    if (!datePickerState.panel || !datePickerState.viewDate || !datePickerState.input) return;
    const year = datePickerState.viewDate.getFullYear();
    const month = datePickerState.viewDate.getMonth();
    const firstWeekday = new Date(year, month, 1).getDay();
    const daysInMonth = new Date(year, month + 1, 0).getDate();
    const selectedValue = datePickerState.input.value;
    const todayValue = formatDateInputValue(new Date());
    const monthTitle = new Intl.DateTimeFormat(getLocale(), {year: 'numeric', month: 'long'}).format(datePickerState.viewDate);
    const weekdayKeys = ['weekdaySun', 'weekdayMon', 'weekdayTue', 'weekdayWed', 'weekdayThu', 'weekdayFri', 'weekdaySat'];
    const weekdays = weekdayKeys.map(key => `<span>${escapeHtml(t(`feed.${key}`))}</span>`).join('');
    let days = '';
    for (let index = 0; index < firstWeekday; index += 1) {
        days += '<span class="localized-date-picker-empty"></span>';
    }
    for (let day = 1; day <= daysInMonth; day += 1) {
        const date = new Date(year, month, day);
        const value = formatDateInputValue(date);
        const classes = [
            'localized-date-picker-day',
            value === selectedValue ? 'selected' : '',
            value === todayValue ? 'today' : ''
        ].filter(Boolean).join(' ');
        const label = date.toLocaleDateString(getLocale(), {year: 'numeric', month: 'long', day: 'numeric'});
        days += `<button type="button" class="${classes}" data-date="${value}" aria-label="${escapeHtml(label)}">${day}</button>`;
    }
    datePickerState.panel.innerHTML = `
        <div class="localized-date-picker-header">
            <strong>${escapeHtml(monthTitle)}</strong>
            <div class="localized-date-picker-nav">
                <button type="button" data-date-picker-action="previous" title="${escapeHtml(t('feed.previousMonth'))}" aria-label="${escapeHtml(t('feed.previousMonth'))}">‹</button>
                <button type="button" data-date-picker-action="next" title="${escapeHtml(t('feed.nextMonth'))}" aria-label="${escapeHtml(t('feed.nextMonth'))}">›</button>
            </div>
        </div>
        <div class="localized-date-picker-weekdays">${weekdays}</div>
        <div class="localized-date-picker-days">${days}</div>
        <div class="localized-date-picker-footer">
            <button type="button" data-date-picker-action="clear">${escapeHtml(t('feed.clearDate'))}</button>
            <button type="button" data-date-picker-action="today">${escapeHtml(t('feed.todayDate'))}</button>
        </div>
    `;
}

function positionLocalizedDatePicker() {
    if (!datePickerState.panel || !datePickerState.input) return;
    const rect = datePickerState.input.getBoundingClientRect();
    const panel = datePickerState.panel;
    const maxLeft = Math.max(8, window.innerWidth - panel.offsetWidth - 8);
    const left = Math.min(Math.max(8, rect.left), maxLeft);
    const preferredTop = rect.bottom + 6;
    const top = preferredTop + panel.offsetHeight <= window.innerHeight - 8
        ? preferredTop
        : Math.max(8, rect.top - panel.offsetHeight - 6);
    panel.style.left = `${left}px`;
    panel.style.top = `${top}px`;
}

function refreshOpenDatePicker() {
    if (!datePickerState.panel) return;
    renderLocalizedDatePicker();
    positionLocalizedDatePicker();
}

function selectLocalizedDate(value) {
    if (!datePickerState.input) return;
    const input = datePickerState.input;
    input.value = value;
    closeLocalizedDatePicker();
    input.dispatchEvent(new Event('change', {bubbles: true}));
}

function closeLocalizedDatePicker() {
    if (datePickerState.panel) datePickerState.panel.remove();
    datePickerState.input = null;
    datePickerState.panel = null;
    datePickerState.viewDate = null;
}

function handleDatePickerOutsideClick(event) {
    if (!datePickerState.panel || !datePickerState.input) return;
    if (datePickerState.panel.contains(event.target) || event.target === datePickerState.input) return;
    closeLocalizedDatePicker();
}

function handleDatePickerKeydown(event) {
    if (event.key === 'Escape') closeLocalizedDatePicker();
}

function parseDateInputValue(value) {
    const match = String(value || '').match(/^(\d{4})-(\d{2})-(\d{2})$/);
    if (!match) return null;
    const date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
    return Number.isNaN(date.getTime()) ? null : date;
}

function formatDateInputValue(date) {
    return [
        date.getFullYear(),
        String(date.getMonth() + 1).padStart(2, '0'),
        String(date.getDate()).padStart(2, '0')
    ].join('-');
}

async function loadProxySettings() {
    const enabledInput = document.getElementById('proxy-enabled');
    const urlInput = document.getElementById('proxy-url');
    const scopeInput = document.getElementById('proxy-scope');
    if (!enabledInput || !urlInput || !scopeInput) return;
    try {
        const response = await fetch('/api/proxy-settings');
        const json = await response.json();
        if (!response.ok || json.status !== 'success') {
            throw new Error(json.detail || t('toast.proxyLoadFailed'));
        }
        const settings = json.data || {};
        enabledInput.checked = Boolean(settings.enabled);
        urlInput.value = settings.url || '';
        scopeInput.value = settings.scope || 'all';
    } catch (error) {
        showToast(error.message || t('toast.proxyLoadFailed'), 'error');
    }
}

async function saveProxySettings() {
    const enabledInput = document.getElementById('proxy-enabled');
    const urlInput = document.getElementById('proxy-url');
    const scopeInput = document.getElementById('proxy-scope');
    const button = document.getElementById('btn-save-proxy');
    if (!enabledInput || !urlInput || !scopeInput || !button) return;

    button.disabled = true;
    try {
        const response = await fetch('/api/proxy-settings', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                enabled: enabledInput.checked,
                url: urlInput.value.trim(),
                scope: scopeInput.value
            })
        });
        const json = await response.json();
        if (!response.ok || json.status !== 'success') {
            throw new Error(json.detail || t('toast.proxySaveFailed'));
        }
        const settings = json.data || {};
        enabledInput.checked = Boolean(settings.enabled);
        urlInput.value = settings.url || '';
        scopeInput.value = settings.scope || 'all';
        showToast(t('toast.proxySaved'), 'success');
    } catch (error) {
        showToast(error.message || t('toast.proxySaveFailed'), 'error');
    } finally {
        button.disabled = false;
    }
}

async function loadPlatformCredentials() {
    const container = document.getElementById('platform-credential-list');
    if (!container) return;
    container.innerHTML = `<div class="template-subpanel text-dim">${escapeHtml(t('settings.credentialsLoading'))}</div>`;
    try {
        const response = await fetch('/api/platform-credentials');
        const json = await response.json();
        if (!response.ok || json.status !== 'success') {
            throw new Error(json.detail || t('toast.credentialsLoadFailed'));
        }
        state.platformCredentials = json.data || [];
        renderPlatformCredentials();
    } catch (error) {
        container.innerHTML = `<div class="template-subpanel template-error-line">${escapeHtml(t('toast.credentialsLoadFailed'))}</div>`;
    }
}

function renderPlatformCredentials() {
    const container = document.getElementById('platform-credential-list');
    if (!container) return;
    if (!state.platformCredentials.length) {
        container.innerHTML = `<div class="template-subpanel text-dim">${escapeHtml(t('credential.empty'))}</div>`;
        return;
    }

    container.innerHTML = state.platformCredentials.map(credential => {
        const statusHtml = credential.configured
            ? `<span class="template-status template-status-success"><i></i>${escapeHtml(t('sources.credentialConfigured'))}</span>`
            : `<span class="template-status template-status-muted"><i></i>${escapeHtml(t('sources.credentialNotConfigured'))}</span>`;
        const updatedAt = credential.updated_at ? `<span class="text-dim text-sm">${escapeHtml(t('credential.updatedAt', {time: formatSyncTime(credential.updated_at)}))}</span>` : '';
        return `
            <div class="template-subpanel platform-credential-card">
                <div class="template-card-header">
                    <div class="template-card-title-row">
                        <span class="feed-card-platform">${escapeHtml(credential.label || credential.platform)}</span>
                        ${statusHtml}
                        <span class="text-dim text-sm">${escapeHtml(t('credential.type', {type: credential.credential_label || credential.auth_type || 'Cookie / Token'}))}</span>
                        ${updatedAt}
                    </div>
                    <div class="template-actions">
                        <button class="btn btn-outline template-mini-btn" onclick="openPlatformCredentialModal('${escapeHtml(credential.platform)}')">${escapeHtml(t('common.edit'))}</button>
                        <button class="btn btn-outline template-mini-btn" onclick="clearPlatformCredential('${escapeHtml(credential.platform)}')" ${credential.configured ? '' : 'disabled'}>${escapeHtml(t('common.clear'))}</button>
                    </div>
                </div>
                <p class="text-sm text-dim">${escapeHtml(getCredentialDescription(credential))}</p>
                <p class="text-sm text-dim template-meta-line">${escapeHtml(t('credential.priority'))}</p>
            </div>
        `;
    }).join('');
}

function getCredentialDescription(credential) {
    if (credential.platform === 'patreon') {
        return t('credential.patreonDescription');
    }
    return t('credential.platformOnly');
}

window.openPlatformCredentialModal = async (platform) => {
    const modal = document.getElementById('modal-platform-credential');
    const title = document.getElementById('platform-credential-title');
    const description = document.getElementById('platform-credential-description');
    const label = document.getElementById('platform-credential-label');
    const platformInput = document.getElementById('input-platform-credential-platform');
    const credentialInput = document.getElementById('input-platform-credential-value');
    if (!modal || !title || !description || !label || !platformInput || !credentialInput) return;

    platformInput.value = platform;
    credentialInput.value = '';
    title.textContent = t('credential.edit');
    description.textContent = t('settings.credentialsLoading');
    modal.classList.remove('hidden');

    try {
        const response = await fetch(`/api/platform-credentials/${encodeURIComponent(platform)}`);
        const json = await response.json();
        if (!response.ok || json.status !== 'success') {
            throw new Error(json.detail || t('toast.credentialsLoadFailed'));
        }
        const credential = json.data;
        title.textContent = `${t('credential.edit')}: ${credential.label || credential.platform}`;
        description.textContent = getCredentialDescription(credential);
        label.textContent = credential.credential_label || 'Cookie / Token';
        credentialInput.value = credential.credential || '';
    } catch (error) {
        description.textContent = error.message || t('toast.credentialsLoadFailed');
    }
};

async function submitPlatformCredential() {
    const platform = document.getElementById('input-platform-credential-platform').value;
    const credential = document.getElementById('input-platform-credential-value').value.trim();
    if (!platform) return;
    if (!credential) {
        showToast(t('toast.credentialsRequired'), 'warning');
        return;
    }

    const button = document.getElementById('btn-save-platform-credential');
    button.disabled = true;
    try {
        const response = await fetch(`/api/platform-credentials/${encodeURIComponent(platform)}`, {
            method: 'PUT',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({credential})
        });
        const json = await response.json();
        if (!response.ok || json.status !== 'success') {
            throw new Error(json.detail || t('toast.credentialsSaveFailed'));
        }
        closeModal('modal-platform-credential');
        showToast(t('toast.credentialsSaved'), 'success');
        await loadPlatformCredentials();
    } catch (error) {
        showToast(error.message || t('toast.credentialsSaveFailed'), 'error');
    } finally {
        button.disabled = false;
    }
}

window.clearPlatformCredential = async (platform) => {
    if (!confirm(t('toast.credentialsClearConfirm'))) return;
    try {
        const response = await fetch(`/api/platform-credentials/${encodeURIComponent(platform)}`, {method: 'DELETE'});
        const json = await response.json();
        if (!response.ok || json.status !== 'success') {
            throw new Error(json.detail || t('toast.credentialsClearFailed'));
        }
        showToast(t('toast.credentialsCleared'), 'success');
        await loadPlatformCredentials();
    } catch (error) {
        showToast(error.message || t('toast.credentialsClearFailed'), 'error');
    }
};

function exportDatabase() {
    window.location.href = '/api/database/export';
}

async function loadSources() {
    try {
        const response = await fetch('/api/sources');
        const json = await response.json();
        if (json.status === 'success') {
            state.sources = json.data;
            updateSourceFilter();
            updateLastSyncSummary();
            if (state.currentPage === 'sources') renderSourcesTable();
        }
    } catch (error) {
        showToast(t('toast.sourcesLoadFailed'), 'error');
    }
}

function updatePagination(view) {
    const pager = document.getElementById(`${view}-pagination`);
    const page = itemPages[view];
    pager.classList.toggle('hidden', !page.loaded || page.total <= PAGE_SIZE);
    pager.querySelector('[data-step="-1"]').disabled = page.loading || page.offset === 0;
    pager.querySelector('[data-step="1"]').disabled = page.loading || page.offset + PAGE_SIZE >= page.total;
    pager.querySelector('.page-range').textContent = t('common.pageRange', {
        first: page.total ? page.offset + 1 : 0,
        last: Math.min(page.offset + PAGE_SIZE, page.total),
        total: page.total
    });
}

async function loadItemPage(view, offset = itemPages[view].offset) {
    const page = itemPages[view];
    const request = ++page.request;
    const isFeed = view === 'feed';
    const container = isFeed ? els.resultsContainer : els.readlaterContainer;
    const filter = isFeed ? state.currentFilter : {status: 'later'};
    page.loading = true;
    updatePagination(view);
    try {
        const response = await fetch('/api/items/search', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({...filter, limit: PAGE_SIZE, offset})
        });
        const json = await response.json();
        if (request !== page.request) return;
        if (!response.ok || json.status !== 'success') throw new Error(json.detail || t('toast.itemsLoadFailed'));
        if (offset > 0 && offset >= json.total) {
            const lastPage = Math.max(0, Math.ceil(json.total / PAGE_SIZE) - 1);
            return loadItemPage(view, lastPage * PAGE_SIZE);
        }
        const pageChanged = !page.loaded || page.offset !== offset;
        Object.assign(page, {offset, total: json.total, loaded: true});
        if (isFeed) {
            state.items = json.data;
            renderFeedGroups();
        } else {
            state.readLaterItems = json.data;
            renderReadLaterRows();
        }
        if (pageChanged) container.scrollTop = 0;
    } catch (error) {
        if (request !== page.request) return;
        showToast(error.message || t('toast.searchFailed'), 'error');
        if (!page.loaded) {
            container.innerHTML = getEmptyStateHtml(t('toast.retry'));
        }
    } finally {
        if (request === page.request) {
            page.loading = false;
            updatePagination(view);
        }
    }
}

async function loadFolders() {
    try {
        const response = await fetch('/api/folders');
        const json = await response.json();
        if (json.status === 'success') {
            state.folders = json.data;
            renderFoldersSidebar();
        }
    } catch (error) {}
}

async function syncAll() {
    setSyncButtonsLoading(true);
    showToast(t('toast.syncAllStarting'), 'info');
    state.sources = state.sources.map(source => ({
        ...source,
        last_sync_status: 'syncing',
        last_sync_error: null
    }));
    updateLastSyncSummary();
    if (state.currentPage === 'sources') renderSourcesTable();

    if (state.currentPage === 'tasks') renderTaskCenterLoading();

    try {
        const response = await fetch('/api/sync', { method: 'POST' });
        const json = await response.json();
        if (response.ok && json.status === 'success') {
            const results = json.data || {};
            const resultList = Object.values(results);
            const successCount = resultList.filter(item => item.status === 'success').length;
            const failedCount = resultList.filter(item => item.status === 'failed').length;
            const changedCount = resultList.reduce((total, item) => total + (item.changed_items_count ?? item.new_items_count ?? 0), 0);
            showToast(t('toast.syncAllDone', {success: successCount, failed: failedCount}), failedCount > 0 ? 'warning' : 'success');
            performSearch();
            await loadSources();
        } else {
            await loadSources();
        }
    } catch (error) {
        showToast(t('toast.syncRequestFailed'), 'error');
        await loadSources();
    } finally {
        if (state.currentPage === 'tasks') await loadTasks();
        setSyncButtonsLoading(false);
    }
}

function setSyncButtonsLoading(isLoading) {
    [els.btnSyncAll, els.btnSyncTop].filter(Boolean).forEach(button => {
        button.disabled = isLoading;
        button.innerHTML = isLoading
            ? `<span class="spin">🔄</span> ${escapeHtml(t('common.syncing'))}`
            : `<span class="icon">🔄</span> ${escapeHtml(t('common.sync'))}`;
    });
}

async function addSource() {
    const platform = els.inputSourcePlatform.value;
    const value = els.inputUrl.value.trim();
    const credential = els.inputAddCookie.value.trim();
    if (!value) return;

    els.btnSubmitAdd.disabled = true;
    els.btnSubmitAdd.innerHTML = `<span class="spin">🔄</span> ${escapeHtml(t('toast.parsing'))}`;

    try {
        const response = await fetch('/api/sources', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({url_or_name: value, platform, credential: credential || null})
        });
        const json = await response.json();
        if (response.ok && json.status === 'success') {
            showToast(t('toast.addedSource', {name: json.data.name}), 'success');
            closeModal('modal-add');
            els.inputSourcePlatform.value = 'patreon';
            els.inputUrl.value = '';
            els.inputAddCookie.value = '';
            await loadSources();
        } else {
            showToast(json.detail || t('toast.addFailed'), 'error');
        }
    } catch (error) {
        showToast(t('toast.requestFailed'), 'error');
    } finally {
        els.btnSubmitAdd.disabled = false;
        els.btnSubmitAdd.textContent = t('add.confirm');
    }
}

async function submitConfig() {
    const sourceId = els.inputConfigId.value;
    const credential = els.inputConfigCookie.value.trim();

    const configData = {
        sync_mode: els.selectSyncMode.value,
        custom_delay_min: parseFloat(els.inputDelayMin.value) || 1.0,
        custom_delay_max: parseFloat(els.inputDelayMax.value) || 3.0,
        custom_max_pages: parseInt(els.inputMaxPages.value) || 5,
        download_path: els.inputDownloadPath.value.trim() || null
    };
    if (els.clearConfigCookie.checked) configData.credential = '';
    else if (credential) configData.credential = credential;

    els.btnSubmitConfig.disabled = true;
    els.btnSubmitConfig.innerHTML = `<span class="spin">🔄</span> ${escapeHtml(t('toast.saving'))}`;

    try {
        const response = await fetch(`/api/sources/${encodeURIComponent(sourceId)}/config`, {
            method: 'PUT',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(configData)
        });
        const json = await response.json();
        if (!response.ok || json.status !== 'success') throw new Error(json.detail || t('toast.saveFailed'));
        closeModal('modal-config');
        showToast(t('toast.configSaved'), 'success');
        await loadSources();
    } catch (error) {
        showToast(error.message || t('toast.requestFailed'), 'error');
    } finally {
        els.btnSubmitConfig.disabled = false;
        els.btnSubmitConfig.textContent = t('config.save');
    }
}

function performSearch() {
    if (!els.searchInput) return;
    state.currentFilter = {
        query: els.searchInput.value.trim(),
        source_id: els.filterSource.value,
        platform: els.filterPlatform.value === 'all' ? '' : els.filterPlatform.value,
        status: els.filterStatus.value === 'all' ? '' : els.filterStatus.value,
        start_date: els.filterStart.value,
        end_date: els.filterEnd.value
    };
    state.items = [];
    Object.assign(itemPages.feed, {offset: 0, total: 0, loaded: false});
    if (els.resultsContainer) els.resultsContainer.innerHTML = '<div class="skeleton-text" style="width: 100%; height: 280px;"></div>';
    return loadItemPage('feed', 0);
}

function updateSourceFilter() {
    if (!els.filterSource) return;
    const currentValue = els.filterSource.value;
    els.filterSource.innerHTML = `<option value="">${escapeHtml(t('common.all'))}</option>` +
        state.sources.map(source => `<option value="${escapeHtml(source.id)}">${escapeHtml(source.name)}</option>`).join('');
    els.filterSource.value = currentValue;
}

function updateLastSyncSummary() {
    if (!els.lastSyncTime) return;
    if (state.sources.some(source => source.last_sync_status === 'syncing')) {
        els.lastSyncTime.textContent = t('common.syncing');
        return;
    }
    const latest = state.sources
        .map(source => source.last_sync_at)
        .filter(Boolean)
        .sort()
        .at(-1);
    els.lastSyncTime.textContent = latest ? formatSyncTime(latest) : t('common.neverSynced');
}

function formatSyncTime(value) {
    if (!value) return t('common.neverSynced');
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return String(value);
    return date.toLocaleString(getLocale());
}

function formatRelativeTime(value) {
    if (!value) return t('time.unknown');
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return String(value);
    const diffSeconds = Math.max(0, Math.floor((Date.now() - date.getTime()) / 1000));
    if (diffSeconds < 60) return t('time.justNow');
    const diffMinutes = Math.floor(diffSeconds / 60);
    if (diffMinutes < 60) return t('time.minutesAgo', {count: diffMinutes});
    const diffHours = Math.floor(diffMinutes / 60);
    if (diffHours < 24) return t('time.hoursAgo', {count: diffHours});
    const diffDays = Math.floor(diffHours / 24);
    if (diffDays < 7) return t('time.daysAgo', {count: diffDays});
    return date.toLocaleDateString(getLocale());
}

function renderSourceSyncStatus(source) {
    const status = source.last_sync_status || 'never';
    const labels = {
        never: [t('common.neverSynced'), 'muted'],
        syncing: [t('common.syncing'), 'warning'],
        success: [t('sources.statusNormal'), 'success'],
        failed: [t('sources.statusFailed'), 'danger']
    };
    const [label, tone] = labels[status] || [status, 'muted'];
    return `<span class="template-status template-status-${tone}"><i></i>${escapeHtml(label)}</span>`;
}

function truncateText(value, maxLength) {
    const text = String(value ?? '');
    if (text.length <= maxLength) return text;
    return text.slice(0, maxLength - 1) + '…';
}

function getItemSummary(item, maxLength = 140) {
    const raw = item.summary || item.content || '';
    const text = String(raw).replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();
    return truncateText(text, maxLength);
}

function getPlatformMark(platform) {
    const normalized = String(platform || '').toLowerCase();
    if (normalized === 'patreon') return 'P';
    if (normalized === 'rss') return 'RSS';
    if (normalized === 'youtube') return '▶';
    if (normalized === 'github') return 'GH';
    if (normalized === 'x' || normalized === 'twitter') return 'X';
    return normalized ? normalized.slice(0, 2).toUpperCase() : '?';
}

function getPlatformLabel(platform) {
    const normalized = String(platform || '').toLowerCase();
    if (normalized === 'patreon') return 'Patreon';
    if (normalized === 'rss') return 'RSS';
    if (normalized === 'youtube') return 'YouTube';
    if (normalized === 'github') return 'GitHub';
    return platform || t('common.unknownPlatform');
}

function renderFeedGroups() {
    if (!els.resultsContainer) return;
    if (state.items.length === 0) {
        els.resultsContainer.innerHTML = getEmptyStateHtml(t('feed.empty'));
        return;
    }

    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const startOfWeek = new Date(today);
    const mondayOffset = (today.getDay() + 6) % 7;
    startOfWeek.setDate(today.getDate() - mondayOffset);
    const groups = { today: [], week: [], older: [] };

    state.items.forEach(item => {
        const date = new Date(item.published_at);
        if (Number.isNaN(date.getTime())) groups.older.push(item);
        else if (date >= today) groups.today.push(item);
        else if (date >= startOfWeek) groups.week.push(item);
        else groups.older.push(item);
    });

    let html = '';
    html += renderGroup('today', t('feed.today'), groups.today);
    html += renderGroup('week', t('feed.week'), groups.week);
    html += renderGroup('older', t('feed.older'), groups.older);
    els.resultsContainer.innerHTML = html;
}

function renderGroup(groupKey, title, items) {
    const collapsed = getFeedGroupCollapseState()[groupKey] === true;
    let html = `<div class="feed-group${collapsed ? ' collapsed' : ''}" data-feed-group="${escapeHtml(groupKey)}">
        <button class="feed-group-header" type="button" onclick="toggleFeedGroup('${escapeHtml(groupKey)}')" aria-expanded="${collapsed ? 'false' : 'true'}" title="${escapeHtml(t(collapsed ? 'feed.expand' : 'feed.collapse'))} ${escapeHtml(title)}">
            <span>${title} (${items.length})</span>
            <span class="feed-group-toggle" aria-hidden="true">﹀</span>
        </button>
        <div class="feed-list">`;
    items.forEach(item => html += generateItemCardHtml(item, false));
    if (items.length === 0) html += `<div class="feed-group-empty">${escapeHtml(t('feed.noUpdates'))}</div>`;
    html += '</div></div>';
    return html;
}

function getFeedGroupCollapseState() {
    try {
        const stored = JSON.parse(localStorage.getItem(FEED_GROUP_COLLAPSE_STORAGE_KEY) || '{}');
        return stored && typeof stored === 'object' ? stored : {};
    } catch (error) {
        return {};
    }
}

window.toggleFeedGroup = (groupKey) => {
    const stateByGroup = getFeedGroupCollapseState();
    stateByGroup[groupKey] = stateByGroup[groupKey] !== true;
    localStorage.setItem(FEED_GROUP_COLLAPSE_STORAGE_KEY, JSON.stringify(stateByGroup));
    renderFeedGroups();
};

function renderFlatItems(itemsArray, containerEl, isFolderView = false) {
    if (!containerEl) return;
    if (itemsArray.length === 0) {
        containerEl.innerHTML = getEmptyStateHtml(t('common.noContent'), '📂');
        return;
    }
    if (isFolderView) {
        containerEl.innerHTML = `<div class="template-card-grid">${itemsArray.map(generateFolderCardHtml).join('')}</div>`;
        return;
    }
    containerEl.innerHTML = `<div class="feed-list">${itemsArray.map(item => generateItemCardHtml(item, false)).join('')}</div>`;
}

function generateItemCardHtml(item, isFolderView = false) {
    const dateObj = new Date(item.published_at);
    const dateStr = dateObj.toLocaleDateString(getLocale()) + ' ' + dateObj.toLocaleTimeString(getLocale(), {hour: '2-digit', minute: '2-digit'});
    const relativeDate = formatRelativeTime(item.published_at);
    const summary = getItemSummary(item);
    const thumbHtml = item.thumbnail_url
        ? `<div class="feed-card-thumb" style="background-image: url('${escapeHtml(item.thumbnail_url)}')"></div>`
        : '<div class="feed-card-thumb no-thumb">📄</div>';
    const rawPlatform = item.source_platform || item.platform || t('common.unknownPlatform');
    const displayPlatform = getPlatformLabel(rawPlatform);
    const sourceName = item.source_name || t('common.unknownSource');

    const readBtn = item.is_read
        ? `<button class="btn btn-outline" onclick="setItemRead('${escapeHtml(item.id)}', false)">${escapeHtml(t('common.markUnread'))}</button>`
        : `<button class="btn btn-outline" onclick="setItemRead('${escapeHtml(item.id)}', true)">${escapeHtml(t('common.markRead'))}</button>`;
    const readLaterBtn = item.is_later
        ? `<button class="btn btn-outline" onclick="setItemLater('${escapeHtml(item.id)}', false)">${escapeHtml(t('common.removeReadLater'))}</button>`
        : `<button class="btn btn-outline" onclick="setItemLater('${escapeHtml(item.id)}', true)">${escapeHtml(t('common.readLater'))}</button>`;

    const collectBtn = isFolderView
        ? `<button class="btn btn-outline btn-danger" onclick="removeItemFromFolder('${escapeHtml(item.id)}')">${escapeHtml(t('folders.removeItem'))}</button>`
        : item.is_favorited
        ? `<button class="btn btn-outline" onclick="removeItemFromAllFolders('${escapeHtml(item.id)}')">${escapeHtml(t('common.unfavorite'))}</button>`
        : `<button class="btn btn-outline" onclick="addItemToFolder('${escapeHtml(item.id)}')">${escapeHtml(t('common.favorite'))}</button>`;
    const stateTagsHtml = renderStateTags(item);
    const readBadge = item.is_read ? t('common.read') : t('common.unread');

    return `
        <div class="feed-card">
            ${thumbHtml}
            <div class="feed-card-content">
                <div class="feed-card-topline">
                    <div class="feed-card-meta">
                        <span class="feed-card-platform">${escapeHtml(displayPlatform)}</span>
                        <span class="feed-card-source">${escapeHtml(sourceName)}</span>
                        <span title="${escapeHtml(dateStr)}">${escapeHtml(relativeDate)}</span>
                    </div>
                    <span class="feed-read-badge">${escapeHtml(readBadge)}</span>
                </div>
                <h3 class="feed-card-title">${escapeHtml(item.title || t('common.untitled'))}</h3>
                <p class="feed-card-summary">${summary ? escapeHtml(summary) : escapeHtml(t('common.noSummary'))}</p>
                <div class="feed-card-tags">${stateTagsHtml}${renderTags(item.tags)}</div>
                <div class="feed-card-actions">
                    <a href="${escapeHtml(item.url)}" target="_blank" rel="noopener" class="btn btn-outline">${escapeHtml(t('common.openOriginal'))}</a>
                    <button class="btn btn-outline" onclick="showDetails('${escapeHtml(item.id)}')">${escapeHtml(t('common.details'))}</button>
                    ${readBtn}
                    ${collectBtn}
                    ${readLaterBtn}
                </div>
            </div>
        </div>
    `;
}

function renderTags(tags) {
    if (!tags) return '';
    return String(tags).split(',').filter(Boolean).slice(0, 5).map(tag => `<span class="tag">${escapeHtml(tag)}</span>`).join('');
}

function renderStateTags(item) {
    const tags = [];
    tags.push(`<span class="tag">${escapeHtml(t(item.is_read ? 'common.read' : 'common.unread'))}</span>`);
    if (item.is_later) tags.push(`<span class="tag">${escapeHtml(t('common.readLater'))}</span>`);
    if (item.is_favorited) tags.push(`<span class="tag">${escapeHtml(t('feed.stateFavorited'))}</span>`);
    return tags.join('');
}

function renderSourcesTable() {
    if (!els.sourcesTableBody) return;
    if (state.sources.length === 0) {
        els.sourcesTableBody.innerHTML = `<tr><td colspan="6" style="padding:0;">${getEmptyStateHtml(t('sources.empty'), '👥')}</td></tr>`;
        return;
    }
    els.sourcesTableBody.innerHTML = state.sources.map(source => {
        const rawPlatform = source.platform || t('common.unknownPlatform');
        const displayPlatform = getPlatformLabel(rawPlatform);
        const lastSync = formatSyncTime(source.last_sync_at);
        const syncStatus = renderSourceSyncStatus(source);
        const syncCount = source.last_sync_item_count ?? 0;
        const error = source.last_sync_status === 'failed' && source.last_sync_error
            ? `<div class="template-error-line" title="${escapeHtml(source.last_sync_error)}">${escapeHtml(truncateText(source.last_sync_error, 60))}</div>`
            : '';
        const accountStatus = source.credential_status === 'configured' ? t('sources.credentialConfigured') : t('sources.credentialNotConfigured');
        const accountTone = source.credential_status === 'configured' ? 'success' : 'muted';
        return `
            <tr>
                <td><span class="template-platform-mark" title="${escapeHtml(displayPlatform)}">${escapeHtml(getPlatformMark(rawPlatform))}</span></td>
                <td class="template-strong-cell">${escapeHtml(source.name)}</td>
                <td class="text-dim text-sm">${lastSync}</td>
                <td>
                    ${syncStatus}
                    <div class="template-meta-line">${escapeHtml(t('sources.changedItems', {count: syncCount}))}</div>
                    ${error}
                </td>
                <td>
                    <span class="template-status template-status-${accountTone}"><i></i>${accountStatus}</span>
                    <button class="btn btn-outline template-mini-btn" onclick="openConfigModal('${escapeHtml(source.id)}')">${escapeHtml(t('sources.credentials'))}</button>
                </td>
                <td>
                    <div class="template-actions">
                        <button class="btn btn-outline template-mini-btn" onclick="syncSource('${escapeHtml(source.id)}')">${escapeHtml(t('common.sync'))}</button>
                        <button class="btn btn-outline template-mini-btn" onclick="viewSourceHistory('${escapeHtml(source.id)}')">${escapeHtml(t('sources.history'))}</button>
                        <button class="btn btn-danger template-mini-btn" onclick="deleteSource('${escapeHtml(source.id)}')">${escapeHtml(t('common.delete'))}</button>
                    </div>
                </td>
            </tr>
        `;
    }).join('');
}

function renderFoldersSidebar() {
    if (!els.folderListContainer) return;
    if (state.folders.length === 0) {
        els.folderListContainer.innerHTML = `<li style="padding:16px;color:var(--text-dim);text-align:center;">${escapeHtml(t('folders.empty'))}</li>`;
        return;
    }
    els.folderListContainer.innerHTML = state.folders.map(folder => `
        <li class="folder-item" data-id="${folder.id}" onclick="viewFolder(${folder.id})">
            <span><span class="folder-tree-icon">□</span>${escapeHtml(folder.name)}</span>
            <button class="icon-btn" onclick="event.stopPropagation(); deleteFolder(${folder.id})" title="${escapeHtml(t('folders.delete'))}">×</button>
        </li>
    `).join('');
}

function renderReadLater() {
    return loadItemPage('readlater');
}

function renderReadLaterRows() {
    if (!itemPages.readlater.loaded) return;
    els.readlaterCount.textContent = t('common.records', {count: itemPages.readlater.total});
    if (state.readLaterItems.length === 0) {
        els.readlaterContainer.innerHTML = getEmptyStateHtml(t('readLater.empty'), '🔖');
        return;
    }
    els.readlaterContainer.innerHTML = `<div class="template-list-panel">${state.readLaterItems.map(generateReadLaterRowHtml).join('')}</div>`;
}

function generateReadLaterRowHtml(item) {
    const rawPlatform = item.source_platform || item.platform || t('common.unknownPlatform');
    const displayPlatform = getPlatformLabel(rawPlatform);
    const sourceName = item.source_name || t('common.unknownSource');
    const summary = getItemSummary(item, 120);
    const thumbHtml = item.thumbnail_url
        ? `<div class="template-row-thumb" style="background-image:url('${escapeHtml(item.thumbnail_url)}')"></div>`
        : '<div class="template-row-thumb no-thumb">□</div>';
    return `
        <div class="template-list-row">
            <label class="template-row-check"><input type="checkbox" aria-label="${escapeHtml(t('readLater.selectItem'))}"></label>
            ${thumbHtml}
            <div class="template-row-main">
                <div class="template-row-meta">
                    <span class="feed-card-platform">${escapeHtml(displayPlatform)}</span>
                    <span>${escapeHtml(sourceName)}</span>
                    <span>${escapeHtml(formatRelativeTime(item.published_at))}</span>
                </div>
                <h3>${escapeHtml(item.title || t('common.untitled'))}</h3>
                <p>${summary ? escapeHtml(summary) : escapeHtml(t('common.noSummary'))}</p>
            </div>
            <span class="template-queue-status">${escapeHtml(t('readLater.queued'))}</span>
            <div class="template-actions">
                <button class="btn btn-outline template-mini-btn" onclick="showDetails('${escapeHtml(item.id)}')">${escapeHtml(t('common.details'))}</button>
                <button class="btn btn-outline template-mini-btn" onclick="setItemLater('${escapeHtml(item.id)}', false)">${escapeHtml(t('common.remove'))}</button>
            </div>
        </div>
    `;
}

function generateFolderCardHtml(item) {
    const rawPlatform = item.source_platform || item.platform || t('common.unknownPlatform');
    const displayPlatform = getPlatformLabel(rawPlatform);
    const sourceName = item.source_name || t('common.unknownSource');
    const thumbHtml = item.thumbnail_url
        ? `<div class="template-folder-card-thumb" style="background-image:url('${escapeHtml(item.thumbnail_url)}')"></div>`
        : '<div class="template-folder-card-thumb no-thumb">□</div>';
    return `
        <article class="template-folder-card">
            ${thumbHtml}
            <div class="template-folder-card-body">
                <div class="template-row-meta">
                    <span class="feed-card-platform">${escapeHtml(displayPlatform)}</span>
                    <span>${escapeHtml(sourceName)}</span>
                </div>
                <h3>${escapeHtml(item.title || t('common.untitled'))}</h3>
                <p>${escapeHtml(formatRelativeTime(item.published_at))}</p>
                <div class="template-folder-card-actions">
                    <button class="btn btn-outline template-mini-btn" onclick="showDetails('${escapeHtml(item.id)}')">${escapeHtml(t('common.details'))}</button>
                    <button class="btn btn-outline template-mini-btn" onclick="removeItemFromFolder('${escapeHtml(item.id)}')">${escapeHtml(t('common.remove'))}</button>
                </div>
            </div>
        </article>
    `;
}

async function loadTasks(showLoading = true) {
    if (!document.getElementById('tasks-sync-table-body')) return;
    if (showLoading) renderTaskCenterLoading();
    try {
        const response = await fetch('/api/tasks');
        const json = await response.json();
        if (!response.ok || json.status !== 'success') {
            throw new Error(json.detail || t('tasks.loadFailed'));
        }
        state.tasks = json.data || [];
        renderTaskCenter();
        updateTaskPolling();
    } catch (error) {
        state.tasks = [];
        const syncBody = document.getElementById('tasks-sync-table-body');
        const downloadBody = document.getElementById('tasks-download-table-body');
        if (syncBody) syncBody.innerHTML = `<tr><td colspan="6" class="text-center text-dim" style="padding:24px;">${escapeHtml(t('tasks.loadFailed'))}</td></tr>`;
        if (downloadBody) downloadBody.innerHTML = `<tr><td colspan="6" class="text-center text-dim" style="padding:24px;">${escapeHtml(t('tasks.loadFailed'))}</td></tr>`;
        stopTaskPolling();
        showToast(t('tasks.loadFailed'), 'error');
    }
}

function renderTaskCenterLoading() {
    const syncBody = document.getElementById('tasks-sync-table-body');
    const downloadBody = document.getElementById('tasks-download-table-body');
    if (syncBody) syncBody.innerHTML = `<tr><td colspan="6" class="text-center text-dim" style="padding:24px;">${escapeHtml(t('tasks.loading'))}</td></tr>`;
    if (downloadBody) downloadBody.innerHTML = `<tr><td colspan="6" class="text-center text-dim" style="padding:24px;">${escapeHtml(t('tasks.loading'))}</td></tr>`;
}

function renderTaskCenter() {
    const syncBody = document.getElementById('tasks-sync-table-body');
    const downloadBody = document.getElementById('tasks-download-table-body');
    if (!syncBody || !downloadBody) return;

    const syncTasks = state.tasks.filter(task => task.type === 'sync_source' || task.type === 'sync_all');
    const downloadTasks = state.tasks.filter(task => task.type === 'download_item');

    if (syncTasks.length === 0) {
        syncBody.innerHTML = `<tr><td colspan="6" class="text-center text-dim" style="padding:24px;">${escapeHtml(t('tasks.noSync'))}</td></tr>`;
    } else {
        syncBody.innerHTML = syncTasks.map(task => {
            return `
                <tr>
                    <td style="font-weight:500;">${escapeHtml(getTaskDisplayName(task))}</td>
                    <td>${renderTaskStatus(task)}</td>
                    <td class="text-dim text-sm">${escapeHtml(getTaskProgressText(task))}</td>
                    <td class="text-dim text-sm">-</td>
                    <td class="text-dim text-sm">${formatSyncTime(task.started_at || task.created_at)}</td>
                    <td><button class="btn btn-outline template-mini-btn" onclick="showTaskLog('${escapeHtml(task.id)}')">${escapeHtml(t('tasks.log'))}</button></td>
                </tr>
            `;
        }).join('');
    }

    if (downloadTasks.length === 0) {
        downloadBody.innerHTML = `<tr><td colspan="6" class="text-center text-dim" style="padding:24px;">${escapeHtml(t('tasks.noDownload'))}</td></tr>`;
        return;
    }
    downloadBody.innerHTML = downloadTasks.map(task => {
        return `
            <tr>
                <td style="font-weight:500;">${escapeHtml(getTaskDisplayName(task))}</td>
                <td>${renderTaskStatus(task)}</td>
                <td class="text-dim text-sm">${renderDownloadProgress(task)}</td>
                <td class="text-dim text-sm">${escapeHtml(formatTaskBytes(task))}</td>
                <td class="text-dim text-sm">${formatSyncTime(task.started_at || task.created_at)}</td>
                <td><button class="btn btn-outline template-mini-btn" onclick="showTaskLog('${escapeHtml(task.id)}')">${escapeHtml(t('tasks.log'))}</button></td>
            </tr>
        `;
    }).join('');
}

function getTaskDisplayName(task) {
    if (task.type === 'sync_all') return t('tasks.globalSync');
    if (task.type === 'sync_source') return t('tasks.sourceSyncNamed', {name: task.target_name || task.target_id || t('common.unknownSource')});
    if (task.type === 'download_item') return task.target_name || task.target_id || t('tasks.downloadTask');
    return task.target_name || task.type || t('tasks.task');
}

function getTaskProgressText(task) {
    if (task.status === 'running') return task.type === 'download_item' ? t('tasks.downloading') : t('tasks.syncing');
    if (task.status === 'success') return t('tasks.completed');
    if (task.status === 'partial') return t('tasks.partial');
    if (task.status === 'failed') return t('common.failed');
    return '-';
}

function renderTaskStatus(task) {
    const runningText = task.type === 'download_item' ? t('tasks.downloading') : t('tasks.syncing');
    if (task.status === 'running') return `<span class="tag" style="background:rgba(234,179,8,0.1);color:#eab308;">${runningText}</span>`;
    if (task.status === 'success') return `<span class="tag" style="background:rgba(16,185,129,0.1);color:#10b981;">${escapeHtml(t('common.success'))}</span>`;
    if (task.status === 'partial') return `<span class="tag" style="background:rgba(245,158,11,0.1);color:#f59e0b;">${escapeHtml(t('tasks.partialFailed'))}</span>`;
    if (task.status === 'failed') return `<span class="tag" style="background:rgba(239,68,68,0.1);color:#ef4444;">${escapeHtml(t('common.failed'))}</span>`;
    return `<span class="tag">${escapeHtml(task.status || t('common.unknown'))}</span>`;
}

function renderDownloadProgress(task) {
    const current = Number(task.progress_current || 0);
    const total = Number(task.progress_total || 0);
    const percent = Number(task.progress_percent || 0);
    if (total > 0) {
        const clamped = Math.max(0, Math.min(100, percent || current / total * 100));
        return `
            <div>${current} / ${total} (${clamped.toFixed(0)}%)</div>
            <div class="template-progress">
                <div style="width:${clamped}%;"></div>
            </div>
        `;
    }
    if (task.status === 'success') return '100%';
    return t('common.filesProcessed', {count: current});
}

function formatTaskBytes(task) {
    const downloaded = Number(task.bytes_downloaded || 0);
    const total = Number(task.bytes_total || 0);
    if (total > 0) return `${formatBytes(downloaded)} / ${formatBytes(total)}`;
    if (downloaded > 0) return formatBytes(downloaded);
    return '-';
}

function formatBytes(value) {
    const bytes = Number(value || 0);
    if (bytes >= 1024 * 1024 * 1024) return `${(bytes / 1024 / 1024 / 1024).toFixed(2)} GB`;
    if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(2)} MB`;
    if (bytes >= 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${bytes} B`;
}

function updateTaskPolling() {
    if (state.currentPage !== 'tasks') {
        stopTaskPolling();
        return;
    }
    const hasRunningDownload = state.tasks.some(task => task.type === 'download_item' && task.status === 'running');
    if (hasRunningDownload && !state.taskPollTimer) {
        state.taskPollTimer = setInterval(() => loadTasks(false), 1500);
    } else if (!hasRunningDownload) {
        stopTaskPolling();
    }
}

function stopTaskPolling() {
    if (!state.taskPollTimer) return;
    clearInterval(state.taskPollTimer);
    state.taskPollTimer = null;
}

window.showTaskLog = async (taskId) => {
    const modal = document.getElementById('modal-task-log');
    const title = document.getElementById('task-log-title');
    const content = document.getElementById('task-log-content');
    if (!modal || !title || !content) return;

    title.textContent = t('tasks.log');
    content.innerHTML = `<p class="text-dim">${escapeHtml(t('tasks.loadingDetails'))}</p>`;
    modal.classList.remove('hidden');

    try {
        const response = await fetch(`/api/tasks/${encodeURIComponent(taskId)}`);
        const json = await response.json();
        if (!response.ok || json.status !== 'success') {
            throw new Error(json.detail || t('tasks.detailsLoadFailed'));
        }
        const task = json.data;
        title.textContent = getTaskDisplayName(task);
        content.innerHTML = renderTaskLogHtml(task);
    } catch (error) {
        content.innerHTML = `<p style="color:#ef4444;">${escapeHtml(error.message || t('tasks.detailsLoadFailed'))}</p>`;
    }
};

function renderTaskLogHtml(task) {
    const rows = [
        [t('tasks.id'), task.id],
        [t('tasks.type'), renderTaskTypeText(task.type)],
        [t('common.status'), renderTaskStatusText(task.status, task.type)],
        [t('tasks.targetId'), task.target_id],
        [t('tasks.targetName'), task.target_name],
        [t('tasks.message'), task.message],
        [t('tasks.error'), task.error],
        [t('tasks.currentFile'), task.current_file],
        [t('tasks.outputPath'), task.output_path],
        [t('tasks.progress'), task.progress_total > 0 ? `${task.progress_current || 0} / ${task.progress_total} (${Number(task.progress_percent || 0).toFixed(0)}%)` : t('common.filesProcessed', {count: task.progress_current || 0})],
        [t('tasks.size'), formatTaskBytes(task)],
        [t('tasks.createdAt'), formatSyncTime(task.created_at)],
        [t('tasks.startedAt'), formatSyncTime(task.started_at)],
        [t('tasks.finishedAt'), task.finished_at ? formatSyncTime(task.finished_at) : '-'],
    ];
    const rowHtml = rows.map(([label, value]) => `
        <div style="display:grid; grid-template-columns: 96px minmax(0,1fr); gap:12px; padding:8px 0; border-bottom:1px solid var(--border-color);">
            <div class="text-dim">${escapeHtml(label)}</div>
            <div style="white-space:pre-wrap; word-break:break-word;">${escapeHtml(value || '-')}</div>
        </div>
    `).join('');
    const rawJson = JSON.stringify(task, null, 2);
    return `
        <div style="display:flex; flex-direction:column; gap:16px;">
            <div>${rowHtml}</div>
            <div>
                <h3 style="font-size:14px; margin-bottom:8px;">${escapeHtml(t('tasks.rawData'))}</h3>
                <pre style="white-space:pre-wrap; word-break:break-word; background:var(--bg-surface); border:1px solid var(--border-color); border-radius:8px; padding:12px; max-height:260px; overflow:auto;">${escapeHtml(rawJson)}</pre>
            </div>
        </div>
    `;
}

function renderTaskTypeText(type) {
    if (type === 'sync_all') return t('tasks.globalSync');
    if (type === 'sync_source') return t('tasks.sourceSync');
    if (type === 'download_item') return t('tasks.downloadTask');
    return type || t('common.unknown');
}

function renderTaskStatusText(status, type) {
    if (status === 'running') return type === 'download_item' ? t('tasks.downloading') : t('tasks.syncing');
    if (status === 'success') return t('common.success');
    if (status === 'partial') return t('tasks.partialFailed');
    if (status === 'failed') return t('common.failed');
    return status || t('common.unknown');
}

window.viewSourceHistory = async (sourceId) => {
    const modal = document.getElementById('modal-sync-history');
    const title = document.getElementById('sync-history-title');
    const content = document.getElementById('sync-history-content');
    if (!modal || !title || !content) return;

    const source = state.sources.find(item => item.id === sourceId);
    title.textContent = source ? t('history.titleNamed', {name: source.name}) : t('history.title');
    content.innerHTML = `<p class="text-dim">${escapeHtml(t('history.loading'))}</p>`;
    modal.classList.remove('hidden');

    try {
        const response = await fetch(`/api/sources/${encodeURIComponent(sourceId)}/sync-history?limit=50`);
        const json = await response.json();
        if (!response.ok || json.status !== 'success') {
            throw new Error(json.detail || t('history.loadFailed'));
        }
        content.innerHTML = renderSyncHistoryHtml(json.data || []);
    } catch (error) {
        content.innerHTML = `<p style="color:#ef4444;">${escapeHtml(error.message || t('history.loadFailed'))}</p>`;
    }
};

function renderSyncHistoryHtml(history) {
    if (!history.length) {
        return getEmptyStateHtml(t('history.empty'), '🕘');
    }

    return `
        <div class="table-container" style="max-height:60vh; overflow:auto;">
            <table class="data-table">
                <thead>
                    <tr>
                        <th>${escapeHtml(t('history.startedAt'))}</th>
                        <th>${escapeHtml(t('history.finishedAt'))}</th>
                        <th>${escapeHtml(t('history.trigger'))}</th>
                        <th>${escapeHtml(t('common.status'))}</th>
                        <th>${escapeHtml(t('history.changedItems'))}</th>
                        <th>${escapeHtml(t('history.more'))}</th>
                        <th>${escapeHtml(t('history.info'))}</th>
                    </tr>
                </thead>
                <tbody>
                    ${history.map(entry => `
                        <tr>
                            <td class="text-dim">${formatSyncTime(entry.started_at)}</td>
                            <td class="text-dim">${entry.finished_at ? formatSyncTime(entry.finished_at) : '-'}</td>
                            <td>${escapeHtml(renderSyncTriggerText(entry.trigger_type))}</td>
                            <td>${renderSyncHistoryStatus(entry.status)}</td>
                            <td>${escapeHtml(entry.changed_items_count ?? 0)}</td>
                            <td>${escapeHtml(t(entry.has_more ? 'common.yes' : 'common.no'))}</td>
                            <td style="max-width:260px; white-space:normal; word-break:break-word;">${escapeHtml(entry.error || entry.message || '-')}</td>
                        </tr>
                    `).join('')}
                </tbody>
            </table>
        </div>
    `;
}

function renderSyncTriggerText(triggerType) {
    if (triggerType === 'sync_all') return t('tasks.globalSync');
    if (triggerType === 'sync_source') return t('history.sourceSync');
    return triggerType || t('common.unknown');
}

function renderSyncHistoryStatus(status) {
    if (status === 'running') return `<span class="tag" style="background:rgba(234,179,8,0.1);color:#eab308;">${escapeHtml(t('tasks.syncing'))}</span>`;
    if (status === 'success') return `<span class="tag" style="background:rgba(16,185,129,0.1);color:#10b981;">${escapeHtml(t('common.success'))}</span>`;
    if (status === 'failed') return `<span class="tag" style="background:rgba(239,68,68,0.1);color:#ef4444;">${escapeHtml(t('common.failed'))}</span>`;
    return `<span class="tag">${escapeHtml(status || t('common.unknown'))}</span>`;
}

window.deleteSource = async (sourceId) => {
    if (!confirm(t('toast.deleteSourceConfirm'))) return;
    try {
        const response = await fetch(`/api/sources/${encodeURIComponent(sourceId)}`, {method: 'DELETE'});
        if (response.ok) {
            showToast(t('toast.sourceDeleted'), 'success');
            await loadSources();
            performSearch();
        } else {
            const json = await response.json();
            showToast(json.detail || t('toast.removeFailed'), 'error');
        }
    } catch (error) {
        showToast(t('toast.requestFailed'), 'error');
    }
};

window.openConfigModal = (sourceId) => {
    const source = state.sources.find(item => item.id === sourceId);
    if (!source) return;
    els.inputConfigId.value = sourceId;
    els.inputConfigCookie.value = '';
    els.inputConfigCookie.disabled = false;
    els.clearConfigCookie.checked = false;
    els.clearConfigCookie.parentElement.classList.toggle('hidden', source.credential_status !== 'configured');
    els.selectSyncMode.value = source.sync_mode || 'fast';
    els.inputDelayMin.value = source.custom_delay_min || 1.0;
    els.inputDelayMax.value = source.custom_delay_max || 3.0;
    els.inputMaxPages.value = source.custom_max_pages || 5;
    els.inputDownloadPath.value = source.download_path || '';
    if (els.selectSyncMode.value === 'custom') els.customSyncFields.classList.remove('hidden');
    else els.customSyncFields.classList.add('hidden');
    els.modalConfig.classList.remove('hidden');
};

window.createFolder = () => {
    document.getElementById('input-new-folder-name').value = '';
    document.getElementById('modal-create-folder').classList.remove('hidden');
};

window.submitCreateFolder = async () => {
    const name = document.getElementById('input-new-folder-name').value.trim();
    if (!name) return;
    try {
        const response = await fetch('/api/folders', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({name})
        });
        if (response.ok) {
            showToast(t('toast.folderCreated'), 'success');
            closeModal('modal-create-folder');
            loadFolders();
        } else {
            showToast(t('toast.createFailed'), 'error');
        }
    } catch (error) {}
};

window.deleteFolder = async (id) => {
    if (!confirm(t('toast.folderDeleteConfirm'))) return;
    try {
        const response = await fetch(`/api/folders/${id}`, {method: 'DELETE'});
        if (!response.ok) throw new Error(t('toast.removeFailed'));
        ++folderRequest;
        state.folderItems = [];
        await loadFolders();
        els.folderResults.innerHTML = getEmptyStateHtml(t('folders.selectHint'), '✨');
        els.folderItemsTitle.textContent = `📁 ${t('folders.select')}`;
    } catch (error) {
        showToast(error.message || t('toast.removeFailed'), 'error');
    }
};

window.viewFolder = async (id) => {
    const folder = state.folders.find(entry => String(entry.id) === String(id));
    if (!folder) return;
    const request = ++folderRequest;
    document.querySelectorAll('.folder-item').forEach(element => element.classList.remove('active'));
    const activeElement = document.querySelector(`.folder-item[data-id="${id}"]`);
    if (activeElement) activeElement.classList.add('active');

    els.folderItemsTitle.textContent = `📁 ${folder.name}`;
    els.folderResults.innerHTML = '<div class="skeleton-text" style="width: 100%; height: 280px;"></div>';
    try {
        const response = await fetch(`/api/folders/${id}/items`);
        const json = await response.json();
        if (request !== folderRequest) return;
        if (!response.ok || json.status !== 'success') throw new Error(t('toast.folderLoadFailed'));
        state.folderItems = json.data;
        renderFlatItems(state.folderItems, els.folderResults, true);
    } catch (error) {
        if (request !== folderRequest) return;
        state.folderItems = [];
        els.folderResults.innerHTML = getEmptyStateHtml(t('toast.folderLoadFailed'));
        showToast(t('toast.folderLoadFailed'), 'error');
    }
};

window.addItemToFolder = (itemId) => {
    state.currentActionItemId = itemId;
    document.getElementById('input-quick-create-folder').value = '';
    const listContainer = document.getElementById('add-to-folder-list');
    if (state.folders.length === 0) {
        listContainer.innerHTML = `<p class="text-dim text-sm text-center" style="padding: 16px 0;">${escapeHtml(t('folders.emptyCreate'))}</p>`;
    } else {
        listContainer.innerHTML = state.folders.map(folder => `
            <div class="folder-select-item" onclick="submitAddToFolder(${folder.id})" style="padding: 12px; border-radius: var(--radius-sm); border: 1px solid var(--border-color); margin-bottom: 8px; cursor: pointer; transition: var(--transition); background: rgba(255,255,255,0.02);">
                📁 ${escapeHtml(folder.name)}
            </div>
        `).join('');
    }
    document.getElementById('modal-add-to-folder').classList.remove('hidden');
};

window.submitAddToFolder = async (folderId) => {
    if (!state.currentActionItemId) return;
    try {
        const response = await fetch(`/api/folders/${folderId}/items/${encodeURIComponent(state.currentActionItemId)}`, {method: 'POST'});
        if (response.ok) {
            showToast(t('toast.addedFavorite'), 'success');
            closeModal('modal-add-to-folder');
            updateLocalItemState(state.currentActionItemId, {is_favorited: true});
            if (state.currentDetailItemId === state.currentActionItemId) await refreshItemDetail(false);
            const activeFolder = document.querySelector('.folder-item.active');
            if (activeFolder && parseInt(activeFolder.getAttribute('data-id')) === folderId) {
                viewFolder(folderId);
            } else if (state.currentFilter.status === 'favorited') {
                loadItemPage('feed');
            } else {
                renderCurrentViews();
            }
        } else {
            showToast(t('toast.addFavoriteFailed'), 'error');
        }
    } catch (error) {
        showToast(t('toast.addFavoriteError'), 'error');
    }
};

window.submitQuickCreateAndAdd = async () => {
    const name = document.getElementById('input-quick-create-folder').value.trim();
    if (!name || !state.currentActionItemId) return;
    try {
        const createResponse = await fetch('/api/folders', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({name})
        });
        if (createResponse.ok) {
            const createJson = await createResponse.json();
            const folderId = createJson.data.id;
            await loadFolders();
            const addResponse = await fetch(`/api/folders/${folderId}/items/${encodeURIComponent(state.currentActionItemId)}`, {method: 'POST'});
            if (addResponse.ok) {
                showToast(t('toast.createdAndAdded', {name}), 'success');
                closeModal('modal-add-to-folder');
                updateLocalItemState(state.currentActionItemId, {is_favorited: true});
                if (state.currentDetailItemId === state.currentActionItemId) await refreshItemDetail(false);
                if (state.currentFilter.status === 'favorited') loadItemPage('feed');
                else renderCurrentViews();
            } else {
                showToast(t('toast.createdButAddFailed'), 'error');
            }
        } else {
            showToast(t('toast.createFailed'), 'error');
        }
    } catch (error) {
        showToast(t('toast.requestError'), 'error');
    }
};

window.removeItemFromFolder = async (itemId) => {
    const activeElement = document.querySelector('.folder-item.active');
    if (!activeElement) return;
    const folderId = activeElement.getAttribute('data-id');
    try {
        const response = await fetch(`/api/folders/${folderId}/items/${encodeURIComponent(itemId)}`, {method: 'DELETE'});
        if (!response.ok) throw new Error(t('toast.removeFailed'));
        showToast(t('toast.removedFromFolder'), 'success');
        if (state.currentDetailItemId === itemId) await refreshItemDetail(false);
        if (activeElement.classList.contains('active')) viewFolder(folderId);
    } catch (error) {
        showToast(t('toast.removeFailed'), 'error');
    }
};

window.showDetails = async (itemId) => {
    state.currentDetailItemId = itemId;
    state.currentDetailItem = null;
    showDetailLoading(itemId);
    els.modalItemDetails.classList.remove('hidden');
    await refreshItemDetail(true);
};

function showDetailLoading(itemId) {
    document.getElementById('detail-title').textContent = t('common.loading');
    document.getElementById('detail-source').textContent = t('common.source');
    document.getElementById('detail-date').textContent = '';
    document.getElementById('detail-platform').textContent = t('common.unknownPlatform');
    document.getElementById('detail-content').textContent = t('detail.loading');
    document.getElementById('detail-tags').innerHTML = '';
    document.getElementById('detail-folders').innerHTML = '';
    document.getElementById('detail-attachments').innerHTML = `<p class="text-dim">${escapeHtml(t('detail.loadingAttachments'))}</p>`;
    resetDetailAttachmentsProgress();
    document.getElementById('detail-btn-open').href = '#';

    const thumbImg = document.getElementById('detail-thumb-img');
    const thumbEmpty = document.getElementById('detail-thumb-empty');
    thumbImg.style.display = 'none';
    thumbImg.src = '';
    thumbEmpty.style.display = 'block';
    thumbEmpty.textContent = t('detail.loadingPreview');

    ['detail-btn-download', 'detail-btn-read', 'detail-btn-collect', 'detail-btn-readlater'].forEach(id => {
        const button = document.getElementById(id);
        button.disabled = true;
    });
}

async function refreshItemDetail(showErrors = false) {
    if (!state.currentDetailItemId) return null;
    const request = ++detailRequest;
    try {
        const response = await fetch(`/api/items/${encodeURIComponent(state.currentDetailItemId)}`);
        const item = await response.json();
        if (request !== detailRequest) return null;
        if (!response.ok) {
            throw new Error(item.detail || t('detail.loadFailed'));
        }
        state.currentDetailItem = item;
        updateLocalItemState(item.id, {
            is_read: item.is_read,
            read_at: item.read_at,
            is_later: item.is_later,
            later_at: item.later_at,
            is_favorited: item.is_favorited
        });
        renderItemDetails(item);
        return item;
    } catch (error) {
        if (request !== detailRequest) return null;
        document.getElementById('detail-title').textContent = t('detail.loadFailed');
        document.getElementById('detail-content').textContent = error.message || t('detail.unableToLoad');
        document.getElementById('detail-attachments').innerHTML = `<p class="text-dim">${escapeHtml(t('detail.attachmentsLoadFailed'))}</p>`;
        resetDetailAttachmentsProgress();
        ['detail-btn-download', 'detail-btn-read', 'detail-btn-collect', 'detail-btn-readlater'].forEach(id => {
            document.getElementById(id).disabled = true;
        });
        if (showErrors) showToast(t('detail.loadFailed'), 'error');
        return null;
    }
}

function renderItemDetails(item) {
    document.getElementById('detail-title').textContent = item.title || t('common.untitled');
    document.getElementById('detail-source').textContent = item.source_name || t('common.unknownSource');
    document.getElementById('detail-date').textContent = item.published_at ? new Date(item.published_at).toLocaleString(getLocale()) : '';

    const rawPlatform = item.source_platform || item.platform || t('common.unknownPlatform');
    document.getElementById('detail-platform').textContent = getPlatformLabel(rawPlatform);

    const thumbImg = document.getElementById('detail-thumb-img');
    const thumbEmpty = document.getElementById('detail-thumb-empty');
    if (item.thumbnail_url) {
        thumbImg.src = item.thumbnail_url;
        thumbImg.style.display = 'block';
        thumbEmpty.style.display = 'none';
        thumbImg.onerror = () => {
            thumbImg.style.display = 'none';
            thumbEmpty.style.display = 'block';
            thumbEmpty.textContent = t('detail.noPreviewLoadFailed');
        };
    } else {
        thumbImg.style.display = 'none';
        thumbImg.src = '';
        thumbEmpty.style.display = 'block';
        thumbEmpty.textContent = t('detail.noPreview');
    }

    const body = item.content || item.summary || t('detail.noBody');
    document.getElementById('detail-content').textContent = body;
    document.getElementById('detail-tags').innerHTML =
        renderStateTags(item) + (item.tags ? item.tags.split(',').map(tag => `<span class="tag">${escapeHtml(tag)}</span>`).join('') : '');
    renderDetailFolders(item.folders || []);
    const attachments = parseItemMediaUrls(item.media_urls);
    renderDetailAttachments(attachments);

    document.getElementById('detail-btn-open').href = item.url || '#';
    document.getElementById('detail-btn-download').onclick = () => downloadItem(item.id);
    document.getElementById('detail-btn-download').disabled = attachments.length === 0;
    updateDetailStateButtons(item);
}

function parseItemMediaUrls(mediaUrls) {
    if (!mediaUrls) return [];
    let mediaEntries = mediaUrls;
    if (typeof mediaUrls === 'string') {
        try {
            mediaEntries = JSON.parse(mediaUrls);
        } catch (error) {
            mediaEntries = [];
        }
    }
    if (!Array.isArray(mediaEntries)) return [];

    const rawAttachments = mediaEntries
        .map((entry, index) => normalizeMediaEntry(entry, index))
        .filter(Boolean);
    return assignUniqueAttachmentNames(rawAttachments);
}

function normalizeMediaEntry(entry, index) {
    if (typeof entry === 'string') {
        const url = entry.trim();
        if (!url) return null;
        return {
            url,
            name: getAttachmentNameFromUrl(url, index),
            type: getAttachmentType(url),
            sizeBytes: null
        };
    }

    if (!entry || typeof entry !== 'object') return null;
    const url = String(entry.url || entry.href || '').trim();
    if (!url) return null;
    return {
        url,
        name: entry.name || entry.filename || entry.file_name || getAttachmentNameFromUrl(url, index),
        type: entry.type || entry.media_type || getAttachmentType(url),
        sizeBytes: parseAttachmentSize(entry.size_bytes ?? entry.size ?? entry.length ?? entry.file_size)
    };
}

function assignUniqueAttachmentNames(attachments) {
    const counts = new Map();
    return attachments.map((attachment, index) => {
        const originalName = attachment.name || getAttachmentNameFromUrl(attachment.url, index);
        const seen = counts.get(originalName) || 0;
        counts.set(originalName, seen + 1);
        if (seen === 0) return {...attachment, name: originalName};

        const dotIndex = originalName.lastIndexOf('.');
        const suffix = `_${String(seen + 1).padStart(3, '0')}`;
        if (dotIndex > 0) {
            return {
                ...attachment,
                name: `${originalName.slice(0, dotIndex)}${suffix}${originalName.slice(dotIndex)}`
            };
        }
        return {...attachment, name: `${originalName}${suffix}`};
    });
}

function getAttachmentNameFromUrl(url, index) {
    try {
        const parsed = new URL(url, window.location.href);
        const pathName = decodeURIComponent(parsed.pathname.split('/').filter(Boolean).pop() || '');
        if (pathName && !isGenericAttachmentName(pathName)) return pathName;
        const extension = getAttachmentExtension(url);
        return `media_${String(index + 1).padStart(3, '0')}${extension ? `.${extension}` : ''}`;
    } catch (error) {}
    return `media_${String(index + 1).padStart(3, '0')}`;
}

function isGenericAttachmentName(name) {
    return /^(\d+|image|original|download)\.[a-z0-9]+$/i.test(name);
}

function getAttachmentExtension(url) {
    const clean = String(url).split('?')[0].toLowerCase();
    if (!clean.includes('.')) return '';
    const ext = clean.slice(clean.lastIndexOf('.') + 1);
    return /^[a-z0-9]{1,8}$/.test(ext) ? ext : '';
}

function getAttachmentType(url) {
    const ext = getAttachmentExtension(url);
    if (['jpg', 'jpeg', 'png', 'gif', 'webp', 'bmp', 'avif'].includes(ext)) return t('media.image');
    if (['mp4', 'webm', 'mov', 'm4v', 'avi', 'mkv'].includes(ext)) return t('media.video');
    if (['mp3', 'wav', 'flac', 'm4a', 'ogg'].includes(ext)) return t('media.audio');
    if (['zip', 'rar', '7z', 'tar', 'gz'].includes(ext)) return t('media.archive');
    if (['psd', 'ai', 'clip', 'kra'].includes(ext)) return t('media.project');
    if (['pdf', 'doc', 'docx', 'txt', 'md'].includes(ext)) return t('media.document');
    return t('media.media');
}

function parseAttachmentSize(value) {
    if (value === null || value === undefined || value === '') return null;
    const size = Number(value);
    return Number.isFinite(size) && size >= 0 ? size : null;
}

function renderDetailAttachments(attachments) {
    const container = document.getElementById('detail-attachments');
    if (!container) return;
    if (!attachments.length) {
        container.innerHTML = `<p class="text-dim">${escapeHtml(t('detail.noAttachments'))}</p>`;
        resetDetailAttachmentsProgress();
        return;
    }

    container.innerHTML = attachments.map(attachment => `
        <div class="attachment-row">
            <div class="attachment-main" title="${escapeHtml(attachment.url)}">
                <span class="attachment-icon">□</span>
                <span class="attachment-name">${escapeHtml(attachment.name)}</span>
            </div>
            <span class="attachment-meta">${escapeHtml(formatAttachmentSize(attachment.sizeBytes))}</span>
            <a class="attachment-download" href="${escapeHtml(attachment.url)}" target="_blank" rel="noopener" title="${escapeHtml(t('detail.attachmentAction'))}">⇩</a>
        </div>
    `).join('');
    setupDetailAttachmentsProgress(attachments.length);
}

function resetDetailAttachmentsProgress() {
    const scrollContainer = document.getElementById('detail-attachments-scroll');
    const progress = document.getElementById('detail-attachments-progress');
    const fill = document.getElementById('detail-attachments-progress-fill');
    const text = document.getElementById('detail-attachments-progress-text');
    if (scrollContainer) {
        scrollContainer.scrollTop = 0;
        scrollContainer.onscroll = null;
    }
    if (progress) progress.classList.add('hidden');
    if (fill) fill.style.width = '0%';
    if (text) text.textContent = '0%';
}

function setupDetailAttachmentsProgress(totalItems) {
    const scrollContainer = document.getElementById('detail-attachments-scroll');
    const progress = document.getElementById('detail-attachments-progress');
    const fill = document.getElementById('detail-attachments-progress-fill');
    const text = document.getElementById('detail-attachments-progress-text');
    if (!scrollContainer || !progress || !fill || !text) return;

    scrollContainer.scrollTop = 0;
    const updateProgress = () => {
        const maxScroll = scrollContainer.scrollHeight - scrollContainer.clientHeight;
        const percent = maxScroll > 0 ? Math.round(scrollContainer.scrollTop / maxScroll * 100) : 100;
        progress.classList.toggle('hidden', maxScroll <= 0);
        fill.style.width = `${percent}%`;
        text.textContent = t('detail.attachmentProgress', {percent, count: totalItems});
    };
    scrollContainer.onscroll = updateProgress;
    requestAnimationFrame(updateProgress);
}

function formatAttachmentSize(sizeBytes) {
    if (sizeBytes === null || sizeBytes === undefined) return t('detail.pendingSize');
    return formatBytes(sizeBytes);
}

function renderDetailFolders(folders) {
    const foldersEl = document.getElementById('detail-folders');
    if (!folders.length) {
        foldersEl.innerHTML = `<span>${escapeHtml(t('common.none'))}</span>`;
        return;
    }
    foldersEl.innerHTML = folders.map(folder => `<span class="tag">${escapeHtml(folder.name)}</span>`).join('');
}

window.downloadItem = async (itemId) => {
    showToast(t('toast.downloadSending'), 'info');
    try {
        const response = await fetch(`/api/items/${encodeURIComponent(itemId)}/download`, {method: 'POST'});
        const json = await response.json();
        if (response.ok && json.status === 'running' && json.task_id) {
            showToast(t('toast.downloadStarted'), 'success');
            if (state.currentPage === 'tasks') await loadTasks();
        } else {
            showToast(json.detail || t('toast.downloadFailed'), 'error');
            if (state.currentPage === 'tasks') await loadTasks();
        }
    } catch (error) {
        showToast(t('toast.downloadRequestFailed'), 'error');
        if (state.currentPage === 'tasks') await loadTasks();
    }
};

window.syncSource = async (sourceId) => {
    const source = state.sources.find(item => item.id === sourceId);
    const sourceName = source ? source.name : sourceId;
    showToast(t('toast.syncStarting', {name: sourceName}), 'info');
    if (source) {
        Object.assign(source, {
            last_sync_status: 'syncing',
            last_sync_error: null
        });
        updateLastSyncSummary();
        if (state.currentPage === 'sources') renderSourcesTable();
    }

    if (state.currentPage === 'tasks') renderTaskCenterLoading();

    try {
        const response = await fetch(`/api/sync?source_id=${encodeURIComponent(sourceId)}`, {method: 'POST'});
        const json = await response.json();
        if (response.ok && json.status === 'success') {
            const result = json.data[sourceId] || {};
            if (result.status === 'success') {
                const count = result.new_items_count ?? 0;
                showToast(t('toast.syncDone', {count}), 'success');
                if (state.currentPage === 'feed') performSearch();
                await loadSources();
            } else {
                showToast(t('toast.syncError', {error: result.error}), 'error');
                await loadSources();
            }
        } else {
            showToast(t('toast.syncFailed'), 'error');
            await loadSources();
        }
    } catch (error) {
        showToast(t('toast.syncException'), 'error');
        await loadSources();
    } finally {
        if (state.currentPage === 'tasks') await loadTasks();
    }
};

window.setItemRead = async (itemId, isRead) => {
    await patchItemState(itemId, {is_read: isRead}, t(isRead ? 'toast.markedRead' : 'toast.markedUnread'));
};

window.setItemLater = async (itemId, isLater) => {
    await patchItemState(itemId, {is_later: isLater}, t(isLater ? 'toast.addedLater' : 'toast.removedLater'));
};

async function patchItemState(itemId, patch, successMessage) {
    try {
        const response = await fetch(`/api/items/${encodeURIComponent(itemId)}/state`, {
            method: 'PATCH',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(patch)
        });
        const json = await response.json();
        if (!response.ok) {
            showToast(json.detail || t('toast.stateUpdateFailed'), 'error');
            return;
        }

        updateLocalItemState(itemId, {
            is_read: json.is_read,
            read_at: json.read_at,
            is_later: json.is_later,
            later_at: json.later_at
        });
        showToast(successMessage, 'success');

        if (shouldRefreshForCurrentStatus(patch)) {
            loadItemPage('feed');
            if (state.currentPage === 'readlater') renderReadLater();
            if (state.currentDetailItemId === itemId && !els.modalItemDetails.classList.contains('hidden')) {
                await refreshItemDetail(false);
            }
            return;
        }
        renderCurrentViews();
    } catch (error) {
        showToast(t('toast.stateRequestFailed'), 'error');
    }
}

function shouldRefreshForCurrentStatus(patch) {
    const status = state.currentFilter.status;
    if (status === 'unread' && patch.is_read === true) return true;
    if (status === 'read' && patch.is_read === false) return true;
    if (status === 'later' && patch.is_later === false) return true;
    return state.currentPage === 'readlater' && patch.is_later === false;
}

function updateLocalItemState(itemId, patch) {
    [state.items, state.folderItems, state.readLaterItems].forEach(list => {
        list.forEach(item => {
            if (String(item.id) === String(itemId)) Object.assign(item, patch);
        });
    });
    if (state.currentDetailItem && String(state.currentDetailItem.id) === String(itemId)) {
        Object.assign(state.currentDetailItem, patch);
    }
}

function getItemById(itemId) {
    if (state.currentDetailItem && String(state.currentDetailItem.id) === String(itemId)) return state.currentDetailItem;
    return state.items.find(entry => String(entry.id) === String(itemId)) ||
        state.folderItems.find(entry => String(entry.id) === String(itemId)) ||
        state.readLaterItems.find(entry => String(entry.id) === String(itemId));
}

function renderCurrentViews() {
    if (state.currentPage === 'feed') renderFeedGroups();
    if (state.currentPage === 'readlater') renderReadLater();
    if (state.currentPage === 'folders') {
        const activeElement = document.querySelector('.folder-item.active');
        if (activeElement) {
            viewFolder(activeElement.getAttribute('data-id'));
        }
    }
    if (state.currentDetailItemId) {
        const item = getItemById(state.currentDetailItemId);
        if (item && !els.modalItemDetails.classList.contains('hidden')) {
            const tagsElement = document.getElementById('detail-tags');
            tagsElement.innerHTML = renderStateTags(item) + (item.tags ? item.tags.split(',').map(tag => `<span class="tag">${escapeHtml(tag)}</span>`).join('') : '');
            if (item.folders) renderDetailFolders(item.folders);
            updateDetailStateButtons(item);
        }
    }
}

function updateDetailStateButtons(item) {
    const readButton = document.getElementById('detail-btn-read');
    const laterButton = document.getElementById('detail-btn-readlater');
    const collectButton = document.getElementById('detail-btn-collect');

    readButton.disabled = false;
    laterButton.disabled = false;
    collectButton.disabled = false;

    readButton.textContent = t(item.is_read ? 'common.markUnread' : 'common.markRead');
    readButton.onclick = () => setItemRead(item.id, !item.is_read);

    laterButton.textContent = t(item.is_later ? 'common.removeReadLater' : 'common.readLater');
    laterButton.onclick = () => setItemLater(item.id, !item.is_later);

    collectButton.textContent = t(item.is_favorited ? 'common.unfavorite' : 'common.favorite');
    collectButton.onclick = item.is_favorited ? () => removeItemFromAllFolders(item.id) : () => addItemToFolder(item.id);
}

window.removeItemFromAllFolders = async (itemId) => {
    try {
        const response = await fetch(`/api/items/${encodeURIComponent(itemId)}/favorites`, {method: 'DELETE'});
        if (!response.ok) throw new Error(t('toast.unfavoriteFailed'));
        showToast(t('toast.unfavorited'), 'success');
        updateLocalItemState(itemId, {is_favorited: false, folders: []});
        if (state.currentFilter.status === 'favorited') await loadItemPage('feed');
        renderCurrentViews();
    } catch (error) {
        showToast(t('toast.unfavoriteFailed'), 'error');
    }
};

function initTheme() {
    const isLight = localStorage.getItem('light-theme') === 'true';
    if (isLight) {
        document.body.classList.add('light-theme');
        if (els.btnThemeToggle) els.btnThemeToggle.textContent = '🌙';
    }
    updateThemePageButton();
}

function toggleTheme() {
    const isLight = document.body.classList.toggle('light-theme');
    localStorage.setItem('light-theme', isLight);
    if (els.btnThemeToggle) els.btnThemeToggle.textContent = isLight ? '🌙' : '🌞';
    updateThemePageButton();
}

function updateThemePageButton() {
    const button = document.getElementById('btn-page-theme-toggle');
    if (!button) return;
    button.textContent = t('settings.toggleTheme');
    button.title = t(document.body.classList.contains('light-theme') ? 'settings.toggleThemeLight' : 'settings.toggleThemeDark');
}

window.closeModal = (id) => {
    document.getElementById(id).classList.add('hidden');
    if (id === 'modal-item-details') {
        ++detailRequest;
        state.currentDetailItemId = null;
        state.currentDetailItem = null;
    }
    if (id === 'modal-config') els.inputConfigCookie.value = '';
};

function getEmptyStateHtml(text, icon = '✨') {
    return `
        <div class="empty-state">
            <span class="empty-icon">${icon}</span>
            <p>${escapeHtml(text)}</p>
        </div>
    `;
}

function escapeHtml(str) {
    return String(str ?? '')
        .replaceAll('&', '&amp;')
        .replaceAll('<', '&lt;')
        .replaceAll('>', '&gt;')
        .replaceAll('"', '&quot;')
        .replaceAll("'", '&#039;');
}

function showToast(message, type = 'info') {
    const container = document.getElementById('toast-container');
    if (!container) return;
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    const icon = type === 'success' ? '✅' : type === 'error' ? '❌' : type === 'warning' ? '⚠️' : 'ℹ️';
    toast.innerHTML = `<span>${icon}</span> <span>${escapeHtml(message)}</span>`;
    container.appendChild(toast);
    setTimeout(() => {
        toast.classList.add('fade-out');
        setTimeout(() => toast.remove(), 300);
    }, 4000);
}
