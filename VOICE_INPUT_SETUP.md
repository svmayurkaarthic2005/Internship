# Voice Input Setup Guide

Complete guide for setting up cross-browser voice input using Faster-Whisper.

## Overview

This implementation replaces Web Speech API with:
- **Frontend:** MediaRecorder API (works in all modern browsers)
- **Backend:** Faster-Whisper (free, open-source, offline-capable)

## Features

✅ **Cross-browser compatible** - Firefox, Chrome, Edge, Safari  
✅ **Free and open-source** - No API keys or cloud services required  
✅ **Offline capable** - Works without internet (after model download)  
✅ **Privacy-friendly** - Audio processing happens on your server  
✅ **Production-ready** - Proper error handling and user feedback  

## Installation

### 1. Install Python Dependencies

```bash
cd sis-chatbot
pip install faster-whisper
```

Or install all dependencies:
```bash
pip install -r requirements.txt
```

### 2. Download Whisper Model

The first time you start the server, Faster-Whisper will automatically download the "small" model (~500MB).

Available models:
- `tiny` - Fastest, lowest accuracy (~75MB)
- `base` - Fast, decent accuracy (~150MB)
- `small` - **Default**, good accuracy (~500MB)  
- `medium` - Slower, better accuracy (~1.5GB)
- `large` - Slowest, best accuracy (~3GB)

To change the model, edit `backend/services/speech_service.py`:
```python
self.model_size = "base"  # Change from "small" to "base"
```

### 3. Start the Backend

```bash
cd sis-chatbot
uvicorn backend.main:app --reload --port 8000
```

You should see:
```
✅ Speech service initialized (model: small)
```

### 4. Open the Frontend

Navigate to:
```
http://localhost:5500/frontend/chatbot.html
```

Or use Live Server in VS Code.

## Usage

### For Users

1. Click the microphone button 🎤
2. Allow microphone permission when prompted
3. Speak your message
4. Click microphone again to stop (or wait for auto-stop)
5. Review transcribed text
6. Edit if needed
7. Click send ✈️

### Recording Controls

- **Auto-stop:** After 60 seconds
- **Manual stop:** Click microphone button again
- **Visual feedback:**
  - Red pulsing button while recording
  - Timer shows elapsed time
  - Toast notifications for status

## Troubleshooting

### Backend Issues

**Problem:** `ModuleNotFoundError: No module named 'faster_whisper'`  
**Solution:** 
```bash
pip install faster-whisper
```

