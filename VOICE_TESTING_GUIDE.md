# Voice Feature Testing Guide

## Problem
Voice recording is not producing transcription output.

## What I've Added

### 1. Enhanced Debug Logging
- **Frontend (chat.js)**: Added console.log statements showing audio blob details
- **Frontend (speechAPI.js)**: Added detailed logging for every API call
- **Backend (speech.py)**: Added logging for incoming requests

### 2. Test Page
Created `frontend/test_voice.html` - A dedicated diagnostic page

## How to Test

### Option 1: Use the Test Page (Recommended)

1. **Make sure backend is running**:
   ```bash
   cd sis-chatbot
   python -m uvicorn backend.main:app --reload
   ```

2. **Open the test page**:
   ```
   http://localhost:5500/test_voice.html
   ```

3. **Follow the steps on the page**:
   - Step 1: Check browser support ✓
   - Step 2: Record audio (it will auto-test transcription)
   - Step 3: Check backend health

4. **Watch the log panel** at the bottom - it will show exactly what's happening

### Option 2: Test in the Main App

1. **Open browser console** (F12 → Console tab)

2. **Login to the app** as usual

3. **Go to chatbot page**

4. **Click the microphone button** and speak

5. **Watch the console** - You'll now see detailed logs like:
   ```
   === Speech API Transcribe ===
   Audio blob: 45678 bytes, type: audio/webm
   Access token present: true
   Filename: audio_1234567890.webm
   Sending request to: http://localhost:8000/api/v1/speech/transcribe
   Response status: 200 OK
   Success response: {text: "hello world", language: "en"}
   ```

6. **Also check the backend console** - You'll see:
   ```
   INFO: Received transcription request - File: audio_xxx.webm, Content-Type: audio/webm
   INFO: Processing audio file: audio_xxx.webm (45678 bytes), Officer: xxx
   ```

## Common Issues and Solutions

### Issue 1: "No output" / Nothing happens

**Check:**
- Open browser console (F12) - Are there any errors?
- Check backend console - Is it receiving the request?
- Use test_voice.html to isolate the problem

### Issue 2: 400 Bad Request

**Possible causes:**
1. **Unsupported audio format**
   - Check browser console: What MIME type is being used?
   - Backend supports: webm, wav, ogg, mp3
   
2. **Empty audio file**
   - Check blob size in console
   - Must be > 0 bytes and duration > 500ms

3. **Authentication failed**
   - Token expired or invalid
   - Try logging out and logging in again

### Issue 3: Speech model not loaded

**Check backend startup logs:**
```bash
# You should see:
✅ Speech service initialized (model: small)

# If you see:
⚠️  Speech service initialization warning: ...
# Then the model failed to load
```

**Solution:**
```bash
# Test the model directly:
cd sis-chatbot
python test_speech_direct.py
```

This will:
- Download the model if needed (~150MB, one-time)
- Test if it can initialize
- Show any errors

### Issue 4: Model downloading on first use

**First time running?**
- The Faster-Whisper model will auto-download (~150MB)
- This can take 2-5 minutes depending on your connection
- It only happens once
- Watch the backend console for download progress

## What to Share if Still Not Working

If you still can't get output, please share:

1. **Browser console output** when you try to record
   - Open F12 → Console
   - Click record, speak, stop
   - Copy ALL the console output

2. **Backend console output** at the same time
   - What appears in the terminal running uvicorn

3. **Result of test_voice.html**
   - Open test_voice.html
   - Run all 3 steps
   - Screenshot or copy the log panel

4. **Result of test_speech_direct.py**:
   ```bash
   cd sis-chatbot
   python test_speech_direct.py
   ```

## Quick Diagnostic Commands

```bash
# 1. Check if backend is running
curl http://localhost:8000/api/v1/speech/health

# Should return: {"status":"ready","model":"small"}

# 2. Test model loading
cd sis-chatbot
python test_speech_direct.py

# 3. Check requirements installed
pip show faster-whisper
```

## Notes

- Voice recording needs HTTPS or localhost (browser security)
- Microphone permission must be granted
- First model download can take a few minutes
- Model size is ~150MB (downloaded to cache automatically)
