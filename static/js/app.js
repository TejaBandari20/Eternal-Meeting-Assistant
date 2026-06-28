/* ─────────────────────────────────────────────────────────────
   Eternal Meeting Assistant — Frontend JavaScript Controller
   ───────────────────────────────────────────────────────────── */

// Application State
const state = {
    activeTab: 'dashboard',
    meetings: [],
    memories: [],
    actionItems: [],
    stakeholders: [],
    activeMeetingId: null,
    activeStakeholderId: null,
    activeActionTab: 'pending' // 'pending' or 'completed'
};

// Base API URL (relative since we serve from FastAPI)
const API_BASE = '/api';

// On Document Load
document.addEventListener('DOMContentLoaded', () => {
    initApp();
});

// ─────────────────────────────────────────────────────────────
//  Initialization & Routing
// ─────────────────────────────────────────────────────────────

async function initApp() {
    // 1. Setup Navigation Event Listeners
    const menuItems = document.querySelectorAll('.menu-item');
    menuItems.forEach(item => {
        item.addEventListener('click', (e) => {
            e.preventDefault();
            const tabName = item.getAttribute('data-tab');
            switchTab(tabName);
        });
    });

    // 2. Handle Hash Routing
    if (window.location.hash) {
        const tab = window.location.hash.substring(1);
        if (['dashboard', 'calendar', 'meetings', 'memento', 'actions', 'stakeholders', 'crawler'].includes(tab)) {
            switchTab(tab);
        } else {
            switchTab('dashboard');
        }
    } else {
        switchTab('dashboard');
    }

    // 3. Setup Internal Tabs for Meeting Workspace
    setupMeetingTabs();

    // 4. Bind Form Submissions
    setupFormHandlers();

    // 5. Initial Data Load
    await refreshAllData();
    checkApiKeysStatus();
}

function switchTab(tabName) {
    state.activeTab = tabName;
    window.location.hash = tabName;

    // Update Sidebar CSS
    document.querySelectorAll('.menu-item').forEach(item => {
        if (item.getAttribute('data-tab') === tabName) {
            item.classList.add('active');
        } else {
            item.classList.remove('active');
        }
    });

    // Update Panels CSS
    document.querySelectorAll('.tab-panel').forEach(panel => {
        if (panel.id === `tab-${tabName}`) {
            panel.classList.add('active');
        } else {
            panel.classList.remove('active');
        }
    });

    // Update Header Title
    const titleEl = document.getElementById('page-title');
    const subtitleEl = document.getElementById('page-subtitle');
    
    const titles = {
        dashboard: { title: "Dashboard Overview", sub: "Synthesized executive briefing & memory counters." },
        calendar: { title: "Google Calendar Hub", sub: "Import scheduled meetings and synchronize schedules." },
        meetings: { title: "Meetings Workspace", sub: "Analyze web research, generate agendas, and transcribe discussions." },
        memento: { title: "Memento Memory Store", sub: "Semantic search and manage long-term project context." },
        actions: { title: "Action Items Board", sub: "Track tasks and follow-ups extracted from meetings." },
        stakeholders: { title: "Stakeholder Directory", sub: "Review expectations, preferences, and personal notes." },
        crawler: { title: "Pre-meeting Research Lab", sub: "Standalone Firecrawl & Gemini scraper playground." }
    };

    if (titles[tabName]) {
        titleEl.textContent = titles[tabName].title;
        subtitleEl.textContent = titles[tabName].sub;
    }

    // Tab-specific loads
    if (tabName === 'dashboard') {
        renderDashboard();
    } else if (tabName === 'calendar') {
        fetchCalendarEvents();
    } else if (tabName === 'meetings') {
        renderMeetingsScreen();
    } else if (tabName === 'memento') {
        renderMemories();
    } else if (tabName === 'actions') {
        renderActionItems();
    } else if (tabName === 'stakeholders') {
        renderStakeholders();
    }
}

async function refreshAllData() {
    try {
        const [meetingsRes, memoriesRes, actionsRes, stakeholdersRes] = await Promise.all([
            fetch(`${API_BASE}/meetings`),
            fetch(`${API_BASE}/memories/search?query=`), // empty query fetches recent or key ones
            fetch(`${API_BASE}/action-items`),
            fetch(`${API_BASE}/stakeholders`)
        ]);

        state.meetings = await meetingsRes.json();
        // Sort meetings by date
        state.meetings.sort((a, b) => new Date(a.meeting_date) - new Date(b.meeting_date));
        
        state.memories = await memoriesRes.json();
        state.actionItems = await actionsRes.json();
        state.stakeholders = await stakeholdersRes.json();
        
        updateCounters();
        renderDashboard();
    } catch (e) {
        console.error("Failed to fetch initial data", e);
    }
}

function updateCounters() {
    document.getElementById('stat-meetings').textContent = state.meetings.length;
    document.getElementById('stat-memories').textContent = state.memories.length;
    document.getElementById('stat-actions').textContent = state.actionItems.filter(a => a.status === 'pending').length;
    document.getElementById('stat-stakeholders').textContent = state.stakeholders.length;
}

function checkApiKeysStatus() {
    // In our .env we populated the API keys, we can check backend status
    // If keys are not configured, display visual indicator in badges
    const badgeGemini = document.getElementById('badge-gemini');
    const badgeFirecrawl = document.getElementById('badge-firecrawl');
    
    // We assume backend has these working. In production, we'd ping an config endpoint.
    badgeGemini.classList.add('active');
    badgeFirecrawl.classList.add('active');
}

