/**
 * Chat Module - Phase 6
 * Handles chatbot interactions, message rendering, and session management
 */

// Configuration
const API_BASE_URL = window.API_BASE_URL || 'http://localhost:8000';
if (!window.API_BASE_URL) {
    window.API_BASE_URL = API_BASE_URL;
}

// State Management
let currentSessionId = null;
let isTyping = false;
let messageHistory = [];
let officerData = null;

// DOM Elements
const chatMessages = document.getElementById('chatMessages');
const messageInput = document.getElementById('messageInput');
const sendBtn = document.getElementById('sendBtn');
const quickSuggestions = document.getElementById('quickSuggestions');
const languageIndicator = document.getElementById('languageIndicator');
const languageText = document.getElementById('languageText');
const newChatBtn = document.getElementById('newChatBtn');
const logoutBtn = document.getElementById('logoutBtn');
const mobileMenuBtn = document.getElementById('mobileMenuBtn');
const chatSidebar = document.getElementById('chatSidebar');
const sessionHistoryList = document.getElementById('sessionHistoryList');

// Initialize on page load
document.addEventListener('DOMContentLoaded', () => {
    initChat();
});

/**
 * Initialize chat application
 */
async function initChat() {
    console.log('=== Chat Initialization Started ===');
    
    try {
        // Check authentication
        console.log('Step 1: Checking authentication...');
        const officer = await checkAuth();
        if (!officer) {
            console.error('Authentication failed - no officer data');
            return;
        }
        console.log('✓ Auth successful:', officer.employee_id);
        
        officerData = officer;
        
        // Update officer info
        console.log('Step 2: Updating officer info...');
        updateOfficerInfo(officer);
        console.log('✓ Officer info updated');
        
        // Create new chat session with retry
        console.log('Step 3: Creating chat session...');
        let sessionCreated = false;
        let retries = 3;
        
        while (!sessionCreated && retries > 0) {
            try {
                await createNewSession();
                sessionCreated = true;
                console.log('✓ Session created successfully');
            } catch (error) {
                retries--;
                console.log(`Session creation failed, retries left: ${retries}`, error.message);
                if (retries === 0) {
                    throw new Error('Failed to create session after 3 attempts');
                }
                await new Promise(resolve => setTimeout(resolve, 1000));
            }
        }
        
        // Show welcome message
        console.log('Step 4: Rendering welcome message...');
        renderWelcomeMessage();
        console.log('✓ Welcome message rendered');
        
        // Setup event listeners
        console.log('Step 5: Setting up event listeners...');
        setupEventListeners();
        console.log('✓ Event listeners setup');
        
        // Load session history (non-blocking)
        console.log('Step 6: Loading session history...');
        loadSessionHistory().catch(err => console.log('Could not load history:', err.message));
        
        // Initialize Lucide icons
        if (typeof lucide !== 'undefined') {
            lucide.createIcons();
            console.log('✓ Lucide icons initialized');
        }
        
        console.log('=== Chat Initialization Complete ===');
        
    } catch (error) {
        console.error('=== INITIALIZATION ERROR ===');
        console.error('Error details:', error);
        console.error('Stack trace:', error.stack);
        
        // Still show the chat interface but with error message
        if (chatMessages) {
            chatMessages.innerHTML = `
                <div class="message message-assistant">
                    <div class="message-avatar">
                        <i data-lucide="alert-circle" class="avatar-icon"></i>
                    </div>
                    <div class="message-content-wrapper">
                        <div class="message-content">
                            <strong>Connection Error</strong><br><br>
                            Unable to connect to the chat server.<br><br>
                            Error: ${error.message}<br><br>
                            Please try:<br>
                            • Refreshing the page<br>
                            • Logging out and logging back in<br>
                            • Contacting support if the issue persists
                        </div>
                    </div>
                </div>
            `;
        }
        
        // Still setup basic listeners
        setupEventListeners();
        
        if (typeof lucide !== 'undefined') {
            lucide.createIcons();
        }
    }
}

/**
 * Check authentication and get officer data
 * NOTE: auth.js also defines checkAuth() but returns only result.data (missing access_token).
 * This version merges sessionStorage data (which has access_token) with server data.
 */
