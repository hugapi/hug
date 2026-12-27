import 'dart:js_interop';

@JS('window.open')
external void _open(JSString url, JSString target, JSString features);

// Only called directly on a click with an already verified local app URL.
final void Function(String)? openAppLink = (url) =>
    _open(url.toJS, '_blank'.toJS, 'noopener,noreferrer'.toJS);
