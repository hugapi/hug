import 'dart:async';
import 'dart:convert';
import 'dart:io';

/// Each desktop process owns its pipes. Never re-send an uncertain write.
final _lines = StreamIterator(
  stdin.transform(utf8.decoder).transform(const LineSplitter()),
);
Future<void> _tail = Future.value();

Future<Map<String, dynamic>> request(Map<String, dynamic> message) {
  final reply = _tail.then((_) async {
    stdout.writeln('hug:1 ${jsonEncode(message)}');
    await stdout.flush();
    if (!await _lines.moveNext()) throw StateError('Runtime closed');
    return jsonDecode(_lines.current) as Map<String, dynamic>;
  });
  _tail = reply.then<void>((_) {}, onError: (Object _) {});
  return reply;
}
