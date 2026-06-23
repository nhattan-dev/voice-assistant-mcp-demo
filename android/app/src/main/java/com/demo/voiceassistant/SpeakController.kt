package com.demo.voiceassistant

import android.content.Context
import android.speech.tts.TextToSpeech
import java.util.Locale

class SpeakController(context: Context) : TextToSpeech.OnInitListener {

    private val tts = TextToSpeech(context, this)
    private var ready = false
    private var pendingText: String? = null

    override fun onInit(status: Int) {
        if (status != TextToSpeech.SUCCESS) return
        val viVN = Locale("vi", "VN")
        val result = tts.setLanguage(viVN)
        ready = if (result == TextToSpeech.LANG_MISSING_DATA || result == TextToSpeech.LANG_NOT_SUPPORTED) {
            tts.setLanguage(Locale.getDefault())
            true
        } else {
            true
        }
        pendingText?.let { speak(it) }
        pendingText = null
    }

    fun speak(text: String) {
        if (ready) {
            tts.speak(text, TextToSpeech.QUEUE_FLUSH, null, "va_utt")
        } else {
            pendingText = text
        }
    }

    fun isSpeaking(): Boolean = tts.isSpeaking

    fun shutdown() = tts.shutdown()
}
