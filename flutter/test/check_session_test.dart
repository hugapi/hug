import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

import 'table_filters_test.dart' show writer;

void main() {
  for (final revoked in [false, true]) {
    testWidgets('a paused tab never replays a writer (denied: $revoked)', (
      t,
    ) async {
      t.view.devicePixelRatio = 1;
      t.view.physicalSize = const Size(320, 480);
      addTearDown(t.view.reset);
      final requests = <Data>[];
      final check = Completer<Data>();
      var attempts = 0;
      Future<Data> request(Data message) async {
        requests.add(message);
        switch (message['action']) {
          case 'open':
            return {'sign_in': '/'};
          case 'sign_in':
            return {'can_sign_out': true, 'access': 'one', 'root': writer};
          case 'submit':
            if (attempts++ == 0) throw StateError('private-canary');
            return {'result': 'Confirmed'};
          case 'check_session':
            return check.future;
          default:
            throw StateError('Unexpected request');
        }
      }

      Future<void> press(String button) async {
        final target = find.text(button);
        await t.ensureVisible(target);
        await t.pumpAndSettle();
        await t.tap(target);
        await t.pumpAndSettle();
      }

      await t.pumpWidget(Application(request: request));
      await t.pumpAndSettle();
      await t.enterText(find.byType(TextField), 'temporary');
      await press('Sign in');
      await t.enterText(find.byType(TextField), 'original');
      await press('Save');
      expect(find.textContaining('Connection interrupted.'), findsOneWidget);
      expect(find.textContaining('private-canary'), findsNothing);
      expect(find.text('original'), findsOneWidget);
      await t.enterText(find.byType(TextField), 'continued');
      await press('Save');
      expect(find.textContaining('Not sent.'), findsOneWidget);
      expect(requests.length, 3);
      await press('Check connection');
      expect(find.text('Checking…'), findsOneWidget);
      await press('Save');
      expect(requests.last, {'action': 'check_session', 'access': 'one'});
      check.complete(revoked ? {'denied': true} : {'connected': true});
      await t.pumpAndSettle();
      expect(requests.length, 4);
      expect(attempts, 1);
      if (revoked) {
        expect(find.textContaining('Access ended.'), findsOneWidget);
        expect(find.text('continued'), findsNothing);
        expect(find.byType(TextField), findsNothing);
      } else {
        expect(find.textContaining('Connected. Refresh'), findsOneWidget);
        expect(find.text('continued'), findsOneWidget);
        await press('Dismiss');
        expect(requests.length, 4);
        await press('Save');
        expect(attempts, 2);
        expect(requests.last['values'], {'note': 'continued'});
        expect(find.text('Confirmed'), findsOneWidget);
      }
    });
  }
}
