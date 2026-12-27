import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

import 'table_filters_test.dart' show table, writer;

void main() {
  testWidgets(
    'live notices are opt-in, coalesced, read-free and tied to the current snapshot',
    (t) async {
      t.view.devicePixelRatio = 1;
      t.view.physicalSize = const Size(500, 2600);
      addTearDown(t.view.reset);
      final waits = <Completer<Data>>[];
      final subscriptions = <List>[];
      int reads = 0;
      Future<Data> request(Data data) async {
        switch (data['action']) {
          case 'open':
            return {'sign_in': '/'};
          case 'sign_in':
            return {
              'can_sign_out': true,
              'wait_changes': true,
              'access': 'one',
              'root': {
                'kind': 'column',
                'children': [
                  writer,
                  {...table, 'check_changes': true},
                  {
                    ...table,
                    'id': 'right',
                    'title': 'Right',
                    'check_changes': true,
                  },
                ],
              },
            };
          case 'read':
            return {
              'rows': [
                ['row ${++reads}'],
              ],
            };
          case 'wait_changes':
            expect(data['access'], 'one');
            subscriptions.add(data['ids']);
            waits.add(Completer<Data>());
            return waits.last.future;
          default:
            fail('Unexpected action ${data["action"]}');
        }
      }

      Future<void> tap(String name, [int index = 0]) async {
        final control = find.text(name).at(index);
        await t.ensureVisible(control);
        await t.pumpAndSettle();
        await t.tap(control);
        await t.pumpAndSettle();
      }

      const watch = 'Watch for changes';
      final banner = find.text('New data available. Refresh to update.');
      await t.pumpWidget(Application(request: request));
      await t.pumpAndSettle();
      await t.enterText(find.byType(TextField), 'temporary');
      await tap('Sign in');
      expect(reads, 2);
      expect(waits, isEmpty);
      await t.enterText(find.byType(TextField), 'unsent');
      await tap(watch);
      await tap(watch, 1);
      expect(subscriptions, [
        ['left'],
      ]);
      await tap('Refresh');
      waits.single.complete({
        'changed': ['left'],
      });
      await t.pumpAndSettle();
      expect(banner, findsNothing);
      expect(subscriptions.last, unorderedEquals(['left', 'right']));
      waits.last.complete({
        'changed': ['left'],
      });
      await t.pumpAndSettle();
      expect(banner, findsOneWidget);
      expect(reads, 3);
      expect(subscriptions.last, ['right']);
      await tap(watch, 1);
      waits.last.complete({
        'changed': ['right'],
      });
      await t.pumpAndSettle();
      expect(banner, findsOneWidget);
      expect(waits, hasLength(3));
      await tap('Refresh');
      expect(banner, findsNothing);
      expect(subscriptions.last, ['left']);
      waits.last.complete({'busy': true});
      await t.pumpAndSettle();
      expect(find.textContaining('Live notices paused'), findsOneWidget);
      await tap(watch);
      waits.last.completeError(StateError('lost'));
      await t.pumpAndSettle();
      expect(find.textContaining('Live notices paused'), findsOneWidget);
      expect(find.text('unsent'), findsOneWidget);
      expect(reads, 4);
      await tap(watch);
      waits.last.complete({'denied': true});
      await t.pumpAndSettle();
      expect(find.textContaining('Access ended.'), findsOneWidget);
      expect(find.text('unsent'), findsNothing);
    },
  );
}
