package org.hugtrial.APP_NAME

import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    override fun configureFlutterEngine(engine: FlutterEngine) {
        super.configureFlutterEngine(engine)
        // PLUGIN_BINDINGS
        MethodChannel(engine.dartExecutor.binaryMessenger, "hug.surface/storage").setMethodCallHandler { call, result ->
            when (call.method) {
                "directory" -> result.success(filesDir.absolutePath)
                else -> result.notImplemented()
            }
        }
    }
}
