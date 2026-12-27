import 'dart:convert';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/mobile_offline.dart';

void main() {
  final messenger =
      TestWidgetsFlutterBinding.ensureInitialized().defaultBinaryMessenger;
  const channel = MethodChannel('org.hugapi.offline');

  tearDown(() => messenger.setMockMethodCallHandler(channel, null));

  test(
    'local channel keeps text, rejects large inputs and never retries a write',
    () async {
      final received = <Object?>[];
      messenger.setMockMethodCallHandler(channel, (call) async {
        expect(call.method, 'request');
        received.add(jsonDecode(utf8.decode(call.arguments as Uint8List)));
        if (received.length == 1) {
          return utf8.encode(jsonEncode({'result': 'café 🧰'}));
        }
        throw PlatformException(code: 'offline');
      });
      final message = {
        'action': 'submit',
        'id': 'record',
        'values': {'note': 'café 🧰'},
      };
      expect(await localRequest(message), {'result': 'café 🧰'});
      final large = await localRequest({'value': 'é' * 32768});
      expect(large['error'], contains('64 KiB'));
      await expectLater(
        localRequest(message),
        throwsA(isA<PlatformException>()),
      );
      expect(received, [message, message]);
    },
  );

  test(
    'local transport rejects an oversized reply without another call',
    () async {
      var count = 0;
      messenger.setMockMethodCallHandler(channel, (call) async {
        count++;
        return Uint8List(1024 * 1024 + 1);
      });
      await expectLater(
        localRequest({'action': 'open'}),
        throwsFormatException,
      );
      expect(count, 1);
    },
  );
}