// ─────────────────────────────────────────────────────────────
//  Dashboard Screen
// ─────────────────────────────────────────────────────────────

function renderDashboard() {
    // 1. Next scheduled meeting hero card
    const now = new Date();
    const upcoming = state.meetings.filter(m => m.status === 'upcoming' && new Date(m.meeting_date) >= now);
    
    const heroTitle = document.getElementById('hero-meeting-title');
    const heroDesc = document.getElementById('hero-meeting-desc');
    const heroTime = document.getElementById('hero-meeting-time');
    const heroBtnResearch = document.getElementById('hero-btn-research');
    const heroBtnCrawl = document.getElementById('hero-btn-crawl');
    
    if (upcoming.length > 0) {
        const nextM = upcoming[0];
        heroTitle.textContent = nextM.title;
        heroDesc.textContent = nextM.description || "No agenda details provided.";
        heroTime.textContent = formatDateTime(nextM.meeting_date);
        
        heroBtnResearch.onclick = () => {
            state.activeMeetingId = nextM.id;
            switchTab('meetings');
            selectMeeting(nextM.id);
        };
        
        heroBtnCrawl.onclick = () => {
            runDashboardCrawl(nextM.id);
        };
        
        heroBtnResearch.classList.remove('hide');
        heroBtnCrawl.classList.remove('hide');
    } else {
        // Fallback to first upcoming or general text
        const anyUpcoming = state.meetings.filter(m => m.status === 'upcoming');
        if (anyUpcoming.length > 0) {
            const nextM = anyUpcoming[0];
            heroTitle.textContent = nextM.title;
            heroDesc.textContent = nextM.description || "No agenda details provided.";
            heroTime.textContent = formatDateTime(nextM.meeting_date);
            heroBtnResearch.onclick = () => {
                state.activeMeetingId = nextM.id;
                switchTab('meetings');
                selectMeeting(nextM.id);
            };
            heroBtnCrawl.onclick = () => {
                runDashboardCrawl(nextM.id);
            };
        } else {
            heroTitle.textContent = "No Upcoming Meetings Scheduled";
            heroDesc.textContent = "Import events from your Google Calendar sync tab or log a manual scheduled meeting to get started.";
            heroTime.textContent = "Schedule Cleared";
            heroBtnResearch.classList.add('hide');
            heroBtnCrawl.classList.add('hide');
        }
    }

    // 2. Recent Memories
    const memContainer = document.getElementById('dashboard-memories');
    if (state.memories.length > 0) {
        memContainer.innerHTML = state.memories.slice(0, 3).map(m => `
            <div class="memory-item">
                <div class="memory-meta">
                    <span class="memory-tag tag-${m.category || 'general'}">${m.category || 'general'}</span>
                    <span class="memory-time">${formatDate(m.created_at)}</span>
                </div>
                <p class="memory-text">${m.content}</p>
            </div>
        `).join('');
    } else {
        memContainer.innerHTML = '<p class="placeholder-text">No memories recorded yet.</p>';
    }

    // 3. Urgent Action Items
    const actContainer = document.getElementById('dashboard-actions');
    const pendingActions = state.actionItems.filter(a => a.status === 'pending');
    if (pendingActions.length > 0) {
        actContainer.innerHTML = pendingActions.slice(0, 3).map(a => `
            <div class="action-card-item">
                <input type="checkbox" class="action-checkbox" onclick="toggleActionItem(${a.id}, this)">
                <div class="action-card-details">
                    <p class="action-desc">${a.description}</p>
                    <div class="action-meta-row">
                        <span class="action-assignee">${a.assigned_to || 'Unassigned'}</span>
                        <span class="action-due ${isOverdue(a.due_date) ? 'overdue' : ''}">Due: ${formatDate(a.due_date)}</span>
                        ${a.meeting_title ? `<span class="action-meeting-tag">${a.meeting_title}</span>` : ''}
                    </div>
                </div>
            </div>
        `).join('');
    } else {
        actContainer.innerHTML = '<p class="placeholder-text">All caught up! No pending items.</p>';
    }
}

async function runDashboardCrawl(meetingId) {
    const meeting = state.meetings.find(m => m.id === meetingId);
    if (!meeting || !meeting.research_url) {
        alert("This meeting does not have a research URL. Please add one in the Meetings tab.");
        return;
    }
    
    alert(`Starting pre-meeting crawl on ${meeting.research_url}... Swapping you to the meeting page.`);
    state.activeMeetingId = meetingId;
    switchTab('meetings');
    selectMeeting(meetingId);
    
    // Switch to research tab
    const tabHeaders = document.querySelectorAll('.meeting-tab-btn');
    tabHeaders.forEach(h => {
        if (h.getAttribute('data-meet-tab') === 'research') h.click();
    });
    
    await runMeetingCrawl();
}

// ─────────────────────────────────────────────────────────────
//  Calendar Sync Tab
// ─────────────────────────────────────────────────────────────

