import 'dart:async';
import 'dart:convert';
import 'dart:io';

/// Each desktop process owns its pipes. Never re-send an uncertain write.
final _lines = StreamIterator(
  stdin.transform(utf8.decoder).transform(const LineSplitter()),
);
Future<void> _tail = Future.value();

Future<Map<String, dynamic>> request(Map<String, dynamic> message) {
  // Stop must reach Python while the previous workspace call is waiting.
  // Replies still arrive in request order, with only one stdin reader.
  Future<void> write() async {
    stdout.writeln('hug:1 ${jsonEncode(message)}');
    await stdout.flush();
  }

  final stop =
      message['action'] == 'workspace' && message['request']?['op'] == 'stop';
  final sent = stop ? write() : _tail.then((_) => write());
  final reply = Future.wait([sent, _tail]).then((_) async {
    if (!await _lines.moveNext()) throw StateError('Runtime closed');
    return jsonDecode(_lines.current) as Map<String, dynamic>;
  });
  _tail = reply.then<void>((_) {}, onError: (Object _) {});
  return reply;
}
