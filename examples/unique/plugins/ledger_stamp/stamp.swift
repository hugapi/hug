guard call.method == "currencyName" else {
  result(FlutterMethodNotImplemented)
  return
}
guard let code = call.arguments as? String else {
  result(FlutterError(code: "invalid", message: "Expected a currency code", details: nil))
  return
}
result(Locale.current.localizedString(forCurrencyCode: code) ?? code)