async function fetchCalendarEvents() {
    const container = document.getElementById('calendar-events-list');
    container.innerHTML = '<div class="spinner"></div><p style="text-align:center; font-size: 13px; color: var(--text-secondary); margin-top:10px;">Checking Google Calendar integrations...</p>';
    
    try {
        const res = await fetch(`${API_BASE}/calendar/meetings`);
        const events = await res.json();
        
        if (events.length > 0) {
            container.innerHTML = events.map(e => `
                <div class="cal-event-card">
                    <div class="cal-event-info">
                        <h5>${e.title}</h5>
                        <p>${e.description || 'No description available.'}</p>
                        <div class="cal-event-meta">
                            <span><i class="fa-regular fa-clock"></i> ${formatDateTime(e.meeting_date)}</span>
                            <span><i class="fa-solid fa-users"></i> ${e.attendees.join(', ')}</span>
                            ${e.research_url ? `<span><i class="fa-solid fa-link"></i> ${new URL(e.research_url).hostname}</span>` : ''}
                        </div>
                    </div>
                    <div>
                        ${e.imported ? `
                            <button class="btn btn-secondary" disabled>
                                <i class="fa-solid fa-check text-green"></i> Imported
                            </button>
                        ` : `
                            <button class="btn btn-primary" onclick="importCalendarEvent('${e.title}', '${e.description}', '${e.meeting_date}', '${e.research_url || ''}', this)">
                                Import to Memento
                            </button>
                        `}
                    </div>
                </div>
            `).join('');
        } else {
            container.innerHTML = '<p class="placeholder-text">No calendar events detected for the next 24 hours.</p>';
        }
    } catch (err) {
        container.innerHTML = '<p class="placeholder-text text-danger">Failed to load calendar events. Verify endpoint connection.</p>';
    }
}

async function importCalendarEvent(title, description, meetingDate, researchUrl, buttonEl) {
    buttonEl.disabled = true;
    buttonEl.innerHTML = '<div class="spinner" style="width:12px; height:12px;"></div> Syncing...';
    
    try {
        const response = await fetch(`${API_BASE}/meetings`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                title: title,
                description: description,
                meeting_date: meetingDate,
                research_url: researchUrl || null,
                status: 'upcoming'
            })
        });
        
        if (response.ok) {
            buttonEl.className = "btn btn-secondary";
            buttonEl.disabled = true;
            buttonEl.innerHTML = '<i class="fa-solid fa-check text-green"></i> Imported';
            
            // Refresh meetings and dashboard
            await refreshAllData();
        } else {
            buttonEl.disabled = false;
            buttonEl.innerHTML = "Import to Memento";
            alert("Failed to import calendar event.");
        }
    } catch (e) {
        buttonEl.disabled = false;
        buttonEl.innerHTML = "Import to Memento";
        console.error(e);
    }
}

// ─────────────────────────────────────────────────────────────
//  Meetings Screen
// ─────────────────────────────────────────────────────────────

function renderMeetingsScreen() {
    // 1. Split meetings list in sidebar
    const upcomingList = document.getElementById('upcoming-meetings-list');
    const completedList = document.getElementById('completed-meetings-list');
    
    const upcoming = state.meetings.filter(m => m.status === 'upcoming');
    const completed = state.meetings.filter(m => m.status === 'completed');
    
    const generateItemHTML = (m) => `
        <div class="meet-list-item ${state.activeMeetingId === m.id ? 'active' : ''}" onclick="selectMeeting(${m.id})" data-meeting-id="${m.id}">
            <div class="meet-list-item-title">${m.title}</div>
            <div class="meet-list-item-time">${formatDateTime(m.meeting_date)}</div>
        </div>
    `;

    if (upcoming.length > 0) {
        upcomingList.innerHTML = upcoming.map(generateItemHTML).join('');
    } else {
        upcomingList.innerHTML = '<p class="placeholder-text" style="font-size:11px; padding: 12px 0;">No upcoming syncs.</p>';
    }

    if (completed.length > 0) {
        completedList.innerHTML = completed.map(generateItemHTML).join('');
    } else {
        completedList.innerHTML = '<p class="placeholder-text" style="font-size:11px; padding: 12px 0;">No past records.</p>';
    }

    // Restore selected meeting details if active
    if (state.activeMeetingId) {
        selectMeeting(state.activeMeetingId);
    }
}

function filterMeetingsList() {
    const filterText = document.getElementById('meeting-filter').value.toLowerCase();
    const items = document.querySelectorAll('.meet-list-item');
    items.forEach(item => {
        const title = item.querySelector('.meet-list-item-title').textContent.toLowerCase();
        if (title.includes(filterText)) {
            item.style.display = 'block';
        } else {
            item.style.display = 'none';
        }
    });
}

function setupMeetingTabs() {
    const tabBtns = document.querySelectorAll('.meeting-tab-btn');
    tabBtns.forEach(btn => {
        btn.addEventListener('click', () => {
            // Remove active from all btns and contents
            document.querySelectorAll('.meeting-tab-btn').forEach(b => b.classList.remove('active'));
            document.querySelectorAll('.meeting-tab-content').forEach(c => c.classList.remove('active'));
            
            // Add active to current
            btn.classList.add('active');
            const tabId = btn.getAttribute('data-meet-tab');
            document.getElementById(`meet-tab-${tabId}`).classList.add('active');
        });
    });
}

