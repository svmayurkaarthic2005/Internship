# Speech Recognition Error Diagnosis Guide

## Current Status
✅ Audio format issue FIXED (MIME type normalization working)
⚠️ NEW ERROR: "Speech recognition failed" - Backend accepts audio but transcription fails

## What This Means
The error changed from 400 (bad request) to 500 (server error), which means:
- ✅ Audio file is being received correctly
- ✅ Format validation is passing
- ❌ The Faster-Whisper transcription engine is failing

## Step-by-Step Diagnosis

### Step 1: Check Backend Terminal (MOST IMPORTANT)
The backend logs will show the real error. Look for:

```bash
ERROR: Speech transcription error: [actual error message]
Traceback...
```

Common errors you might see:
- `FFmpeg not found` - Need to install FFmpeg
- `RuntimeError: Model not initialized` - Model failed to load
- `No speech detected` - Audio is silent or too short
- `Connection error` - Model download failed
- `File format not supported` - Despite passing validation

### Step 2: Test Speech Model Directly
```bash
cd sis-chatbot
python test_speech_direct.py
```

This will:
- ✅ Test if Faster-Whisper can load
- ✅ Show if FFmpeg is missing
- ✅ Download the model if needed (~150MB first time)
- ✅ Display clear error messages

Expected output:
```
✅ Model loaded successfully!
   - Model size: small
   - Device: cpu
   - Compute Type: int8
```

### Step 3: Check Audio Recording Quality

**In browser console** (F12), when you stop recording you'll now see:
```
📊 Audio Recording Details:
  - Size: 45678 bytes
  - Type: audio/webm;codecs=opus
  - Duration: 5234 ms
```

**Check these values**:
- ✅ Size > 10,000 bytes (at least 10KB for 2-3 seconds)
- ✅ Duration > 1000ms (at least 1 second)
- ❌ If size < 1000 bytes - recording is empty or failed

### Step 4: Test Recording in Isolation
Open the test page: `http://localhost:5500/test_voice.html`

This page will:
1. Check browser support
2. Test recording
3. Show audio blob details
4. Automatically try transcription
5. Display all errors clearly

### Step 5: Download and Play the Recording
Add this to browser console after recording:
```javascript
// After you see the audio blob logged:
const url = URL.createObjectURL(audioBlob);
window.open(url);
// OR download it:
const a = document.createElement("a");
a.href = URL.createObjectURL(audioBlob);
a.download = "test.webm";
a.click();
```

**Play the file**:
- ✅ If you hear your voice clearly - recording works
- ❌ If it's silent - microphone issue or browser permission denied

## Common Causes and Solutions

### Cause 1: FFmpeg Not Installed
**Error**: `FFmpeg not found`

**Solution**:
```bash
# Windows (with Chocolatey):
choco install ffmpeg

# Windows (manual):
# Download from https://ffmpeg.org/download.html
# Add to PATH

# Mac:
brew install ffmpeg

# Linux:
sudo apt install ffmpeg
```

**Verify installation**:
```bash
ffmpeg -version
```

### Cause 2: Speech Model Not Loaded
**Error**: `RuntimeError: Model not initialized` or `model is None`

**Solution**:
```bash
# Test model loading:
cd sis-chatbot
python test_speech_direct.py

# If it fails, try reinstalling:
pip install --upgrade faster-whisper
```

**First time**: Model downloads automatically (~150MB). Watch backend console for:
```
Downloading model...
Model downloaded successfully
```

### Cause 3: Empty or Corrupted Audio
**Error**: `No speech detected` or file size < 1KB

**Causes**:
- Microphone not working
- Browser permission denied
- Recording stopped too quickly
- Microphone muted in OS

**Solution**:
```javascript
// Check microphone permission in browser console:
navigator.permissions.query({ name: "microphone" }).then(console.log)
// Should return: state: "granted"

// Test microphone access:
navigator.mediaDevices.getUserMedia({ audio: true })
    .then(() => console.log("✅ Microphone access OK"))
    .catch(e => console.error("❌ Microphone error:", e));
```

### Cause 4: Internet Connection (First Time Only)
**Error**: Connection failed during model download

**Solution**:
- Ensure internet connection is stable
- Model downloads once on first use
- Cached for future use in `~/.cache/huggingface/`

### Cause 5: Audio Format Issue (Despite Validation)
**Error**: Format-related error in transcription

**Solution**: Try forcing WAV format in voiceRecorder.js:
```javascript
// In getSupportedMimeType(), try forcing:
return 'audio/wav';
```

## What to Share for Further Help

If still not working, share:

### 1. Backend Console Output
Copy the complete error from FastAPI terminal when you try to record.
Look for:
```
ERROR: Speech transcription error: ...
Traceback (most recent call last):
...
```

### 2. Test Script Output
```bash
cd sis-chatbot
python test_speech_direct.py
```
Copy the complete output.

### 3. Browser Console Logs
When recording, check console (F12). You'll see:
```
📊 Audio Recording Details:
  - Size: ??? bytes
  - Type: ???
  - Duration: ??? ms
```

### 4. FFmpeg Check
```bash
ffmpeg -version
# OR
which ffmpeg  # Linux/Mac
where ffmpeg  # Windows
```

### 5. Test Page Results
Open `http://localhost:5500/test_voice.html` and share what you see in the log panel.

## Quick Diagnostic Checklist

Run these in order:

```bash
# 1. Check FFmpeg
ffmpeg -version

# 2. Test speech model
cd sis-chatbot
python test_speech_direct.py

# 3. Check requirements
pip show faster-whisper

# 4. Start backend and watch for errors
python -m uvicorn backend.main:app --reload

# 5. In browser, open test page
# http://localhost:5500/test_voice.html
```

## Expected Flow When Working

1. **Model loads at startup**: Backend logs show `✅ Speech service initialized (model: small)`
2. **Recording**: Browser shows recording UI with timer
3. **Stop**: Console shows audio blob with size > 10KB
4. **Transcription**: Backend processes in 1-5 seconds
5. **Result**: Text appears in input field

## Next Steps

1. **Run the test script**: `python test_speech_direct.py`
2. **Check backend logs** when you record
3. **Share the actual error** from backend terminal

The backend error message is the key to solving this!
