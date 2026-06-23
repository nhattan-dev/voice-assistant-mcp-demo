package com.demo.voiceassistant

import android.Manifest
import android.content.pm.PackageManager
import android.os.Bundle
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import androidx.lifecycle.lifecycleScope
import com.demo.voiceassistant.databinding.ActivityMainBinding
import kotlinx.coroutines.launch
import java.util.UUID

class MainActivity : AppCompatActivity() {

    private lateinit var binding: ActivityMainBinding
    private lateinit var speechController: SpeechController
    private lateinit var apiClient: ApiClient
    private lateinit var speakController: SpeakController

    private val sessionId = UUID.randomUUID().toString()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)

        speechController = SpeechController(this)
        apiClient = ApiClient()
        speakController = SpeakController(this)

        binding.btnSpeak.setOnClickListener {
            if (speakController.isSpeaking()) {
                // bấm giữa chừng: dừng TTS, reset
                setStatus("Sẵn sàng")
                return@setOnClickListener
            }
            if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO)
                != PackageManager.PERMISSION_GRANTED
            ) {
                ActivityCompat.requestPermissions(
                    this,
                    arrayOf(Manifest.permission.RECORD_AUDIO),
                    REQ_AUDIO
                )
            } else {
                startListening()
            }
        }
    }

    private fun startListening() {
        setStatus("Đang nghe...")
        binding.btnSpeak.isEnabled = false
        binding.tvLastCommand.text = ""
        binding.tvLastResponse.text = ""

        speechController.start(object : SpeechController.Listener {
            override fun onResult(text: String) {
                binding.tvLastCommand.text = text
                setStatus("Đang xử lý...")
                sendCommand(text)
            }

            override fun onError(message: String) {
                setStatus(message)
                binding.btnSpeak.isEnabled = true
            }
        })
    }

    private fun sendCommand(text: String) {
        lifecycleScope.launch {
            try {
                val speech = apiClient.command(text, sessionId)
                binding.tvLastResponse.text = speech
                setStatus("Đọc kết quả...")
                speakController.speak(speech)
                setStatus("Sẵn sàng")
            } catch (e: Exception) {
                setStatus("Lỗi: ${e.message}")
            } finally {
                binding.btnSpeak.isEnabled = true
            }
        }
    }

    private fun setStatus(status: String) {
        binding.tvStatus.text = status
    }

    override fun onRequestPermissionsResult(
        requestCode: Int,
        permissions: Array<out String>,
        grantResults: IntArray
    ) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == REQ_AUDIO &&
            grantResults.firstOrNull() == PackageManager.PERMISSION_GRANTED
        ) {
            startListening()
        }
    }

    override fun onDestroy() {
        super.onDestroy()
        speechController.destroy()
        speakController.shutdown()
    }

    companion object {
        private const val REQ_AUDIO = 100
    }
}
