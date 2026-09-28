# Voice Dictation (Microphone Widget) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add voice dictation to the report editor so radiologists can dictate reports by speaking instead of typing.

**Architecture:** Browser-native Web Speech API captures audio and transcribes it directly on the frontend — zero backend changes and no new services. The transcribed text is inserted into the report editor's description/conclusion fields. For improved accuracy with medical terminology, a future Phase 2 can add a Whisper.cpp Docker service as an optional backend ASR engine.

**Tech Stack:** Web Speech API (browser `SpeechRecognition`), React + Ant Design, TypeScript

## Global Constraints

- CPU-only server — no GPU anywhere
- All existing services (Ollama, PostgreSQL, Backend, Frontend) must continue working
- Follow existing code patterns in ReportEditPage.tsx
- Microphone requires HTTPS or localhost (browser security policy)
- Web Speech API is Chrome-only — other browsers get a console warning

---

### Task 1: Frontend microphone hook `useSpeechRecognition`

**Files:**
- Create: `frontend/src/hooks/useSpeechRecognition.ts`

**Interfaces:**
- Consumes: nothing external (pure React hook)
- Produces: `{ isListening, transcript, interimTranscript, startListening, stopListening, supported, error }`

- [ ] **Step 1: Create the hook file**

```typescript
import { useCallback, useEffect, useRef, useState } from 'react';

interface SpeechRecognitionResult {
  transcript: string;
  interimTranscript: string;
  isListening: boolean;
  supported: boolean;
  error: string | null;
  startListening: () => void;
  stopListening: () => void;
  setLanguage: (lang: string) => void;
}

export function useSpeechRecognition(): SpeechRecognitionResult {
  const [isListening, setIsListening] = useState(false);
  const [transcript, setTranscript] = useState('');
  const [interimTranscript, setInterimTranscript] = useState('');
  const [error, setError] = useState<string | null>(null);
  const recognitionRef = useRef<any>(null);
  const [language, setLanguage] = useState('ru-RU');

  const supported = typeof window !== 'undefined' &&
    ('SpeechRecognition' in window || 'webkitSpeechRecognition' in window);

  useEffect(() => {
    if (!supported) return;

    const SpeechRecognition = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    const recognition = new SpeechRecognition();
    recognition.continuous = true;
    recognition.interimResults = true;
    recognition.lang = language;

    recognition.onresult = (event: any) => {
      let final = '';
      let interim = '';
      for (let i = event.resultIndex; i < event.results.length; i++) {
        if (event.results[i].isFinal) {
          final += event.results[i][0].transcript;
        } else {
          interim += event.results[i][0].transcript;
        }
      }
      if (final) setTranscript((prev) => prev + (prev ? ' ' : '') + final);
      setInterimTranscript(interim);
    };

    recognition.onerror = (event: any) => {
      setError(event.error);
      setIsListening(false);
    };

    recognition.onend = () => {
      setIsListening(false);
    };

    recognitionRef.current = recognition;

    return () => {
      recognition.abort();
    };
  }, [supported, language]);

  const startListening = useCallback(() => {
    if (!recognitionRef.current) return;
    setTranscript('');
    setInterimTranscript('');
    setError(null);
    try {
      recognitionRef.current.start();
      setIsListening(true);
    } catch {
      setIsListening(false);
    }
  }, []);

  const stopListening = useCallback(() => {
    if (!recognitionRef.current) return;
    recognitionRef.current.stop();
    setIsListening(false);
  }, []);

  return {
    isListening,
    transcript,
    interimTranscript,
    supported,
    error,
    startListening,
    stopListening,
    setLanguage,
  };
}
```

- [ ] **Step 2: Verify TypeScript compiles**

Run: `npx tsc --noEmit`
Expected: no errors

- [ ] **Step 3: Commit**

```bash
git add frontend/src/hooks/useSpeechRecognition.ts
git commit -m "feat: add useSpeechRecognition hook for voice dictation"
```

---

### Task 2: Microphone button component `DictationButton`

**Files:**
- Create: `frontend/src/components/report/DictationButton.tsx`

**Interfaces:**
- Consumes: `useSpeechRecognition()` hook
- Produces: `<DictationButton onTranscriptReady={(text) => void} />`

- [ ] **Step 1: Create the component**