**Problem:** Model download fails  
**Solution:** 
- Check internet connection
- Try smaller model: `self.model_size = "tiny"`
- Manual download from [Hugging Face](https://huggingface.co/guillaumekln)

**Problem:** Transcription is slow  
**Solution:**
- Use GPU (change `device="cpu"` to `device="cuda"` in `speech_service.py`)
- Use smaller model (`tiny` or `base`)
- Reduce `beam_size` in transcribe function

### Frontend Issues

**Problem:** Microphone permission denied  
**Solution:** 
- Click lock icon in browser address bar
- Allow microphone access
- Refresh page

**Problem:** No audio recorded  
**Solution:**
- Check microphone is connected and working
- Test in browser settings
- Try different browser

**Problem:** "Voice input not supported"  
**Solution:**
- Update browser to latest version
- MediaRecorder API requires modern browser

### Cross-Browser Compatibility

| Browser | Version | Status |
|---------|---------|--------|
| Chrome | 49+ | ✅ Full support |
| Firefox | 25+ | ✅ Full support |
| Edge | 79+ | ✅ Full support |
| Safari | 14.1+ | ✅ Full support |
| Opera | 36+ | ✅ Full support |

## Configuration

### Adjust Recording Settings

Edit `frontend/js/voiceRecorder.js`:

```javascript
// Maximum recording duration (milliseconds)
this.maxDuration = 60000; // 60 seconds

// Audio quality settings
audio: {
    echoCancellation: true,
    noiseSuppression: true,
    sampleRate: 16000  // 16kHz optimized for speech
}
```

### Adjust Transcription Settings

Edit `backend/services/speech_service.py`:

```python
# Transcribe with settings
segments, info = self.model.transcribe(
    audio_file_path,
    language="en",  # Force English (or None for auto-detect)
    beam_size=5,    # Higher = better quality, slower
    vad_filter=True,  # Voice Activity Detection
    vad_parameters=dict(
        min_silence_duration_ms=500,  # Silence threshold
        threshold=0.5  # VAD sensitivity
    )
)
```

### Change Model

Edit `backend/services/speech_service.py`:

```python
self.model_size = "small"  # Options: tiny, base, small, medium, large
```

Restart server to apply changes.

## API Reference

### POST /api/v1/speech/transcribe

Upload audio and get transcription.

**Request:**
```
Content-Type: multipart/form-data
Authorization: Bearer <token>

audio: <audio file>
language: "en" (optional)
```

**Response:**
```json
{
  "text": "transcribed text here",
  "language": "en",
  "language_probability": 0.95
}
```

**Supported formats:**
- `audio/webm`
- `audio/wav`
- `audio/ogg`
- `audio/mp3`

**File size limit:** 10MB

### GET /api/v1/speech/health

Check speech service status.

**Response:**
```json
{
  "status": "ready",
  "model": "small"
}
```

## Architecture

### Frontend Flow

```
User clicks mic
    ↓
Request permission
    ↓
Start MediaRecorder
    ↓
Record audio → Blob
    ↓
Stop recording
    ↓
Upload to /api/v1/speech/transcribe
    ↓
Receive transcription
    ↓
Fill input textbox
```

### Backend Flow

```
Receive audio file
    ↓
Save to temp file
    ↓
Load Faster-Whisper model (cached)
    ↓
Transcribe audio
    ↓
Return text
    ↓
Delete temp file
```

### File Structure

```
backend/
├── routers/
│   └── speech.py          # API endpoints
├── services/
│   └── speech_service.py  # Faster-Whisper integration
└── main.py                # Initialize speech service

frontend/
├── js/
│   ├── voiceRecorder.js   # MediaRecorder wrapper
│   ├── speechAPI.js       # API client
│   └── chat.js            # Integration
└── chatbot.html           # UI
```

## Performance Optimization

### For CPU

Current default configuration is optimized for CPU:
- Model: `small`
- Device: `cpu`
- Compute type: `int8`

### For GPU (Optional)

If you have NVIDIA GPU:

1. Install CUDA toolkit
2. Install CuDNN
3. Update `speech_service.py`:
```python
self.device = "cuda"
self.compute_type = "float16"
```

4. Restart server

Expected speedup: 3-5x faster

## Security Considerations

1. **Authentication:** All endpoints require valid JWT token
2. **File validation:** File type and size checked
3. **Temp files:** Automatically cleaned up
4. **Privacy:** Audio never stored permanently
5. **HTTPS:** Required for microphone access in production

## Production Deployment

### 1. Update Configuration

```python
# backend/services/speech_service.py
self.model_size = "small"  # Or "base" for faster
self.device = "cpu"  # Or "cuda" if GPU available
```

### 2. Pre-download Model

```bash
python -c "from faster_whisper import WhisperModel; WhisperModel('small')"
```

### 3. Set Environment Variables

```bash
export ENVIRONMENT=production
export CORS_ORIGINS=https://yourdomain.com
```

### 4. Use Production Server

```bash
gunicorn backend.main:app --workers 4 --worker-class uvicorn.workers.UvicornWorker --bind 0.0.0.0:8000
```

### 5. Reverse Proxy (Nginx)

```nginx
location /api/v1/speech/ {
    proxy_pass http://localhost:8000;
    proxy_read_timeout 60s;  # Allow time for transcription
    client_max_body_size 10M;  # Match file size limit
}
```

## Monitoring

Check speech service health:
```bash
curl http://localhost:8000/api/v1/speech/health
```

View logs:
```bash
tail -f logs/app.log | grep -i speech
```

## FAQ

**Q: Does this work offline?**  
A: Yes, after the model is downloaded. No internet needed for transcription.

**Q: What languages are supported?**  
A: 99+ languages including English, Tamil, Hindi, etc. Set `language` parameter or let it auto-detect.

**Q: How accurate is it?**  
A: Similar to OpenAI Whisper. The `small` model provides good accuracy for most use cases.

**Q: Can I use my own model?**  
A: Yes, Faster-Whisper supports custom models. See [docs](https://github.com/guillaumekln/faster-whisper).

**Q: Does this replace the chatbot?**  
A: No, it's an additional input method. Users can still type normally.

**Q: What about privacy?**  
A: All audio processing happens on your server. Nothing is sent to third parties.

## Support

For issues:
1. Check browser console for errors
2. Check backend logs
3. Verify microphone permissions
4. Test with different browser

## References

- [Faster-Whisper GitHub](https://github.com/guillaumekln/faster-whisper)
- [MediaRecorder API](https://developer.mozilla.org/en-US/docs/Web/API/MediaRecorder)
- [OpenAI Whisper](https://github.com/openai/whisper)