async function selectMeeting(meetingId) {
    state.activeMeetingId = meetingId;
    
    // Highlight active in list
    document.querySelectorAll('.meet-list-item').forEach(item => {
        if (parseInt(item.getAttribute('data-meeting-id')) === meetingId) {
            item.classList.add('active');
        } else {
            item.classList.remove('active');
        }
    });

    // Fetch detail payload
    try {
        const res = await fetch(`${API_BASE}/meetings/${meetingId}`);
        if (!res.ok) return;
        const meeting = await res.json();
        
        // Show detail pane
        document.getElementById('meeting-details-content').classList.remove('hide');
        document.querySelector('.no-meeting-selected').classList.add('hide');
        
        // Fill details
        document.getElementById('detail-title').textContent = meeting.title;
        document.getElementById('detail-desc').textContent = meeting.description || "No description outline.";
        document.getElementById('detail-date').textContent = formatDateTime(meeting.meeting_date);
        
        const statusEl = document.getElementById('detail-status');
        statusEl.textContent = meeting.status;
        statusEl.className = `badge ${meeting.status}`;
        
        const urlContainer = document.getElementById('detail-url-container');
        const urlLink = document.getElementById('detail-research-url');
        if (meeting.research_url) {
            urlContainer.classList.remove('hide');
            urlLink.href = meeting.research_url;
            try {
                urlLink.textContent = new URL(meeting.research_url).hostname;
            } catch {
                urlLink.textContent = meeting.research_url;
            }
            document.getElementById('meet-research-url-input').value = meeting.research_url;
        } else {
            urlContainer.classList.add('hide');
            document.getElementById('meet-research-url-input').value = '';
        }

        // Render Contextual Agenda
        const agendaContainer = document.getElementById('agenda-markdown');
        if (meeting.agenda) {
            agendaContainer.innerHTML = parseMarkdown(meeting.agenda);
        } else {
            agendaContainer.innerHTML = `
                <div class="empty-markdown">
                    <i class="fa-solid fa-file-pen"></i>
                    <p>No agenda generated yet. Click <strong>Generate Agenda</strong> to compile research, actions, and memories.</p>
                </div>
            `;
        }
        
        // Render Pre-meeting Research Summary
        const researchOutput = document.getElementById('research-output-content');
        if (meeting.research_summary) {
            researchOutput.innerHTML = `
                <div class="markdown-container">
                    <h4>Pre-Meeting Website Analysis</h4>
                    ${parseMarkdown(meeting.research_summary)}
                    <details style="margin-top:20px; border-top:1px solid var(--border-color); padding-top:10px;">
                        <summary style="cursor:pointer; color:var(--text-secondary); font-size:12px;">View Extracted Web Markdown</summary>
                        <pre class="code-box" style="margin-top:10px; max-height:250px; overflow-y:auto;">${escapeHTML(meeting.research_markdown || '')}</pre>
                    </details>
                </div>
            `;
        } else {
            researchOutput.innerHTML = `
                <div class="empty-markdown">
                    <i class="fa-solid fa-globe"></i>
                    <p>Configure a research URL above and click <strong>Crawl Website</strong> to ingest pre-meeting news or documentation.</p>
                </div>
            `;
        }

        // Setup notes tab
        document.getElementById('meeting-transcript-input').value = meeting.transcript || '';
        
        const notesResults = document.getElementById('notes-results-view');
        if (meeting.status === 'completed') {
            notesResults.classList.remove('hide');
            document.getElementById('completed-summary-text').innerHTML = `
                <h5>Meeting Summary</h5>
                <p>${meeting.summary ? meeting.summary.replace(/\n/g, '<br>') : 'No summary generated.'}</p>
            `;
            
            // Extracted Memories
            const memList = document.getElementById('extracted-memories-list');
            if (meeting.memories && meeting.memories.length > 0) {
                memList.innerHTML = meeting.memories.map(m => `
                    <li><span class="memory-tag tag-${m.category}">${m.category}</span> ${m.content}</li>
                `).join('');
            } else {
                memList.innerHTML = '<li>No memories extracted.</li>';
            }
            
            // Extracted Action Items
            const actList = document.getElementById('extracted-actions-list');
            if (meeting.action_items && meeting.action_items.length > 0) {
                actList.innerHTML = meeting.action_items.map(a => `
                    <li><strong style="color:#fff;">${a.assigned_to || 'Unassigned'}</strong>: ${a.description}</li>
                `).join('');
            } else {
                actList.innerHTML = '<li>No action items extracted.</li>';
            }
        } else {
            notesResults.classList.add('hide');
        }
        
        // Reset Workspace active tab back to Agenda when selecting new meeting
        const activeSubTabBtn = document.querySelector('.meeting-tab-btn.active');
        if (activeSubTabBtn && activeSubTabBtn.getAttribute('data-meet-tab') !== 'agenda') {
            document.querySelector('.meeting-tab-btn[data-meet-tab="agenda"]').click();
        }

    } catch (e) {
        console.error(e);
    }
}

async function deleteCurrentMeeting() {
    if (!state.activeMeetingId) return;
    if (!confirm("Are you sure you want to delete this meeting? All associated action items will be removed.")) return;
    
    try {
        const response = await fetch(`${API_BASE}/meetings/${state.activeMeetingId}`, {
            method: 'DELETE'
        });
        if (response.ok) {
            state.activeMeetingId = null;
            document.getElementById('meeting-details-content').classList.add('hide');
            document.querySelector('.no-meeting-selected').classList.remove('hide');
            await refreshAllData();
            renderMeetingsScreen();
        } else {
            alert("Failed to delete meeting.");
        }
    } catch (err) {
        console.error(err);
    }
}

