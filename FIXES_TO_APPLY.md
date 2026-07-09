# Quick Fix Guide - Apply These Changes Now

## 🔴 CRITICAL FIX #1: District Code Attribute Error

**File:** `backend/routers/chat.py`  
**Line:** ~398-404 (in jurisdiction_summary intent)

**FIND THIS CODE:**
```python
structured_data = {
    "jurisdiction": {
        "district": {"name": d.name if d else "N/A", "code": d.code if d else "N/A"},
        # ...
    }
}
```

**REPLACE WITH:**
```python
structured_data = {
    "jurisdiction": {
        "district": {"name": d.name if d else "N/A", "code": d.district_code if d else "N/A"},
        # ...
    }
}
```

---

## 🔴 CRITICAL FIX #2: Remove Token from sessionStorage

### Part A: Update Login Handler

**File:** `frontend/js/auth.js`  
**Function:** `handleLogin()`  
**Line:** ~183-192

**FIND THIS CODE:**
```javascript
// Save officer data to sessionStorage
const officerData = {
    access_token: data.data.access_token,  // ❌ SECURITY RISK
    officer_id: data.data.officer_id,
    officer_name: data.data.officer_name,
    officer_name_tamil: data.data.officer_name_tamil,
    employee_id: data.data.employee_id,
    jurisdiction_type: data.data.jurisdiction_type,
    jurisdiction_name: data.data.jurisdiction_name
};
```

**REPLACE WITH:**
```javascript
// Save officer data to sessionStorage (NO TOKEN - using HTTPOnly cookie)
const officerData = {
    // access_token removed - now using HTTPOnly cookie only
    officer_id: data.data.officer_id,
    officer_name: data.data.officer_name,
    officer_name_tamil: data.data.officer_name_tamil,
    employee_id: data.data.employee_id,
    jurisdiction_type: data.data.jurisdiction_type,
    jurisdiction_name: data.data.jurisdiction_name
};
```

### Part B: Update Auth Check Functions

**File:** `frontend/js/auth.js`  
**Function:** `checkAuth()`  
**Line:** ~328-350

**FIND THIS CODE:**
```javascript
const response = await fetch(`${API_BASE_URL}/api/v1/auth/me`, {
    method: 'GET',
    headers: {
        'Authorization': `Bearer ${data.access_token}`  // ❌ REMOVE
    },
    credentials: 'include'
});
```

**REPLACE WITH:**
```javascript
const response = await fetch(`${API_BASE_URL}/api/v1/auth/me`, {
    method: 'GET',
    credentials: 'include'  // ✅ Cookie sent automatically, no header needed
});
```

**Also update `checkExistingSession()` at line ~42-55 with the same change.**

### Part C: Update Chat.js API Calls

**File:** `frontend/js/chat.js`  
**Multiple functions need updating**

**FIND ALL INSTANCES OF:**
```javascript
headers: {
    'Authorization': `Bearer ${officerData.access_token}`,
    // ...
}
```

**REPLACE WITH:**
```javascript
headers: {
    // Authorization header removed - using HTTPOnly cookie
    // ...
}
```

**Or if Authorization is the only header:**
```javascript
// Remove entire headers object if it only contained Authorization
```

**Functions to update in chat.js:**
1. `checkAuth()` - line ~254
2. `createNewSession()` - line ~279
3. `callChatAPI()` - line ~458
4. `loadSessionHistory()` - line ~670
5. `handleRecordingStop()` - line ~1006 (for speechAPI.transcribe)

**Example for createNewSession:**
```javascript
async function createNewSession() {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 5000);
    
    try {
        const response = await fetch(`${API_BASE_URL}/api/v1/chat/sessions`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            credentials: 'include',  // ✅ Cookie handles auth
            signal: controller.signal
        });
        
        // ... rest of function
    }
}
```

---

## 🟠 HIGH PRIORITY FIX: Add Database Indexes

**File:** `backend/models.py`  
**Class:** `Application`  
**Line:** ~305-313 (in __table_args__)

**FIND THIS CODE:**
```python
__table_args__ = (
    CheckConstraint(...),
    Index('idx_app_officer', 'assigned_officer_id'),
    Index('idx_app_stage', 'current_stage'),
    Index('idx_app_status', 'current_status'),
    Index('idx_app_type', 'application_type'),
    Index('idx_app_submission_date', 'submission_date'),
)
```

**REPLACE WITH:**
```python
__table_args__ = (
    CheckConstraint(...),
    Index('idx_app_officer', 'assigned_officer_id'),
    Index('idx_app_stage', 'current_stage'),
    Index('idx_app_status', 'current_status'),
    Index('idx_app_type', 'application_type'),
    Index('idx_app_submission_date', 'submission_date'),
    # NEW: Composite indexes for common query patterns
    Index('idx_app_officer_status', 'assigned_officer_id', 'current_status'),
    Index('idx_app_officer_overdue', 'assigned_officer_id', 'is_overdue'),
    Index('idx_app_officer_type', 'assigned_officer_id', 'application_type'),
)
```

