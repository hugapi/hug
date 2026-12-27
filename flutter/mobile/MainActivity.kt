package org.hugapi.workshop

import android.content.Context
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.io.File
import java.util.concurrent.Executors

// Activity recreation must neither restart CPython nor overlap SQLite writes.
private object Offline {
    val worker = Executors.newSingleThreadExecutor()
    private var started = false

    private external fun start(home: String, libraries: String): Boolean
    private external fun dispatch(body: ByteArray): ByteArray?

    fun request(context: Context, body: ByteArray): ByteArray? {
        if (!started) {
            System.loadLibrary("offline")
            val home = context.noBackupFilesDir
            val archive = File(home, "runtime.zip")
            context.assets.open("runtime.zip").use { input ->
                archive.outputStream().use { input.copyTo(it) }
            }
            started = start(home.absolutePath, context.applicationInfo.nativeLibraryDir)
            if (!started) return null
        }
        return dispatch(body)
    }
}

class MainActivity : FlutterActivity() {
    override fun configureFlutterEngine(engine: FlutterEngine) {
        super.configureFlutterEngine(engine)
        val channel = MethodChannel(engine.dartExecutor.binaryMessenger, "org.hugapi.offline")
        channel.setMethodCallHandler { call, result ->
            val body = call.arguments as? ByteArray
            if (call.method != "request" || body == null || body.size !in 1..65536) {
                result.notImplemented()
                return@setMethodCallHandler
            }
            Offline.worker.execute {
                val reply = try {
                    Offline.request(applicationContext, body)
                } catch (_: Exception) {
                    null
                } catch (_: LinkageError) {
                    null
                }
                runOnUiThread {
                    if (reply == null) result.error("offline", "Local request failed.", null)
                    else result.success(reply)
                }
            }
        }
    }
}
