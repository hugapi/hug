import 'dart:convert';

import 'package:http/http.dart' as http;

// Capture the opening request's credential before Flutter updates the route.
// Later navigation must neither drop nor replace the active session.
final _session = Uri.base.fragment;

Future<Map<String, dynamic>> request(Map<String, dynamic> message) async {
  final response = await http.post(
    Uri.base.resolve('/session'),
    headers: {'Content-Type': 'application/json', 'X-Hug-Session': _session},
    body: utf8.encode(jsonEncode(message)),
  );
  if (response.statusCode != 200) throw StateError('Session rejected');
  return jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>;
}
