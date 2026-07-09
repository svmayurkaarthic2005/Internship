# Speech Transcription Troubleshooting Guide

## Current Issue
Getting **400 Bad Request** error when trying to use voice input feature.

## Recent Improvements

### 1. Enhanced Backend Logging
- Added detailed logging in `backend/routers/speech.py` to track:
  - Incoming file details (filename, content-type)
  - File size validation
  - Officer authentication
  - Processing status

### 2. Improved Frontend Error Handling
- Enhanced error messages in `frontend/js/chat.js` to show:
  - Actual backend error messages
  - Audio format issues
  - Specific error details in console

### 3. Added Test Script
- Created `test_speech_direct.py` to test speech service independently

## Common Causes of 400 Bad Request

### 1. Audio Format Not Supported
**Check:** Browser might be sending audio in unsupported format
**Solution:** 
- Check browser console for the actual MIME type being sent
- Verify `voiceRecorder.js` is detecting correct format
- Backend supports: webm, wav, ogg, mpeg, mp3

### 2. Empty Audio File
**Check:** Audio blob might be empty or too small
**Solution:**
- Minimum recording duration: 500ms (enforced in frontend)
- Check if `audioChunks` array is being populated

### 3. Authentication Issues
**Check:** JWT token might be expired or invalid
**Solution:**
- Verify `officerData.access_token` is valid
- Check if token is being sent in Authorization header
- Try logging in again to get fresh token

### 4. Speech Model Not Initialized
**Check:** Backend might have failed to load Faster-Whisper model
**Solution:**
- Check backend startup logs for speech service initialization
- Run `python test_speech_direct.py` to verify model loading
- Model downloads automatically on first run (~50-150MB)

## Debugging Steps

### Step 1: Check Backend Logs
Look for these log entries when you try to record:
```
INFO: Received transcription request - File: audio_xxx.webm, Content-Type: audio/webm
```

### Step 2: Check Browser Console
When recording, check for:
- MediaRecorder MIME type being used
- Audio blob size
- Actual error message from backend

### Step 3: Test Speech Service Directly
```bash
cd sis-chatbot
python test_speech_direct.py
```

This will verify if the Faster-Whisper model can load successfully.

### Step 4: Test with CURL
```bash
# Get your access token from browser (check localStorage or Network tab)
TOKEN="your_jwt_token_here"

# Create a test audio file or use existing one
curl -X POST http://localhost:8000/api/v1/speech/transcribe \
  -H "Authorization: Bearer $TOKEN" \
  -F "audio=@test_audio.wav"
```

### Step 5: Check Speech Service Health
```bash
curl http://localhost:8000/api/v1/speech/health
```

Should return:
```json
{
  "status": "ready",
  "model": "small"
}
```

## Expected Workflow

1. **User clicks microphone button**
   - Requests microphone permission
   - Starts MediaRecorder with best supported format

2. **User speaks and clicks stop**
   - MediaRecorder stops and creates audio blob
   - Frontend validates duration (min 500ms)

3. **Frontend sends to backend**
   - Creates FormData with audio file
   - Includes JWT token in Authorization header
   - POSTs to `/api/v1/speech/transcribe`

4. **Backend processes**
   - Validates authentication
   - Validates audio format
   - Saves to temporary file
   - Runs Faster-Whisper transcription
   - Returns text and detected language

5. **Frontend displays result**
   - Fills text into message input
   - User can edit before sending

## What to Check Based on Your Error

Since you're getting 400 Bad Request, check:

1. **Look at the improved backend logs** - They now show exactly what file format was received
2. **Check browser console** - See the actual error message from backend
3. **Verify authentication** - 400 could also be auth-related

## Next Steps

1. Try recording again and check the **backend console** for the new detailed logs
2. Check the **browser console** for the improved error message
3. If issue persists, share:
   - Backend log line: "Received transcription request - File: ..."
   - Browser console error message
   - Result of `python test_speech_direct.py`
