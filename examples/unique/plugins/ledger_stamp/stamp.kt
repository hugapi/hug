package PLUGIN_PACKAGE

import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.util.Currency
import java.util.Locale

fun register(engine: FlutterEngine, channel: String) {
    MethodChannel(engine.dartExecutor.binaryMessenger, channel).setMethodCallHandler { call, result ->
        if (call.method != "currencyName") {
            result.notImplemented()
        } else {
            val code = call.arguments as? String
            val currency = code?.let { runCatching { Currency.getInstance(it) }.getOrNull() }
            if (currency == null) result.error("invalid", "Expected a currency code", null)
            else result.success(currency.getDisplayName(Locale.getDefault()))
        }
    }
}
