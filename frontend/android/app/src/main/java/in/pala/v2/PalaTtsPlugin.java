package in.pala.v2;

import android.os.Bundle;
import android.speech.tts.TextToSpeech;
import android.speech.tts.Voice;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.util.Locale;
import java.util.Set;

@CapacitorPlugin(name = "PalaTts")
public class PalaTtsPlugin extends Plugin implements TextToSpeech.OnInitListener {
    private TextToSpeech tts;
    private volatile boolean ttsReady = false;
    private volatile int initStatus = TextToSpeech.ERROR;

    @Override
    public void load() {
        tts = new TextToSpeech(getContext(), this);
    }

    @Override
    public void onInit(int status) {
        initStatus = status;
        ttsReady = (status == TextToSpeech.SUCCESS);
    }

    @Override
    protected void handleOnDestroy() {
        if (tts != null) {
            tts.stop();
            tts.shutdown();
            tts = null;
        }
        super.handleOnDestroy();
    }

    private Locale resolveTargetLocale(String lang) {
        if (lang != null && lang.toLowerCase(Locale.ROOT).startsWith("hi")) {
            return new Locale("hi", "IN");
        }
        return new Locale("en", "IN");
    }

    private boolean isExactLanguageSupported(Locale target) {
        if (!ttsReady || tts == null) {
            return false;
        }
        int avail = tts.isLanguageAvailable(target);
        if (avail < TextToSpeech.LANG_AVAILABLE) {
            return false;
        }
        // Double-check voices list when available so we never fall back to another language.
        Set<Voice> voices = tts.getVoices();
        if (voices != null && !voices.isEmpty()) {
            String wantedLang = target.getLanguage();
            for (Voice v : voices) {
                if (v.getLocale() != null && wantedLang.equalsIgnoreCase(v.getLocale().getLanguage())) {
                    if (!v.isNetworkConnectionRequired()) {
                        return true;
                    }
                }
            }
            // Allow network voice only if language itself is marked available and no local mismatch.
            for (Voice v : voices) {
                if (v.getLocale() != null && wantedLang.equalsIgnoreCase(v.getLocale().getLanguage())) {
                    return true;
                }
            }
            return false;
        }
        return true;
    }

    @PluginMethod
    public void checkVoice(PluginCall call) {
        String lang = call.getString("lang", "en-IN");
        Locale target = resolveTargetLocale(lang);
        boolean supported = isExactLanguageSupported(target);
        JSObject ret = new JSObject();
        ret.put("ready", ttsReady);
        ret.put("initStatus", initStatus);
        ret.put("requestedLang", target.toLanguageTag());
        ret.put("available", supported);
        if (!supported && "hi".equalsIgnoreCase(target.getLanguage())) {
            ret.put("reason", "hindi_voice_missing");
        }
        call.resolve(ret);
    }

    @PluginMethod
    public void speak(PluginCall call) {
        String text = call.getString("text", "");
        String lang = call.getString("lang", "en-IN");
        if (text == null || text.trim().isEmpty()) {
            call.reject("Text must not be empty");
            return;
        }
        Locale target = resolveTargetLocale(lang);
        if (!isExactLanguageSupported(target)) {
            JSObject ret = new JSObject();
            ret.put("spoken", false);
            ret.put("requestedLang", target.toLanguageTag());
            ret.put("reason", "hi".equalsIgnoreCase(target.getLanguage()) ? "hindi_voice_missing" : "voice_missing");
            call.resolve(ret);
            return;
        }

        int setRes = tts.setLanguage(target);
        if (setRes < TextToSpeech.LANG_AVAILABLE) {
            JSObject ret = new JSObject();
            ret.put("spoken", false);
            ret.put("requestedLang", target.toLanguageTag());
            ret.put("reason", "hi".equalsIgnoreCase(target.getLanguage()) ? "hindi_voice_missing" : "voice_missing");
            call.resolve(ret);
            return;
        }
        tts.setSpeechRate(0.95f);
        Bundle params = new Bundle();
        int status = tts.speak(text, TextToSpeech.QUEUE_FLUSH, params, "pala-tts-" + System.currentTimeMillis());
        JSObject ret = new JSObject();
        ret.put("spoken", status == TextToSpeech.SUCCESS);
        ret.put("requestedLang", target.toLanguageTag());
        if (status != TextToSpeech.SUCCESS) {
            ret.put("reason", "tts_speak_failed");
        }
        call.resolve(ret);
    }

    @PluginMethod
    public void stop(PluginCall call) {
        if (tts != null) {
            tts.stop();
        }
        call.resolve();
    }
}