**After changing, create a migration:**
```bash
# If using Alembic:
alembic revision --autogenerate -m "Add composite indexes to applications table"
alembic upgrade head

# If not using migrations, run SQL directly:
# CREATE INDEX idx_app_officer_status ON applications(assigned_officer_id, current_status);
# CREATE INDEX idx_app_officer_overdue ON applications(assigned_officer_id, is_overdue);
# CREATE INDEX idx_app_officer_type ON applications(assigned_officer_id, application_type);
```

---

## 🟠 HIGH PRIORITY FIX: Implement Table Pagination

**File:** `frontend/js/dataTable.js`  
**Function:** `createTableHTML()`  
**Line:** ~178 (where rows are sliced)

**FIND THIS CODE:**
```javascript
// Calculate if we need pagination (more than 10 rows)
const needsPagination = !disablePagination && rows.length > 10;
const displayRows = needsPagination ? rows.slice(0, 10) : rows;
```

**ADD AFTER THIS (before the table HTML generation):**
```javascript
// Store full dataset for pagination
const fullDataset = rows;
```

**THEN UPDATE `createTableHTML` to store the dataset:**
```javascript
// At the end of createTableHTML, before returning:
tableHTML += '</div>';

// IMPORTANT: Return both HTML and dataset
return { html: tableHTML, fullDataset: fullDataset };
```

**UPDATE `renderDataTable` function to handle the new return format:**
```javascript
function renderDataTable(container, data) {
    // ... existing validation ...
    
    if (!tableConfig) {
        console.warn('Unknown data structure, cannot render table');
        return;
    }

    // Create table HTML - NOW RETURNS OBJECT
    const tableResult = createTableHTML(tableConfig);
    container.innerHTML = tableResult.html;
    
    // Store full dataset on container for pagination
    const tableCard = container.querySelector('.data-table-card');
    if (tableCard && tableResult.fullDataset) {
        tableCard._fullDataset = tableResult.fullDataset;
        tableCard._currentPage = 1;
        tableCard._tableConfig = tableConfig;
    }
    
    // ... rest of function
}
```

**UPDATE `handlePagination` function (replace the placeholder):**
```javascript
function handlePagination(event) {
    const button = event.currentTarget;
    const direction = button.getAttribute('data-page');
    const tableCard = button.closest('.data-table-card');
    
    if (!tableCard || !tableCard._fullDataset || !tableCard._tableConfig) {
        console.warn('Pagination data not available');
        return;
    }
    
    const fullData = tableCard._fullDataset;
    const config = tableCard._tableConfig;
    let currentPage = tableCard._currentPage || 1;
    const rowsPerPage = 10;
    const totalPages = Math.ceil(fullData.length / rowsPerPage);
    
    // Calculate new page
    if (direction === 'next' && currentPage < totalPages) {
        currentPage++;
    } else if (direction === 'prev' && currentPage > 1) {
        currentPage--;
    } else {
        return; // No change needed
    }
    
    // Calculate row range
    const startIdx = (currentPage - 1) * rowsPerPage;
    const endIdx = Math.min(startIdx + rowsPerPage, fullData.length);
    const pageRows = fullData.slice(startIdx, endIdx);
    
    // Re-render table body
    const tbody = tableCard.querySelector('tbody');
    if (!tbody) return;
    
    tbody.innerHTML = '';
    pageRows.forEach(row => {
        const tr = document.createElement('tr');
        config.columns.forEach(col => {
            const td = document.createElement('td');
            const value = row[col] !== undefined && row[col] !== null ? row[col] : 'N/A';
            td.textContent = value;
            tr.appendChild(td);
        });
        tbody.appendChild(tr);
    });
    
    // Update pagination info
    const paginationInfo = tableCard.querySelector('.pagination-info');
    if (paginationInfo) {
        paginationInfo.textContent = `Showing ${startIdx + 1}-${endIdx} of ${fullData.length}`;
    }
    
    const paginationPage = tableCard.querySelector('.pagination-page');
    if (paginationPage) {
        paginationPage.textContent = `Page ${currentPage} of ${totalPages}`;
    }
    
    // Update button states
    const prevBtn = tableCard.querySelector('[data-page="prev"]');
    const nextBtn = tableCard.querySelector('[data-page="next"]');
    
    if (prevBtn) prevBtn.disabled = (currentPage === 1);
    if (nextBtn) nextBtn.disabled = (currentPage === totalPages);
    
    // Store current page
    tableCard._currentPage = currentPage;
}
```

---

## 🟡 MEDIUM PRIORITY FIX: Add Data Validation

