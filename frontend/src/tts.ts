import { Capacitor, registerPlugin } from '@capacitor/core';
import type { Lang } from './i18n';

interface PalaTtsNative {
  checkVoice(opts: { lang: string }): Promise<{
    ready: boolean;
    requestedLang: string;
    available: boolean;
    reason?: string;
  }>;
  speak(opts: { text: string; lang: string }): Promise<{
    spoken: boolean;
    requestedLang: string;
    reason?: string;
  }>;
  stop(): Promise<void>;
}

const PalaTts = registerPlugin<PalaTtsNative>('PalaTts');

export interface SpeakOutcome {
  spoken: boolean;
  reason?: string;
}

export async function speakAssessment(text: string, lang: Lang): Promise<SpeakOutcome> {
  const targetLang = lang === 'hi' ? 'hi-IN' : 'en-IN';
  const prefix = lang === 'hi' ? 'hi' : 'en';

  if (Capacitor.isNativePlatform()) {
    try {
      const check = await PalaTts.checkVoice({ lang: targetLang });
      if (!check.available) {
        return {
          spoken: false,
          reason: check.reason || (lang === 'hi' ? 'hindi_voice_missing' : 'voice_missing'),
        };
      }
      const res = await PalaTts.speak({ text, lang: targetLang });
      return { spoken: res.spoken, reason: res.reason };
    } catch {
      return {
        spoken: false,
        reason: lang === 'hi' ? 'hindi_voice_missing' : 'voice_missing',
      };
    }
  }

  // Web / browser fallback: strictly match language prefix, never substitute another language.
  if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
    return {
      spoken: false,
      reason: lang === 'hi' ? 'hindi_voice_missing' : 'voice_missing',
    };
  }
  const synth = window.speechSynthesis;
  const voices = synth.getVoices();
  const matchedVoice = voices.find((v) => v.lang.toLowerCase().startsWith(prefix));
  if (!matchedVoice) {
    return {
      spoken: false,
      reason: lang === 'hi' ? 'hindi_voice_missing' : 'voice_missing',
    };
  }
  synth.cancel();
  const utter = new SpeechSynthesisUtterance(text);
  utter.voice = matchedVoice;
  utter.lang = matchedVoice.lang;
  utter.rate = 0.95;
  synth.speak(utter);
  return { spoken: true };
}

export async function stopSpeaking(): Promise<void> {
  if (Capacitor.isNativePlatform()) {
    try {
      await PalaTts.stop();
    } catch {
      // Ignore stop errors.
    }
    return;
  }
  if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
    window.speechSynthesis.cancel();
  }
}