async function checkAuth() {
    const storedData = sessionStorage.getItem('officer_data');
    
    if (!storedData) {
        window.location.href = 'login.html';
        return null;
    }
    
    try {
        const data = JSON.parse(storedData);
        
        // Verify session with a timeout so a dead backend doesn't hang forever
        const controller = new AbortController();
        const timeoutId = setTimeout(() => controller.abort(), 8000);
        
        const response = await fetch(`${API_BASE_URL}/api/v1/auth/me`, {
            headers: {
                'Authorization': `Bearer ${data.access_token}`
            },
            credentials: 'include',
            signal: controller.signal
        });
        
        clearTimeout(timeoutId);
        
        if (!response.ok) {
            sessionStorage.removeItem('officer_data');
            window.location.href = 'login.html';
            return null;
        }
        
        const result = await response.json();
        // Merge: keep access_token from sessionStorage, enrich with server profile data
        return { ...data, ...result.data, access_token: data.access_token };
        
    } catch (error) {
        console.error('Auth check failed:', error);
        sessionStorage.removeItem('officer_data');
        window.location.href = 'login.html';
        return null;
    }
}

/**
 * Update officer information in UI
 */
function updateOfficerInfo(officer) {
    // Header - check if elements exist before updating
    const officerNameEl = document.getElementById('officerName');
    const employeeIdEl = document.getElementById('employeeId');
    const officerCardNameEl = document.getElementById('officerCardName');
    const officerJurisdictionEl = document.getElementById('officerJurisdiction');
    const officerInitialsEl = document.getElementById('officerInitials');
    const officerAvatarEl = document.getElementById('officerAvatar');
    
    if (officerNameEl) officerNameEl.textContent = officer.officer_name;
    if (employeeIdEl) employeeIdEl.textContent = officer.employee_id;
    if (officerCardNameEl) officerCardNameEl.textContent = officer.officer_name;
    if (officerJurisdictionEl) {
        officerJurisdictionEl.textContent = `${officer.jurisdiction_type}: ${officer.jurisdiction_name}`;
    }
    
    // Avatar initials
    const initials = officer.officer_name
        .split(' ')
        .map(n => n[0])
        .join('')
        .toUpperCase()
        .substring(0, 2);
    
    if (officerInitialsEl) officerInitialsEl.textContent = initials;
    if (officerAvatarEl) officerAvatarEl.textContent = initials;
    
    console.log('Officer info updated:', officer.employee_id);
}

/**
 * Create new chat session
 */
async function createNewSession() {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 5000); // 5 second timeout
    
    try {
        const response = await fetch(`${API_BASE_URL}/api/v1/chat/sessions`, {
            method: 'POST',
            headers: {
                'Authorization': `Bearer ${officerData.access_token}`,
                'Content-Type': 'application/json'
            },
            credentials: 'include',
            signal: controller.signal
        });
        
        clearTimeout(timeoutId);
        
        if (!response.ok) {
            const errorText = await response.text();
            throw new Error(`HTTP ${response.status}: ${errorText}`);
        }
        
        const data = await response.json();
        currentSessionId = data.data.session_id;
        console.log('Session created:', currentSessionId);
        
    } catch (error) {
        clearTimeout(timeoutId);
        if (error.name === 'AbortError') {
            throw new Error('Session creation timed out');
        }
        throw error;
    }
}

/**
 * Render welcome message
 */
function renderWelcomeMessage() {
    const welcomeMessage = `வணக்கம்! I'm your SIS AI Assistant. I can help you with:

• Survey numbers and sub-divisions
• ISD, NISD, and Merge applications
• Field visit scheduling
• Application status tracking
• Workflow questions
• Workload management

How can I assist you today?`;
    
    renderMessage('assistant', welcomeMessage, new Date().toISOString(), 'en', false);
}

/**
 * Setup event listeners
 */
function setupEventListeners() {
    // Send button
    if (sendBtn) {
        sendBtn.addEventListener('click', sendMessage);
    }
    
    // Message input
    if (messageInput) {
        messageInput.addEventListener('input', handleInputChange);
        messageInput.addEventListener('keydown', handleKeyDown);
    }
    
    // Quick suggestions
    if (quickSuggestions) {
        const chips = quickSuggestions.querySelectorAll('.suggestion-chip');
        chips.forEach(chip => {
            chip.addEventListener('click', () => {
                const message = chip.getAttribute('data-message');
                messageInput.value = message;
                handleInputChange();
                sendMessage();
            });
        });
    }
    
    // New chat button
    if (newChatBtn) {
        newChatBtn.addEventListener('click', handleNewChat);
    }
    
    // Logout button
    if (logoutBtn) {
        logoutBtn.addEventListener('click', handleLogout);
    }
    
    // Mobile menu button
    if (mobileMenuBtn) {
        mobileMenuBtn.addEventListener('click', toggleMobileSidebar);
    }
}