**File:** `backend/services/postgres.py`  
**Function:** `get_officer_applications()`  
**Line:** ~25-30 (start of try block)

**ADD THIS CODE at the start of the function:**
```python
async def get_officer_applications(
    db: AsyncSession,
    officer: OfficerContext,
    status: Optional[Any] = None,
    application_type: Optional[str] = None
) -> Dict[str, Any]:
    """
    Get applications assigned to officer with optional filters...
    """
    # VALIDATION: Check officer context
    if not officer or not officer.officer_id:
        logger.error("Invalid officer context provided")
        return {"count": 0, "applications": [], "error": "Invalid officer context"}
    
    try:
        # ... existing code ...
```

**AND ADD VALIDATION in the loop where you build app_rows:**
```python
for app in applications:
    sn = app.survey_number
    block = sn.block if sn else None
    ward = block.ward if block else None
    town = ward.town if ward else None
    
    # VALIDATION: Log missing relationships
    if not sn:
        logger.warning(f"Application {app.application_number} missing survey_number relationship")
    elif not block:
        logger.warning(f"Survey {sn.survey_no} (app {app.application_number}) missing block relationship")
    elif not ward:
        logger.warning(f"Block {block.block_number} (app {app.application_number}) missing ward relationship")
    elif not town:
        logger.warning(f"Ward {ward.ward_number} (app {app.application_number}) missing town relationship")
    
    app_rows.append({
        # ... existing code ...
    })
```

---

## Testing Checklist After Applying Fixes

### ✅ Test 1: Authentication
- [ ] Login with valid credentials
- [ ] Check browser DevTools → Application → Cookies → verify `sis_access_token` exists
- [ ] Check browser DevTools → Application → Session Storage → verify NO `access_token` field
- [ ] Navigate to chatbot page
- [ ] Verify chat API calls work without Authorization header

### ✅ Test 2: District Code Fix
- [ ] Go to chatbot
- [ ] Ask: "What is my jurisdiction?"
- [ ] Verify response includes district code without error
- [ ] Check browser console for no AttributeError

### ✅ Test 3: Table Rendering
- [ ] Ask: "Show me pending applications"
- [ ] Verify table renders with Town and Ward columns
- [ ] Verify values are NOT "N/A" (if data exists)
- [ ] Check browser console for warnings about missing relationships

### ✅ Test 4: Pagination
- [ ] Ask for query that returns > 10 results
- [ ] Verify pagination controls appear
- [ ] Click "Next" button
- [ ] Verify rows 11-20 appear
- [ ] Click "Previous" button
- [ ] Verify rows 1-10 appear again

### ✅ Test 5: Performance
- [ ] Run query for 100+ applications
- [ ] Verify query completes in < 500ms (check Network tab)
- [ ] Verify browser doesn't freeze during rendering

---

## Deployment Steps

1. **Backup Database:**
   ```bash
   pg_dump -U postgres sis_chatbot > backup_before_fixes.sql
   ```

2. **Apply Code Changes:**
   - Apply all fixes listed above
   - Test locally first

3. **Run Database Migrations:**
   ```bash
   # Create indexes
   alembic upgrade head
   # OR run SQL manually if not using Alembic
   ```

4. **Clear Client Caches:**
   - Ask users to hard refresh (Ctrl+Shift+R)
   - Or version your JS files (chat.js?v=2)

5. **Monitor Logs:**
   ```bash
   tail -f logs/app.log | grep "ERROR\|WARNING"
   ```

6. **Verify Production:**
   - Test authentication flow
   - Test data table rendering
   - Test pagination
   - Check performance metrics

---

## Rollback Plan (If Something Goes Wrong)

1. **Code Rollback:**
   ```bash
   git revert HEAD
   ```

2. **Database Rollback:**
   ```bash
   # If indexes cause issues
   DROP INDEX IF EXISTS idx_app_officer_status;
   DROP INDEX IF EXISTS idx_app_officer_overdue;
   DROP INDEX IF EXISTS idx_app_officer_type;
   ```

3. **Restore Previous State:**
   ```bash
   psql -U postgres sis_chatbot < backup_before_fixes.sql
   ```

---

## Need Help?

If you encounter issues while applying these fixes:

1. Check the error message carefully
2. Look for the file and line number
3. Compare with the "FIND THIS CODE" examples above
4. Ensure you're replacing the ENTIRE code block, not just part of it
5. Test each fix individually before moving to the next

**Priority Order:**
1. Fix #1 (District Code) - 5 minutes
2. Fix #2 (Token Security) - 30 minutes
3. Fix #3 (Database Indexes) - 10 minutes
4. Fix #4 (Pagination) - 1 hour
5. Fix #5 (Validation) - 30 minutes

**Total Time: ~2.5 hours**

Good luck! 🚀
