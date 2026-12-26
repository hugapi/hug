import 'dart:convert';
import 'dart:js_interop';

import 'package:http/http.dart' as http;

@JS('history.state')
external JSAny? get _historyState;
@JS('history.replaceState')
external void _replace(JSAny? state, JSString title, JSString path);
@JS('sessionStorage.setItem')
external void _store(JSString key, JSString value);
@JS('sessionStorage.getItem')
external JSString? _read(JSString key);

String _session() {
  final key = 'hug-studio'.toJS;
  final hash = Uri.base.fragment;
  if (RegExp(r'^[0-9a-f]{64}$').hasMatch(hash)) {
    _replace(_historyState, ''.toJS, '/'.toJS);
    try {
      _store(key, hash.toJS);
    } catch (_) {
      // Storage may be disabled. The live tab can still edit.
    }
    return hash;
  }
  return _read(key)?.toDart ?? '';
}

final _token = _session();

Future<Map<String, dynamic>> request(Map<String, dynamic> message) async {
  final response = await http.post(
    Uri.base.resolve('/api'),
    headers: {'Content-Type': 'application/json', 'X-GuiBuilder': _token},
    body: utf8.encode(jsonEncode(message)),
  );
  return jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>;
}