async function runMeetingCrawl() {
    if (!state.activeMeetingId) return;
    
    const urlInput = document.getElementById('meet-research-url-input');
    const url = urlInput.value.trim();
    if (!url) {
        alert("Please specify a URL to crawl.");
        return;
    }

    const loader = document.getElementById('research-loading-bar');
    const output = document.getElementById('research-output-content');
    
    loader.classList.remove('hide');
    output.classList.add('hide');
    
    try {
        // First save the updated research url back to database
        await fetch(`${API_BASE}/meetings/${state.activeMeetingId}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ research_url: url })
        });
        
        // Run crawl api call
        const response = await fetch(`${API_BASE}/research/crawl`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ url: url })
        });
        
        if (response.ok) {
            const data = await response.json();
            
            // Save findings to database
            await fetch(`${API_BASE}/meetings/${state.activeMeetingId}`, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    research_summary: data.summary,
                    research_markdown: data.markdown
                })
            });
            
            // Refresh details
            await refreshAllData();
            await selectMeeting(state.activeMeetingId);
            
        } else {
            const err = await response.json();
            alert(`Crawl failed: ${err.detail || 'Web crawler error'}`);
        }
    } catch (e) {
        console.error(e);
        alert("Network error during pre-meeting research.");
    } finally {
        loader.classList.add('hide');
        output.classList.remove('hide');
    }
}

async function generateAgenda() {
    if (!state.activeMeetingId) return;
    
    const btn = document.getElementById('btn-generate-agenda');
    const container = document.getElementById('agenda-markdown');
    
    const prevText = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = '<div class="spinner" style="width:12px; height:12px;"></div> Generating...';
    container.innerHTML = '<div class="spinner" style="display:block; margin:40px auto;"></div><p style="text-align:center; color:var(--text-secondary); font-size:12px;">Gathering historical Memento notes, pending action items, and pre-meeting research content to compile your agenda brief...</p>';
    
    try {
        const response = await fetch(`${API_BASE}/meetings/${state.activeMeetingId}/generate-agenda`, {
            method: 'POST'
        });
        if (response.ok) {
            const data = await response.json();
            container.innerHTML = parseMarkdown(data.agenda);
            // Sync overall meeting list so we capture updated details
            await refreshAllData();
        } else {
            container.innerHTML = '<p class="placeholder-text text-danger">Failed to generate agenda. Please check Gemini API connection.</p>';
        }
    } catch (e) {
        console.error(e);
        container.innerHTML = '<p class="placeholder-text text-danger">Network failure while generating agenda.</p>';
    } finally {
        btn.disabled = false;
        btn.innerHTML = prevText;
    }
}

async function saveMeetingNotes() {
    if (!state.activeMeetingId) return;
    const text = document.getElementById('meeting-transcript-input').value;
    
    try {
        const response = await fetch(`${API_BASE}/meetings/${state.activeMeetingId}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ transcript: text })
        });
        if (response.ok) {
            alert("Notes saved successfully!");
        } else {
            alert("Failed to save notes.");
        }
    } catch (e) {
        console.error(e);
    }
}

