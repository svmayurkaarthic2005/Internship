# Browser Compatibility Guide

## SIS Chatbot - Supported Browsers

### Fully Supported ✅

| Browser | Version | Voice Input | File Upload | Notes |
|---------|---------|-------------|-------------|-------|
| **Google Chrome** | 70+ | ✅ Yes | ✅ Yes | Recommended |
| **Microsoft Edge** | 79+ | ✅ Yes | ✅ Yes | Recommended |
| **Safari** | 14.1+ | ✅ Yes | ✅ Yes | macOS/iOS |
| **Opera** | 60+ | ✅ Yes | ✅ Yes | Based on Chromium |

### Partially Supported ⚠️

| Browser | Version | Voice Input | File Upload | Notes |
|---------|---------|-------------|-------------|-------|
| **Firefox** | Latest | ❌ No | ✅ Yes | Voice input not supported |
| **Safari** | < 14.1 | ❌ No | ✅ Yes | Older versions lack Web Speech API |

### Not Supported ❌

| Browser | Reason |
|---------|--------|
| Internet Explorer | Deprecated, no modern web API support |
| UC Browser | Limited Web API support |
| Opera Mini | Limited JavaScript support |

## Feature Compatibility

### Voice Input (Speech Recognition)
**Technology:** Web Speech API (SpeechRecognition)

**Supported Browsers:**
- ✅ Chrome 25+
- ✅ Edge 79+
- ✅ Safari 14.1+ (macOS 11+, iOS 14.5+)
- ✅ Opera 27+
- ❌ Firefox (Not supported - [Mozilla Bug](https://bugzilla.mozilla.org/show_bug.cgi?id=1248897))

**Fallback:**
- Users on unsupported browsers see a warning message
- Microphone button is visually dimmed
- Tooltip explains the limitation
- Manual text input remains fully functional

### File Upload
**Technology:** Standard HTML5 File API

**Supported:** All modern browsers ✅

### Real-time Streaming (SSE)
**Technology:** Server-Sent Events

**Supported:** All modern browsers ✅

### Responsive Design
**Technology:** CSS Flexbox, CSS Grid, Media Queries

**Supported:** All modern browsers ✅

## Browser Detection

The application automatically detects browser capabilities and:

1. **Shows warnings** for unsupported features
2. **Disables UI elements** that won't work
3. **Provides alternative methods** (e.g., manual text input instead of voice)
4. **Displays helpful messages** explaining limitations

## Recommended Setup

### For Government Officers (Production Use)

**Primary Recommendation:**
- **Google Chrome** (Latest version)
- **Microsoft Edge** (Latest version)

**Why?**
- Full feature support including voice input
- Best performance
- Regular security updates
- Enterprise support available

### For Development/Testing

- Test on Chrome (primary)
- Test on Firefox (ensure graceful degradation)
- Test on Safari (if available)
- Test on Edge (Chromium-based)

## Voice Input - Technical Details

### Supported Languages
- English (India) - `en-IN`
- Tamil - Supported through Tanglish input
- Mixed input - Automatically detected

### Requirements
- **HTTPS connection** (required for microphone access)
- **Microphone permission** granted by user
- **Internet connection** (speech recognition uses cloud services)

### Privacy Note
Speech recognition uses browser's built-in API, which may send audio to:
- Chrome/Edge: Google Cloud Speech API
- Safari: Apple's Speech Recognition Service

Data is processed according to the browser vendor's privacy policy.

## Firefox Users - Alternative Workflow

Since Firefox doesn't support voice input, users can:

1. **Use manual text input** (fully functional)
2. **Use speech-to-text OS features:**
   - **Windows:** Windows Speech Recognition
   - **macOS:** Dictation (Fn key twice)
   - **Linux:** Various tools (espeak, pocketsphinx)
3. **Switch to Chrome/Edge** for voice input feature

## Mobile Support

### Android
- Chrome: Full support ✅
- Firefox: No voice input ⚠️
- Samsung Internet: Full support ✅

### iOS
- Safari 14.5+: Full support ✅
- Chrome on iOS: Uses Safari engine, full support ✅

## Troubleshooting

### Voice Input Not Working?

1. **Check browser:**
   ```
   Chrome/Edge: chrome://version/
   Safari: Safari > About Safari
   ```

2. **Check permissions:**
   - Chrome: Settings > Privacy > Site Settings > Microphone
   - Edge: Settings > Cookies and site permissions > Microphone
   - Safari: Preferences > Websites > Microphone

3. **Check HTTPS:**
   - Voice input requires secure connection
   - Development: Use `localhost` or `https://`

4. **Check microphone:**
   - Test in OS settings
   - Ensure not muted
   - Try another application

### File Upload Not Working?

1. Check file size (max 5MB)
2. Check file type (images, PDF, DOC, TXT only)
3. Check browser console for errors

### Chat Not Loading?

1. Check internet connection
2. Clear browser cache
3. Try incognito/private mode
4. Check browser console for errors

## Developer Notes

### Testing Voice Input

```javascript
// Check if supported
const isSupported = 'webkitSpeechRecognition' in window || 'SpeechRecognition' in window;

// Test recognition
const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
if (SpeechRecognition) {
    const recognition = new SpeechRecognition();
    recognition.lang = 'en-IN';
    recognition.start();
}
```

### Browser Feature Detection

The app uses progressive enhancement:

```javascript
// Detect speech recognition
if ('SpeechRecognition' in window || 'webkitSpeechRecognition' in window) {
    // Enable voice input
} else {
    // Show fallback message
}
```

## Future Improvements

### Planned
- [ ] Add Web Speech API polyfill for Firefox (via external service)
- [ ] Add keyboard shortcut for voice input (Ctrl+Shift+V)
- [ ] Add visual waveform during recording
- [ ] Add language selection dropdown
- [ ] Add voice settings (speed, pitch)

### Under Consideration
- [ ] Offline voice recognition (WebAssembly + Vosk)
- [ ] Alternative voice input via WebRTC
- [ ] Progressive Web App (PWA) for better mobile experience

## Support

For browser-specific issues:
1. Check this compatibility guide
2. Test in recommended browser (Chrome/Edge)
3. Report issues with browser/version details
4. Include console error messages

## References

- [Web Speech API - MDN](https://developer.mozilla.org/en-US/docs/Web/API/Web_Speech_API)
- [SpeechRecognition Browser Support](https://caniuse.com/speech-recognition)
- [Chrome Platform Status](https://chromestatus.com/feature/4892093442916352)
- [Firefox Speech Recognition Bug](https://bugzilla.mozilla.org/show_bug.cgi?id=1248897)
