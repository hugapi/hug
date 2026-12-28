import 'dart:io';

import '../../flutter/lib/pipe.dart';

Future<Map<String, dynamic>> workspace(String op) => request({
  'action': 'workspace',
  'request': {'op': op},
});

Future<void> main() async {
  final call = workspace('call');
  // The peer creates this file only once it is waiting inside the call.
  while (!await File('pending').exists()) {
    await Future<void>.delayed(const Duration(milliseconds: 10));
  }
  final stop = workspace('stop');
  final history = workspace('history');
  if ((await call)['interrupted'] != true ||
      (await stop)['stopped'] != true ||
      (await history)['ready'] != true) {
    throw StateError('Wrong workspace reply');
  }
  // The production reader keeps stdin open for the desktop session.
  exit(0);
}