async function processMeetingTranscript() {
    if (!state.activeMeetingId) return;
    
    const text = document.getElementById('meeting-transcript-input').value.trim();
    if (text.length < 10) {
        alert("Please type or paste meeting transcript/raw notes before finalizing.");
        return;
    }
    
    const btn = document.getElementById('btn-process-transcript');
    const prevText = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = '<div class="spinner" style="width:12px; height:12px;"></div> Analyzing Transcript & Extracting Memories...';
    
    try {
        // Save notes first
        await fetch(`${API_BASE}/meetings/${state.activeMeetingId}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ transcript: text })
        });
        
        // Call process API
        const response = await fetch(`${API_BASE}/meetings/${state.activeMeetingId}/process-transcript`, {
            method: 'POST'
        });
        
        if (response.ok) {
            alert("Meeting completed! Long-term memories and action items have been compiled into your Memento database.");
            await refreshAllData();
            await selectMeeting(state.activeMeetingId);
            renderMeetingsScreen();
        } else {
            alert("Failed to process meeting notes. Check Gemini API status.");
        }
    } catch (e) {
        console.error(e);
        alert("Network error processing transcript.");
    } finally {
        btn.disabled = false;
        btn.innerHTML = prevText;
    }
}

// ─────────────────────────────────────────────────────────────
//  Memento Memory Tab
// ─────────────────────────────────────────────────────────────

function renderMemories() {
    const grid = document.getElementById('memento-items-grid');
    if (state.memories.length > 0) {
        grid.innerHTML = state.memories.map(m => `
            <div class="memory-item glass-card" style="min-height:120px;">
                <div class="memory-meta">
                    <span class="memory-tag tag-${m.category || 'general'}">${m.category || 'general'}</span>
                    <span class="memory-time">${formatDate(m.created_at)}</span>
                </div>
                <p class="memory-text" style="margin-top:10px; font-size:13px;">${m.content}</p>
                ${m.score !== undefined && m.score < 1.0 ? `<span style="font-size:10px; color:var(--text-muted); margin-top:8px;">Match relevance: ${(m.score * 100).toFixed(0)}%</span>` : ''}
                <button class="memory-delete-btn" onclick="deleteMemory(${m.id})">
                    <i class="fa-regular fa-trash-can"></i>
                </button>
            </div>
        `).join('');
    } else {
        grid.innerHTML = '<p class="placeholder-text" style="grid-column: 1 / span 3;">No memory records match the filter.</p>';
    }
}

let searchDebounceTimeout = null;
function triggerMemorySearch() {
    clearTimeout(searchDebounceTimeout);
    searchDebounceTimeout = setTimeout(async () => {
        const query = document.getElementById('memento-search-input').value.trim();
        const grid = document.getElementById('memento-items-grid');
        grid.innerHTML = '<div class="spinner" style="grid-column:1/span 3; margin:40px auto;"></div>';
        
        try {
            const res = await fetch(`${API_BASE}/memories/search?query=${encodeURIComponent(query)}`);
            state.memories = await res.json();
            renderMemories();
        } catch (e) {
            console.error(e);
        }
    }, 400); // 400ms debounce
}

async function deleteMemory(id) {
    if (!confirm("Are you sure you want to delete this fact from Memento memory?")) return;
    
    try {
        const res = await fetch(`${API_BASE}/memories/${id}`, { method: 'DELETE' });
        if (res.ok) {
            state.memories = state.memories.filter(m => m.id !== id);
            renderMemories();
            await refreshAllData();
        } else {
            alert("Failed to delete memory.");
        }
    } catch (e) {
        console.error(e);
    }
}

// ─────────────────────────────────────────────────────────────
//  Action Items Tab
// ─────────────────────────────────────────────────────────────

function renderActionItems() {
    const container = document.getElementById('action-items-container');
    const pendingTab = document.getElementById('action-tab-pending');
    const completedTab = document.getElementById('action-tab-completed');
    
    // Toggle active tab buttons
    if (state.activeActionTab === 'pending') {
        pendingTab.classList.add('active');
        completedTab.classList.remove('active');
    } else {
        pendingTab.classList.remove('active');
        completedTab.classList.add('active');
    }
    
    const items = state.actionItems.filter(a => a.status === state.activeActionTab);
    
    if (items.length > 0) {
        container.innerHTML = items.map(a => `
            <div class="action-card-item glass-card ${a.status === 'completed' ? 'completed' : ''}">
                <input type="checkbox" class="action-checkbox" ${a.status === 'completed' ? 'checked' : ''} onclick="toggleActionItem(${a.id}, this)">
                <div class="action-card-details">
                    <div style="display:flex; justify-content:space-between; align-items:flex-start;">
                        <p class="action-desc">${a.description}</p>
                        <button class="memory-delete-btn" style="position:static; opacity:1;" onclick="deleteActionItem(${a.id})">
                            <i class="fa-regular fa-trash-can"></i>
                        </button>
                    </div>
                    <div class="action-meta-row">
                        <span class="action-assignee"><i class="fa-regular fa-user"></i> ${a.assigned_to || 'Unassigned'}</span>
                        ${a.due_date ? `<span class="action-due ${a.status === 'pending' && isOverdue(a.due_date) ? 'overdue' : ''}"><i class="fa-regular fa-clock"></i> Due: ${formatDate(a.due_date)}</span>` : ''}
                        ${a.meeting_title ? `<span class="action-meeting-tag" onclick="navigateToMeeting(${a.meeting_id})"><i class="fa-regular fa-handshake"></i> ${a.meeting_title}</span>` : ''}
                    </div>
                </div>
            </div>
        `).join('');
    } else {
        container.innerHTML = `<p class="placeholder-text">No ${state.activeActionTab} action items found.</p>`;
    }
}

function toggleActionBoardTab(tabName) {
    state.activeActionTab = tabName;
    renderActionItems();
}

async function toggleActionItem(id, checkboxEl) {
    const isCompleted = checkboxEl.checked;
    const newStatus = isCompleted ? 'completed' : 'pending';
    
    try {
        const response = await fetch(`${API_BASE}/action-items/${id}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ status: newStatus })
        });
        
        if (response.ok) {
            // Update local state
            const item = state.actionItems.find(a => a.id === id);
            if (item) item.status = newStatus;
            
            // Slight visual fade out before refresh
            checkboxEl.closest('.action-card-item').style.opacity = '0.3';
            setTimeout(() => {
                renderActionItems();
                updateCounters();
                renderDashboard();
            }, 300);
        } else {
            checkboxEl.checked = !isCompleted; // rollback
            alert("Failed to update status.");
        }
    } catch (e) {
        checkboxEl.checked = !isCompleted;
        console.error(e);
    }
}

async function deleteActionItem(id) {
    if (!confirm("Delete this action item?")) return;
    try {
        const res = await fetch(`${API_BASE}/action-items/${id}`, { method: 'DELETE' });
        if (res.ok) {
            state.actionItems = state.actionItems.filter(a => a.id !== id);
            renderActionItems();
            updateCounters();
            renderDashboard();
        }
    } catch (e) {
        console.error(e);
    }
}

function navigateToMeeting(id) {
    state.activeMeetingId = id;
    switchTab('meetings');
}

// ─────────────────────────────────────────────────────────────
//  Stakeholders Tab
// ─────────────────────────────────────────────────────────────

function renderStakeholders() {
    const grid = document.getElementById('stakeholders-cards-grid');
    if (state.stakeholders.length > 0) {
        grid.innerHTML = state.stakeholders.map(s => `
            <div class="st-card glass-card ${state.activeStakeholderId === s.id ? 'active' : ''}" onclick="selectStakeholder(${s.id})">
                <div class="avatar">${s.name.split(' ').map(n=>n[0]).join('').substring(0,2)}</div>
                <div class="st-info">
                    <h4>${s.name}</h4>
                    <p>${s.role || 'Stakeholder'}</p>
                    <p style="color:var(--text-muted); font-size:10px; margin-top:2px;">${s.email || ''}</p>
                </div>
            </div>
        `).join('');
    } else {
        grid.innerHTML = '<p class="placeholder-text" style="grid-column:1/span 2;">No stakeholders added yet.</p>';
    }

    if (state.activeStakeholderId) {
        selectStakeholder(state.activeStakeholderId);
    }
}

