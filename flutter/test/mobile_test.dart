import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/loopback.dart';
import 'package:hug_flutter/mobile.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  final token = 'b' * 64;
  const origin = 'http://127.0.0.1:4040';

  test('accepts only a complete loopback preview link', () {
    expect(Loopback.parse('$origin/#$token')?.port, 4040);
    for (final url in [
      '$origin/#',
      '$origin/#${token}a',
      '$origin/path/#$token',
      '$origin/?#$token',
      'http://127.0.0.1:4040@invalid.test/#$token',
      'http://localhost:4040/#$token',
      'http://127.0.0.1:80/#$token',
      'http://127.0.0.1:65536/#$token',
      'http://127.0.0.1:004040/#$token',
      'https://127.0.0.1:4040/#$token',
      'http://10.0.2.2:4040/#$token',
    ]) {
      expect(Loopback.parse(url), isNull);
    }
  });

  test('no redirect or write retry, session secret stays out of URI', () async {
    // Flutter widget test bindings normally intercept HttpClient.
    await HttpOverrides.runWithHttpOverrides(() async {
      final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
      addTearDown(() => server.close(force: true));
      final local = 'http://127.0.0.1:${server.port}';
      final session = Loopback.parse('$local/#$token')!;
      final received = <Object?>[];
      server.listen((request) async {
        expect(request.uri.toString(), '/session');
        expect(request.headers.value('origin'), local);
        expect(request.headers.value('X-Hug-Session'), token);
        received.add(jsonDecode(await utf8.decoder.bind(request).join()));
        final response = request.response;
        switch (received.length) {
          case 1:
            final body = utf8.encode('{"result":"café"}');
            response.headers.contentType = ContentType.json;
            response.contentLength = body.length;
            response.add(body);
          case 2:
            response.statusCode = 307;
            response.headers.set('location', '$local/leak');
          default:
            response.statusCode = 403;
        }
        await response.close();
      });
      const message = {
        'action': 'submit',
        'id': 'add',
        'values': {'note': 'café'},
      };
      expect(await session.request(message), {'result': 'café'});
      await expectLater(session.request(message), throwsFormatException);
      await expectLater(
        session.request({'action': 'read'}),
        throwsA(isA<SessionEnded>()),
      );
      expect(received, [
        message,
        message,
        {'action': 'read'},
      ]);
      final large = await session.request({'value': 'x' * 65536});
      expect(large['error'], contains('64 KiB'));
      expect(received, hasLength(3));
    }, _RealHttp());
  });

  testWidgets('phone keeps link private and rejects a remote endpoint', (
    tester,
  ) async {
    await tester.binding.setSurfaceSize(const Size(320, 600));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(const MaterialApp(home: Connect()));
    final field = find.byType(TextField);
    expect(tester.widget<TextField>(field).obscureText, isTrue);
    await tester.enterText(field, 'http://remote.invalid/#$token');
    await tester.tap(find.text('Connect'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Use the full'), findsOneWidget);
    expect(find.text('Disconnect'), findsNothing);
  });
}

class _RealHttp extends HttpOverrides {}
