import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

import 'table_filters_test.dart' show initial, table, writer;

void main() {
  testWidgets(
    'check changes is read-free, ignores late notices and clears on denial',
    (t) async {
      t.view.devicePixelRatio = 1;
      t.view.physicalSize = const Size(375, 980);
      addTearDown(t.view.reset);
      final calls = <Data>[];
      final firstCheck = Completer<Data>();
      var checks = 0;
      var reads = 0;
      Future<Data> request(Data data) async {
        calls.add(data);
        switch (data['action']) {
          case 'open':
            return {'sign_in': '/'};
          case 'sign_in':
            return {
              'can_sign_out': true,
              'access': 'one',
              'root': {
                'kind': 'column',
                'children': [
                  writer,
                  {...table, 'check_changes': true},
                ],
              },
            };
          case 'read':
            return {
              'rows': [
                ['row ${++reads}'],
              ],
            };
          case 'check_changes':
            checks++;
            if (checks == 1) return firstCheck.future;
            if (checks == 2) return {'stale': true};
        }
        return {'denied': true};
      }

      Future<void> press(String name) async {
        final control = find.text(name);
        await t.ensureVisible(control);
        await t.pumpAndSettle();
        await t.tap(control);
        await t.pumpAndSettle();
      }

      Future<void> resume() async {
        t.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
        t.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
        await t.pumpAndSettle();
      }

      await t.pumpWidget(Application(request: request));
      await t.pumpAndSettle();
      await t.enterText(find.byType(TextField), 'temporary');
      await press('Sign in');
      await t.enterText(find.byType(TextField), 'unfinished');
      await press('All');
      await press('News');
      await press('Check for changes');
      await resume();
      expect(checks, 1);
      await press('Refresh');
      expect(reads, 2);
      firstCheck.complete({'stale': true});
      await t.pumpAndSettle();
      final banner = find.text('New data available. Refresh to update.');
      expect(banner, findsNothing);
      await resume();
      expect(calls.last, {
        'action': 'check_changes',
        'id': 'left',
        'access': 'one',
      });
      expect(banner, findsOneWidget);
      expect(find.text('unfinished'), findsOneWidget);
      expect(find.text('News'), findsOneWidget);
      expect(reads, 2);
      await press('Refresh');
      expect(calls.last['filters'], initial);
      expect(banner, findsNothing);
      expect(find.text('unfinished'), findsOneWidget);
      expect(find.text('News'), findsOneWidget);
      await resume();
      expect(find.textContaining('Access ended.'), findsOneWidget);
      expect(find.text('unfinished'), findsNothing);
      expect(calls.where((c) => c['action'] == 'submit'), isEmpty);
    },
  );
}