function selectStakeholder(id) {
    state.activeStakeholderId = id;
    
    // Highlight
    document.querySelectorAll('.st-card').forEach(c => {
        c.classList.remove('active');
    });
    
    const stakeholder = state.stakeholders.find(s => s.id === id);
    if (!stakeholder) return;

    // Show details profile
    document.getElementById('stakeholder-profile-content').classList.remove('hide');
    document.querySelector('.no-stakeholder-selected').classList.add('hide');

    document.getElementById('profile-name').textContent = stakeholder.name;
    document.getElementById('profile-role').textContent = stakeholder.role || 'Stakeholder';
    document.getElementById('profile-email').textContent = stakeholder.email || 'No email provided';
    document.getElementById('profile-avatar').textContent = stakeholder.name.split(' ').map(n=>n[0]).join('').substring(0,2);

    document.getElementById('profile-preferences-input').value = stakeholder.preferences || '';
    document.getElementById('profile-notes-input').value = stakeholder.notes || '';
}

async function saveStakeholderProfile() {
    if (!state.activeStakeholderId) return;
    const pref = document.getElementById('profile-preferences-input').value;
    const notes = document.getElementById('profile-notes-input').value;
    
    const sh = state.stakeholders.find(s => s.id === state.activeStakeholderId);
    if (!sh) return;
    
    try {
        const res = await fetch(`${API_BASE}/stakeholders/${state.activeStakeholderId}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                name: sh.name,
                role: sh.role,
                email: sh.email,
                preferences: pref,
                notes: notes
            })
        });
        
        if (res.ok) {
            alert("Stakeholder preferences updated!");
            await refreshAllData();
            renderStakeholders();
        } else {
            alert("Failed to update profile.");
        }
    } catch (e) {
        console.error(e);
    }
}

async function deleteCurrentStakeholder() {
    if (!state.activeStakeholderId) return;
    if (!confirm("Are you sure you want to delete this stakeholder's profile?")) return;
    
    try {
        const res = await fetch(`${API_BASE}/stakeholders/${state.activeStakeholderId}`, {
            method: 'DELETE'
        });
        
        if (res.ok) {
            state.activeStakeholderId = null;
            document.getElementById('stakeholder-profile-content').classList.add('hide');
            document.querySelector('.no-stakeholder-selected').classList.remove('hide');
            await refreshAllData();
            renderStakeholders();
        } else {
            alert("Failed to delete profile.");
        }
    } catch (e) {
        console.error(e);
    }
}

// ─────────────────────────────────────────────────────────────
//  Research Lab Tab (Standalone Scraper)
// ─────────────────────────────────────────────────────────────

async function runStandaloneCrawl() {
    const urlInput = document.getElementById('crawler-url-input');
    const url = urlInput.value.trim();
    if (!url) {
        alert("Please enter a URL to scrape.");
        return;
    }

    const loader = document.getElementById('crawler-loading-bar');
    const view = document.getElementById('crawler-results-view');
    
    loader.classList.remove('hide');
    view.classList.add('hide');
    
    try {
        const res = await fetch(`${API_BASE}/research/crawl`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ url: url })
        });
        
        if (res.ok) {
            const data = await res.json();
            view.classList.remove('hide');
            
            document.getElementById('crawler-summary-output').innerHTML = parseMarkdown(data.summary);
            document.getElementById('crawler-markdown-output').textContent = data.markdown;
        } else {
            const err = await res.json();
            alert(`Crawl failed: ${err.detail || 'API error'}`);
        }
    } catch (e) {
        console.error(e);
        alert("Scraping failed due to network interface error.");
    } finally {
        loader.classList.add('hide');
    }
}

// ─────────────────────────────────────────────────────────────
//  Form Submission Handlers & Modals
// ─────────────────────────────────────────────────────────────

function showCreateMeetingModal() {
    showModal('modal-meeting');
    // Set default date to tomorrow
    const tomorrow = new Date();
    tomorrow.setDate(tomorrow.getDate() + 1);
    tomorrow.setHours(10, 0, 0, 0);
    // Convert to timezone string matches datetime-local format
    const offset = tomorrow.getTimezoneOffset();
    const localTomorrow = new Date(tomorrow.getTime() - (offset*60*1000));
    document.getElementById('meet-date').value = localTomorrow.toISOString().slice(0, 16);
}

function showAddMemoryModal() {
    showModal('modal-memory');
    // Populate meeting list dropdown selector
    const select = document.getElementById('mem-meeting');
    select.innerHTML = '<option value="">None (Independent memory)</option>' + 
        state.meetings.map(m => `<option value="${m.id}">${m.title}</option>`).join('');
}

function showAddActionModal() {
    showModal('modal-action');
    const select = document.getElementById('act-meeting');
    select.innerHTML = '<option value="">None</option>' + 
        state.meetings.map(m => `<option value="${m.id}">${m.title}</option>`).join('');
    
    // Set default due date to 5 days from now
    const fiveDays = new Date();
    fiveDays.setDate(fiveDays.getDate() + 5);
    document.getElementById('act-due').value = fiveDays.toISOString().slice(0, 10);
}

function showAddStakeholderModal() {
    showModal('modal-stakeholder');
}

function showModal(modalId) {
    document.getElementById(modalId).classList.add('show');
}

function hideModal(modalId) {
    document.getElementById(modalId).classList.remove('show');
}

function setupFormHandlers() {
    // 1. Create Meeting
    document.getElementById('create-meeting-form').addEventListener('submit', async (e) => {
        e.preventDefault();
        const payload = {
            title: document.getElementById('meet-title').value,
            description: document.getElementById('meet-desc').value,
            meeting_date: new Date(document.getElementById('meet-date').value).toISOString(),
            status: document.getElementById('meet-status').value,
            research_url: document.getElementById('meet-url').value || null
        };
        
        try {
            const res = await fetch(`${API_BASE}/meetings`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });
            if (res.ok) {
                const data = await res.json();
                hideModal('modal-meeting');
                document.getElementById('create-meeting-form').reset();
                await refreshAllData();
                renderMeetingsScreen();
                // Select newly created meeting
                selectMeeting(data.id);
                switchTab('meetings');
            } else {
                alert("Failed to create meeting.");
            }
        } catch (err) {
            console.error(err);
        }
    });

    // 2. Add Memory
    document.getElementById('create-memory-form').addEventListener('submit', async (e) => {
        e.preventDefault();
        const meetingId = document.getElementById('mem-meeting').value;
        const payload = {
            content: document.getElementById('mem-content').value,
            category: document.getElementById('mem-category').value,
            meeting_id: meetingId ? parseInt(meetingId) : null
        };
        
        try {
            const res = await fetch(`${API_BASE}/memories`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });
            if (res.ok) {
                hideModal('modal-memory');
                document.getElementById('create-memory-form').reset();
                await refreshAllData();
                renderMemories();
            } else {
                alert("Failed to add memory fact.");
            }
        } catch (err) {
            console.error(err);
        }
    });

    // 3. Add Action Item
    document.getElementById('create-action-form').addEventListener('submit', async (e) => {
        e.preventDefault();
        const meetingId = document.getElementById('act-meeting').value;
        const payload = {
            description: document.getElementById('act-desc').value,
            assigned_to: document.getElementById('act-assignee').value || "Unassigned",
            due_date: document.getElementById('act-due').value || null,
            meeting_id: meetingId ? parseInt(meetingId) : null
        };
        
        try {
            const res = await fetch(`${API_BASE}/action-items`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });
            if (res.ok) {
                hideModal('modal-action');
                document.getElementById('create-action-form').reset();
                await refreshAllData();
                renderActionItems();
            }
        } catch (err) {
            console.error(err);
        }
    });

    // 4. Add Stakeholder
    document.getElementById('create-stakeholder-form').addEventListener('submit', async (e) => {
        e.preventDefault();
        const payload = {
            name: document.getElementById('st-name').value,
            role: document.getElementById('st-role').value || null,
            email: document.getElementById('st-email').value || null,
            preferences: document.getElementById('st-preferences').value || null,
            notes: document.getElementById('st-notes').value || null
        };
        
        try {
            const res = await fetch(`${API_BASE}/stakeholders`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });
            if (res.ok) {
                const data = await res.json();
                hideModal('modal-stakeholder');
                document.getElementById('create-stakeholder-form').reset();
                await refreshAllData();
                state.activeStakeholderId = data.id;
                renderStakeholders();
            } else {
                const err = await res.json();
                alert(err.detail || "Failed to create profile.");
            }
        } catch (err) {
            console.error(err);
        }
    });

    // 5. Mock Calendar Config submit
    document.getElementById('calendar-config-form').addEventListener('submit', (e) => {
        e.preventDefault();
        alert("Google OAuth connection credentials updated successfully! In a live GCP production environment, this triggers authorization callback. Standard sandbox mock calendar is active.");
    });
}

// ─────────────────────────────────────────────────────────────
//  Formatters & Utility Functions
// ─────────────────────────────────────────────────────────────

function formatDateTime(isoString) {
    if (!isoString) return "N/A";
    const date = new Date(isoString);
    return date.toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' }) + ' at ' + 
           date.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
}

function formatDate(isoString) {
    if (!isoString) return "No date";
    const date = new Date(isoString);
    return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
}

function isOverdue(dateString) {
    if (!dateString) return false;
    const d = new Date(dateString);
    const today = new Date();
    today.setHours(0,0,0,0);
    return d < today;
}

function escapeHTML(str) {
    return str
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
}

// Simple regular-expression markdown rendering engine
function parseMarkdown(md) {
    if (!md) return '';
    let html = escapeHTML(md);
    
    // Headers
    html = html.replace(/^### (.*?)$/gm, '<h3>$1</h3>');
    html = html.replace(/^## (.*?)$/gm, '<h2>$1</h2>');
    html = html.replace(/^# (.*?)$/gm, '<h1>$1</h1>');
    
    // Bullet Points
    html = html.replace(/^\- (.*?)$/gm, '<ul><li>$1</li></ul>');
    html = html.replace(/^\* (.*?)$/gm, '<ul><li>$1</li></ul>');
    
    // Merge consecutive list blocks
    html = html.replace(/<\/ul>\s*<ul>/g, '');
    
    // Bold
    html = html.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
    
    // Blockquotes
    html = html.replace(/^&gt; (.*?)$/gm, '<blockquote>$1</blockquote>');
    
    // Line breaks
    html = html.replace(/\n\n/g, '<p></p>');
    html = html.replace(/\n/g, '<br>');
    
    return html;
}