/**
 * Handle input change (enable/disable send button, detect language)
 */
function handleInputChange() {
    const text = messageInput.value.trim();
    sendBtn.disabled = !text || isTyping;
    
    // Detect language
    if (text) {
        const language = detectLanguage(text);
        updateLanguageIndicator(language);
        
        // Auto-resize textarea
        messageInput.style.height = 'auto';
        messageInput.style.height = Math.min(messageInput.scrollHeight, 120) + 'px';
    }
}

// Safe wrapper — languageIndicator/languageText don't exist in the current chatbot.html
const _languageText = document.getElementById('languageText');
const _languageIndicator = document.getElementById('languageIndicator');

/**
 * Handle keyboard shortcuts
 */
function handleKeyDown(event) {
    // Enter without Shift sends message
    if (event.key === 'Enter' && !event.shiftKey) {
        event.preventDefault();
        if (!sendBtn.disabled) {
            sendMessage();
        }
    }
}

/**
 * Detect language in text
 */
function detectLanguage(text) {
    // Count Tamil Unicode characters (U+0B80–U+0BFF)
    const tamilChars = (text.match(/[\u0B80-\u0BFF]/g) || []).length;
    const totalChars = text.length;
    const tamilPercentage = (tamilChars / totalChars) * 100;
    
    const hasEnglish = /[a-zA-Z]/.test(text);
    const hasTamil = tamilChars > 0;
    
    if (tamilPercentage > 20) {
        return 'ta';
    } else if (hasTamil && hasEnglish) {
        return 'tanglish';
    } else {
        return 'en';
    }
}

/**
 * Update language indicator
 */
function updateLanguageIndicator(language) {
    const labels = {
        'en': 'EN',
        'ta': 'தமிழ்',
        'tanglish': 'EN+தமிழ்'
    };
    // Guard: these elements don't exist in the current chatbot.html layout
    if (_languageText) _languageText.textContent = labels[language] || 'EN';
    if (_languageIndicator) _languageIndicator.setAttribute('data-lang', language);
}

/**
 * Send message to chatbot
 */
