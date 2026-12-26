import 'dart:convert';
import 'dart:io';

/// Disposable simulator connection. The explicit URL chooses the server and
/// supplies the session capability. The token never enters a request URI.
class Loopback {
  Loopback._(this._uri, this._token);
  final Uri _uri;
  final String _token;

  static Loopback? parse(String url) {
    final match = RegExp(
      r'^http://127\.0\.0\.1:([1-9][0-9]{0,4})/#([0-9a-f]{64})$',
    ).firstMatch(url);
    if (match == null) return null;
    final port = int.parse(match[1]!);
    if (port < 1024 || port > 65535) return null;
    return Loopback._(Uri.http('127.0.0.1:$port', '/session'), match[2]!);
  }

  int get port => _uri.port;

  Future<Map<String, dynamic>> request(Map<String, dynamic> message) async {
    // No shared sockets, system proxy, cross-origin redirects or retries.
    final client = HttpClient()..findProxy = (_) => 'DIRECT';
    try {
      return await _send(client, message).timeout(const Duration(seconds: 20));
    } finally {
      client.close(force: true);
    }
  }

  Future<Map<String, dynamic>> _send(
    HttpClient client,
    Map<String, dynamic> message,
  ) async {
    final body = utf8.encode(jsonEncode(message));
    if (body.length > 65536) {
      return {
        'error': 'Shorten this submission to fit the 64 KiB request limit.',
      };
    }
    final request = await client.postUrl(_uri);
    request.followRedirects = false;
    request.headers.contentType = ContentType.json;
    request.headers.set('Origin', _uri.origin);
    request.headers.set('X-Hug-Session', _token);
    request.contentLength = body.length;
    request.add(body);
    final reply = await request.close();
    if (reply.statusCode == HttpStatus.forbidden) throw const SessionEnded();
    if (reply.statusCode != HttpStatus.ok ||
        reply.headers.contentType?.mimeType != 'application/json' ||
        reply.contentLength < 1 ||
        reply.contentLength > 1024 * 1024) {
      throw const FormatException('Invalid session reply');
    }
    return jsonDecode(await utf8.decoder.bind(reply).join())
        as Map<String, dynamic>;
  }
}

class SessionEnded implements Exception {
  const SessionEnded();
}
