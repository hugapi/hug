import 'dart:convert';
import 'dart:js_interop';

import 'package:http/http.dart' as http;

// The shell clears any private fragment before booting Flutter. Later
// navigation must neither drop nor replace the current credential.
@JS('window.takeLaunchKey')
external String _takeLaunchKey();

final _session = _takeLaunchKey();
final _endpoint = Uri.base.resolve('/session');
final _headers = {
  'Content-Type': 'application/json',
  'X-Hug-Session': _session,
};

@JS('window.addEventListener')
external void _listen(String event, JSFunction listener);

@JS('window.fetch')
external JSPromise<JSObject> _fetch(String path, JSAny? options);

@JS('window.location.reload')
external void _reload();

@JS('document.body.hidden')
external set _hidden(bool value);

String? _access;
bool _departed = false;

// A normal tab switch should keep drafts. Leaving the document retires only
// this tab's access. Crashes or failed delivery rely on server-side expiry.
Future<void> _retire(String access, {bool component = false}) async {
  try {
    await _fetch(
      _endpoint.toString(),
      {
        'method': 'POST',
        'headers': _headers,
        'body': jsonEncode(
          component
              ? {'action': 'dispose', 'session': access}
              : {'action': 'sign_out', 'access': access},
        ),
        'keepalive': true,
        'redirect': 'error',
      }.jsify(),
    ).toDart;
  } catch (_) {
    // There is no page left to report a failure. Do not retry on a new page.
  }
}

void _protectedPage() {
  _listen(
    'pagehide',
    ((JSAny? _) {
      _departed = true;
      _hidden = true;
      final access = _access;
      _access = null;
      if (access != null) _retire(access);
    }).toJS,
  );
  _listen(
    'pageshow',
    ((JSAny? _) {
      // Back/forward cache can otherwise resurrect an authenticated widget tree.
      if (_departed) _reload();
    }).toJS,
  );
}

Future<Map<String, dynamic>> request(Map<String, dynamic> message) async {
  if (_departed) return {'denied': true};
  // Neither a reconnect probe nor a write may follow a redirect to a new
  // origin or app. Each operation below issues exactly one request.
  final post = http.Request('POST', _endpoint)
    ..followRedirects = false
    ..headers.addAll(_headers)
    ..bodyBytes = utf8.encode(jsonEncode(message));
  final pending = post.send().then(http.Response.fromStream);
  final response = await switch (message['action']) {
    'check_session' ||
    'check_changes' => pending.timeout(const Duration(seconds: 8)),
    'wait_changes' => pending.timeout(const Duration(seconds: 28)),
    _ => pending,
  };
  if (message['action'] == 'open' && response.statusCode == 403) {
    // A normal reload can lose the original fragment. Never persist a launch
    // link or an account token in browser storage to make Back work.
    return {
      'root': <String, dynamic>{
        'kind': 'text',
        'text': Uri.base.path == '/install/'
            ? 'Reload this shortcut and enter the current private link for this address.'
            : 'Reopen the original private link printed by hug in your terminal.',
      },
    };
  }
  if (response.statusCode == 403 && _access != null) {
    // A different launch at the same loopback address cannot resume this
    // account. Never silently authenticate again or reuse its private draft.
    _access = null;
    return {'denied': true};
  }
  if (response.statusCode != 200) throw StateError('Session rejected');
  final reply =
      jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>;
  if (reply['root'] case {'kind': 'components', 'session': final String session}
      when message['action'] == 'open') {
    _listen(
      'pagehide',
      ((JSAny? _) {
        _departed = true;
        _hidden = true;
        _retire(session, component: true);
      }).toJS,
    );
    _listen(
      'pageshow',
      ((JSAny? _) {
        if (_departed) _reload();
      }).toJS,
    );
  }
  if (message['action'] == 'open' && reply['sign_in'] is String) {
    _protectedPage();
  } else if (message['action'] == 'sign_in' && reply['access'] is String) {
    final access = reply['access'] as String;
    if (_departed) {
      _retire(access);
      return {'denied': true};
    }
    _access = access;
  } else if (reply['signed_out'] == true || reply['denied'] == true) {
    _access = null;
  }
  return reply;
}