async function sendMessage() {
    const text = messageInput.value.trim();
    
    if (!text || isTyping || !currentSessionId) {
        return;
    }
    
    // Hide quick suggestions
    if (quickSuggestions) {
        quickSuggestions.style.display = 'none';
    }
    
    // Render user message
    renderMessage('user', text, new Date().toISOString(), detectLanguage(text));
    
    // Clear input
    messageInput.value = '';
    messageInput.style.height = 'auto';
    sendBtn.disabled = true;
    isTyping = true;
    
    // Show typing indicator
    showTypingIndicator();
    
    // Abort controller so we can cancel if the LLM hangs
    const controller = new AbortController();
    // 90 second hard timeout — LLMs can be slow but shouldn't run forever
    const timeoutId = setTimeout(() => {
        controller.abort();
        console.warn('sendMessage: stream timed out after 90s');
    }, 90000);
    
    try {
        console.log('=== Sending message to API ===');
        console.log('Message:', text);
        console.log('Session ID:', currentSessionId);
        
        // Send to API
        const response = await fetch(`${API_BASE_URL}/api/v1/chat/stream`, {
            method: 'POST',
            headers: {
                'Authorization': `Bearer ${officerData.access_token}`,
                'Content-Type': 'application/json'
            },
            credentials: 'include',
            signal: controller.signal,
            body: JSON.stringify({
                message: text,
                session_id: currentSessionId,
                language: 'auto'
            })
        });
        
        console.log('Response status:', response.status);
        console.log('Response headers:', Object.fromEntries(response.headers.entries()));
        
        // Remove typing indicator now that the server has responded
        removeTypingIndicator();
        
        if (!response.ok) {
            const errText = await response.text().catch(() => '');
            throw new Error(`Server error ${response.status}: ${errText || 'Failed to get response'}`);
        }
        
        // Read SSE Stream
        const reader = response.body.getReader();
        const decoder = new TextDecoder('utf-8');
        let aiResponse = '';
        
        console.log('=== Starting to read stream ===');
        
        // Create an empty message div to stream into
        const messageDiv = document.createElement('div');
        messageDiv.className = 'message message-assistant';
        const time = new Date().toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' });
        
        messageDiv.innerHTML = `
            <div class="message-avatar">
                <i data-lucide="bot" class="avatar-icon"></i>
            </div>
            <div class="message-content-wrapper">
                <div class="message-content" id="streaming-content">...</div>
                <div class="message-footer">
                    <span class="message-time">${time}</span>
                    <button class="btn-copy" onclick="copyMessage(this)" aria-label="Copy message">
                        <i data-lucide="copy" class="copy-icon"></i>
                    </button>
                </div>
            </div>
        `;
        chatMessages.appendChild(messageDiv);
        
        if (typeof lucide !== 'undefined') {
            lucide.createIcons();
        }
        
        const contentDiv = messageDiv.querySelector('#streaming-content');
        
        // Read stream chunks until done
        let buffer = '';
        let chunkCount = 0;
        
        while (true) {
            const { value, done } = await reader.read();
            
            if (done) {
                console.log('=== Stream complete ===');
                console.log('Total chunks received:', chunkCount);
                console.log('Total response length:', aiResponse.length);
                break;
            }
            
            chunkCount++;
            
            // Accumulate partial chunks to handle split SSE frames
            const chunkText = decoder.decode(value, { stream: true });
            buffer += chunkText;
            
            if (chunkCount % 5 === 0) {
                console.log(`Chunk ${chunkCount}: received ${chunkText.length} bytes, buffer size: ${buffer.length}`);
            }
            
            // Process all complete SSE events (separated by \n\n)
            const events = buffer.split('\n\n');
            // Keep the last (possibly incomplete) event in the buffer
            buffer = events.pop();
            
            for (const event of events) {
                const line = event.trim();
                if (line.startsWith('data: ')) {
                    try {
                        const parsed = JSON.parse(line.slice(6));
                        if (parsed.content) {
                            aiResponse += parsed.content;
                            contentDiv.innerHTML = formatBotMessage(aiResponse);
                            scrollToBottom();
                        }
                    } catch (e) {
                        console.warn('Could not parse SSE JSON:', line.substring(0, 100), e);
                    }
                }
            }
        }
        
        // Handle any remaining buffer content
        if (buffer.trim()) {
            const line = buffer.trim();
            if (line.startsWith('data: ')) {
                try {
                    const parsed = JSON.parse(line.slice(6));
                    if (parsed.content) {
                        aiResponse += parsed.content;
                        contentDiv.innerHTML = formatBotMessage(aiResponse);
                    }
                } catch (e) {
                    console.warn('Could not parse final SSE JSON:', e);
                }
            }
        }
        
        // Check if we got any response
        if (!aiResponse) {
            console.error('No content received from stream!');
            contentDiv.innerHTML = '<span style="color: orange;">⚠️ No response received. Please try again.</span>';
        } else {
            console.log('✓ Response received and displayed');
        }
        
        contentDiv.removeAttribute('id');
        
        // Add to history
        if (aiResponse) {
            messageHistory.push({ role: 'assistant', content: aiResponse, timestamp: new Date().toISOString(), language: 'auto' });
        }
        
    } catch (error) {
        removeTypingIndicator();
        if (error.name === 'AbortError') {
            showToast('Response timed out. The AI may be busy — please try again.', 'warning');
        } else {
            console.error('Send message error:', error);
            showToast('Failed to get response. Please try again.', 'error');
        }
    } finally {
        clearTimeout(timeoutId);
        isTyping = false;
        handleInputChange();
    }
}

/**
 * Handle Application Chip Click
 */
window.handleAppChipClick = function(element) {
    const appNumber = element.getAttribute('data-app');
    if (appNumber) {
        const query = `What is the status of ${appNumber}?`;
        if (messageInput) {
            messageInput.value = query;
            handleInputChange();
            sendMessage();
        }
    }
}

/**
 * Render message in chat
 */