```typescript
import React, { useEffect } from 'react';
import { Button, Tooltip, message } from 'antd';
import { AudioOutlined, AudioMutedOutlined } from '@ant-design/icons';
import { useSpeechRecognition } from '../../hooks/useSpeechRecognition';

interface DictationButtonProps {
  onTranscriptReady: (text: string) => void;
  disabled?: boolean;
}

export const DictationButton: React.FC<DictationButtonProps> = ({
  onTranscriptReady,
  disabled,
}) => {
  const {
    isListening,
    transcript,
    interimTranscript,
    supported,
    error,
    startListening,
    stopListening,
  } = useSpeechRecognition();

  useEffect(() => {
    if (!isListening && transcript) {
      onTranscriptReady(transcript);
    }
  }, [isListening, transcript]);

  useEffect(() => {
    if (error) {
      message.error('Ошибка микрофона: ' + error);
    }
  }, [error]);

  if (!supported) {
    return (
      <Tooltip title="Голосовой ввод доступен только в Chrome">
        <Button icon={<AudioMutedOutlined />} disabled>
          Диктовка
        </Button>
      </Tooltip>
    );
  }

  return (
    <Tooltip title={isListening ? 'Остановить запись' : 'Начать диктовку'}>
      <Button
        icon={isListening ? <AudioOutlined style={{ color: '#ff4d4f' }} /> : <AudioOutlined />}
        onClick={isListening ? stopListening : startListening}
        disabled={disabled}
        type={isListening ? 'primary' : 'default'}
        danger={isListening}
      >
        {isListening ? 'Запись...' : 'Диктовка'}
        {interimTranscript && (
          <span style={{ marginLeft: 8, fontStyle: 'italic', opacity: 0.7, fontSize: 12 }}>
            {interimTranscript}
          </span>
        )}
      </Button>
    </Tooltip>
  );
};
```

- [ ] **Step 2: Verify TypeScript compiles**

Run: `npx tsc --noEmit`
Expected: no errors

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/report/DictationButton.tsx
git commit -m "feat: add DictationButton component for voice input"
```

---

### Task 3: Integrate DictationButton into ReportEditPage

**Files:**
- Modify: `frontend/src/pages/ReportEditPage.tsx`

- [ ] **Step 1: Add imports**

Add component import alongside existing imports:
```typescript
import { DictationButton } from '../components/report/DictationButton';
```

- [ ] **Step 2: Add dictation state**

Add state variable after existing state declarations:
```typescript
const [dictationTarget, setDictationTarget] = useState<'description' | 'conclusion'>('description');
```

- [ ] **Step 3: Add dictation handler**

Add handler function after `generateAiDraft`:
```typescript
const handleTranscript = (text: string) => {
  const current = form.getFieldValue(dictationTarget) || '';
  form.setFieldValue(dictationTarget, current + (current ? ' ' : '') + text);
};
```

- [ ] **Step 4: Add DictationButton to the toolbar**

Find the toolbar `<Space wrap>` section and add the DictationButton before the AI Draft button:
```typescript
<DictationButton
  onTranscriptReady={handleTranscript}
  disabled={readonly}
/>
```

Also add a segment control to choose dictation target (description vs conclusion). Add this above the DictationButton:
```typescript
<Select
  value={dictationTarget}
  onChange={setDictationTarget}
  style={{ width: 160 }}
  disabled={readonly}
  options={[
    { value: 'description', label: '→ Описание' },
    { value: 'conclusion', label: '→ Заключение' },
  ]}
/>
```

- [ ] **Step 5: Verify TypeScript compiles**

Run: `npx tsc --noEmit`
Expected: no errors

- [ ] **Step 6: Commit**

```bash
git add frontend/src/pages/ReportEditPage.tsx
git commit -m "feat: integrate DictationButton into report editor"
```

---

### Future Phase 2 (not in scope): Whisper.cpp server-side ASR

When better accuracy with medical terminology is needed, add:

1. `whisper.cpp` Docker service with REST API (`/api/v1/transcribe`)
2. Backend proxy endpoint `POST /api/voice/transcribe` that forwards audio to Whisper
3. Frontend records real audio via MediaRecorder API (WebM), sends WAV to backend
4. Falls back to Web Speech API if Whisper server is unavailable

This phase requires a separate plan and spec update.