function renderMessage(role, content, timestamp, language, showCopy = true) {
    const messageDiv = document.createElement('div');
    messageDiv.className = `message message-${role}`;
    
    // Format timestamp
    const time = new Date(timestamp).toLocaleTimeString('en-US', {
        hour: '2-digit',
        minute: '2-digit'
    });
    
    if (role === 'assistant') {
        messageDiv.innerHTML = `
            <div class="message-avatar">
                <i data-lucide="bot" class="avatar-icon"></i>
            </div>
            <div class="message-content-wrapper">
                <div class="message-content">${formatBotMessage(content)}</div>
                <div class="message-footer">
                    <span class="message-time">${time}</span>
                    ${showCopy ? `<button class="btn-copy" onclick="copyMessage(this)" aria-label="Copy message">
                        <i data-lucide="copy" class="copy-icon"></i>
                    </button>` : ''}
                </div>
            </div>
        `;
    } else {
        messageDiv.innerHTML = `
            <div class="message-content-wrapper">
                <div class="message-content">${escapeHtml(content)}</div>
                <div class="message-footer">
                    <span class="message-time">${time}</span>
                </div>
            </div>
        `;
    }
    
    chatMessages.appendChild(messageDiv);
    
    // Reinitialize Lucide icons
    if (typeof lucide !== 'undefined') {
        lucide.createIcons();
    }
    
    // Scroll to bottom
    scrollToBottom();
    
    // Add to history
    messageHistory.push({ role, content, timestamp, language });
}

/**
 * Format bot message with markdown-light
 */
function formatBotMessage(text) {
    let formatted = escapeHtml(text);
    
    // Bold text **text**
    formatted = formatted.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
    
    // Inline code `code`
    formatted = formatted.replace(/`(.*?)`/g, '<code>$1</code>');
    
    // Convert line breaks
    formatted = formatted.replace(/\n/g, '<br>');
    
    // Bullet lists (• or -)
    formatted = formatted.replace(/^[•\-]\s+(.+)$/gm, '<li>$1</li>');
    if (formatted.includes('<li>')) {
        formatted = formatted.replace(/(<li>.*<\/li>)/s, '<ul>$1</ul>');
    }
    
    // Numbered lists
    formatted = formatted.replace(/^\d+\.\s+(.+)$/gm, '<li>$1</li>');
    if (formatted.includes('<li>') && /^\d+\./.test(text)) {
        formatted = formatted.replace(/(<li>.*<\/li>)/s, '<ol>$1</ol>');
    }
    
    // Application Number chips
    formatted = formatted.replace(/\b((?:ISD|NISD|MERGE)\/\w+\/\d+\/\d+)\b/gi, '<span class="suggestion-chip" data-app="$1" onclick="handleAppChipClick(this)" style="cursor:pointer; display:inline-block; margin:2px;">$1</span>');
    
    return formatted;
}

/**
 * Escape HTML to prevent XSS
 */
function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

/**
 * Show typing indicator
 */
function showTypingIndicator() {
    const indicator = document.createElement('div');
    indicator.className = 'message message-assistant typing-indicator';
    indicator.id = 'typingIndicator';
    indicator.innerHTML = `
        <div class="message-avatar">
            <i data-lucide="bot" class="avatar-icon"></i>
        </div>
        <div class="message-content-wrapper">
            <div class="typing-dots">
                <span class="dot"></span>
                <span class="dot"></span>
                <span class="dot"></span>
            </div>
            <span class="typing-text">Searching knowledge base...</span>
        </div>
    `;
    
    chatMessages.appendChild(indicator);
    
    // Reinitialize Lucide icons
    if (typeof lucide !== 'undefined') {
        lucide.createIcons();
    }
    
    scrollToBottom();
}

/**
 * Remove typing indicator
 */
function removeTypingIndicator() {
    const indicator = document.getElementById('typingIndicator');
    if (indicator) {
        indicator.remove();
    }
}

/**
 * Scroll chat to bottom
 */
function scrollToBottom() {
    chatMessages.scrollTop = chatMessages.scrollHeight;
}

/**
 * Copy message to clipboard
 */
window.copyMessage = function(button) {
    const messageContent = button.closest('.message-content-wrapper').querySelector('.message-content');
    const text = messageContent.innerText;
    
    navigator.clipboard.writeText(text).then(() => {
        showToast('Copied to clipboard!', 'success');
        
        // Change icon temporarily
        const icon = button.querySelector('.copy-icon');
        icon.setAttribute('data-lucide', 'check');
        lucide.createIcons();
        
        setTimeout(() => {
            icon.setAttribute('data-lucide', 'copy');
            lucide.createIcons();
        }, 2000);
    }).catch(err => {
        console.error('Copy failed:', err);
        showToast('Failed to copy', 'error');
    });
};

/**
 * Load session history
 */
async function loadSessionHistory() {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 3000); // 3 second timeout
    
    try {
        const response = await fetch(`${API_BASE_URL}/api/v1/chat/sessions`, {
            headers: {
                'Authorization': `Bearer ${officerData.access_token}`
            },
            credentials: 'include',
            signal: controller.signal
        });
        
        clearTimeout(timeoutId);
        
        if (!response.ok) {
            throw new Error('Failed to load sessions');
        }
        
        const data = await response.json();
        renderSessionHistory(data.data.sessions);
        
    } catch (error) {
        clearTimeout(timeoutId);
        console.log('Could not load session history:', error.message);
        // Don't throw - this is non-critical
    }
}

/**
 * Render session history in sidebar
 */
function renderSessionHistory(sessions) {
    if (!sessionHistoryList) return;
    
    sessionHistoryList.innerHTML = '';
    
    if (!sessions || sessions.length === 0) {
        sessionHistoryList.innerHTML = '<p class="empty-history">No previous chats</p>';
        return;
    }
    
    // Show last 10 sessions
    sessions.slice(0, 10).forEach(session => {
        const item = document.createElement('div');
        item.className = 'session-item';
        if (session.session_id === currentSessionId) {
            item.classList.add('active');
        }
        
        const date = new Date(session.started_at).toLocaleDateString('en-US', {
            month: 'short',
            day: 'numeric'
        });
        
        item.innerHTML = `
            <div class="session-info">
                <span class="session-title">Chat Session</span>
                <span class="session-date">${date}</span>
            </div>
        `;
        
        item.addEventListener('click', () => {
            // Load this session (future enhancement)
            showToast('Loading previous sessions coming soon', 'info');
        });
        
        sessionHistoryList.appendChild(item);
    });
}

/**
 * Handle new chat
 */
async function handleNewChat() {
    // Clear current chat
    chatMessages.innerHTML = '';
    messageHistory = [];
    
    // Create new session
    await createNewSession();
    
    // Show welcome message
    renderWelcomeMessage();
    
    // Show quick suggestions
    if (quickSuggestions) {
        quickSuggestions.style.display = 'block';
    }
    
    // Reload session history
    await loadSessionHistory();
    
    showToast('New chat started', 'success');
}

/**
 * Handle logout
 */
async function handleLogout() {
    try {
        sessionStorage.removeItem('officer_data');
        window.location.href = 'login.html';
    } catch (error) {
        console.error('Logout error:', error);
    }
}

/**
 * Toggle mobile sidebar
 */
function toggleMobileSidebar() {
    if (chatSidebar) {
        chatSidebar.classList.toggle('mobile-open');
    }
}

/**
 * Show toast notification
 */
function showToast(message, type = 'info') {
    const toastContainer = document.getElementById('toastContainer');
    if (!toastContainer) return;
    
    const toast = document.createElement('div');
    toast.className = `toast toast-${type}`;
    
    const icons = {
        success: 'check-circle',
        error: 'alert-circle',
        warning: 'alert-triangle',
        info: 'info'
    };
    
    toast.innerHTML = `
        <i data-lucide="${icons[type]}" class="toast-icon"></i>
        <span class="toast-message">${message}</span>
    `;
    
    toastContainer.appendChild(toast);
    
    // Reinitialize icons
    if (typeof lucide !== 'undefined') {
        lucide.createIcons();
    }
    
    // Slide in
    setTimeout(() => {
        toast.classList.add('show');
    }, 10);
    
    // Auto dismiss after 3 seconds
    setTimeout(() => {
        toast.classList.remove('show');
        setTimeout(() => {
            toast.remove();
        }, 300);
    }, 3000);
}

// Export for external use
window.chatModule = {
    sendMessage,
    copyMessage,
    showToast
};
