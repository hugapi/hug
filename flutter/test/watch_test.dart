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

  testWidgets(
    'hidden subscriptions resume once without replaying readers or losing drafts',
    (t) async {
      t.view.devicePixelRatio = 1;
      t.view.physicalSize = const Size(360, 760);
      addTearDown(t.view.reset);
      final waits = <Completer<Data>>[];
      final probes = <Completer<Data>>[];
      var reads = 0;
      Future<Data> request(Data data) async {
        switch (data['action']) {
          case 'open':
            return {'sign_in': '/'};
          case 'sign_in':
            return {
              'can_sign_out': true,
              'wait_changes': true,
              'access': 'active',
              'root': {
                'kind': 'column',
                'children': [
                  writer,
                  {...table, 'check_changes': true, 'filters': []},
                ],
              },
            };
          case 'read':
            reads++;
            return {
              'rows': [
                ['paper'],
              ],
            };
          case 'wait_changes':
            waits.add(Completer<Data>());
            return waits.last.future;
          case 'check_changes':
            probes.add(Completer<Data>());
            return probes.last.future;
          case 'sign_out':
            return {'signed_out': true};
          default:
            fail('Unexpected action');
        }
      }

      Future<void> tap(String name) async {
        final button = find.text(name);
        await t.ensureVisible(button);
        await t.pumpAndSettle();
        await t.tap(button);
        await t.pumpAndSettle();
      }

      final state = t.binding.handleAppLifecycleStateChanged;
      void hide() {
        state(AppLifecycleState.inactive);
        state(AppLifecycleState.hidden);
      }

      void show() {
        state(AppLifecycleState.inactive);
        state(AppLifecycleState.resumed);
      }

      state(AppLifecycleState.resumed);
      await t.pumpWidget(Application(request: request));
      await t.pumpAndSettle();
      await t.enterText(find.byType(TextField), 'temporary');
      await tap('Sign in');
      await t.enterText(find.byType(TextField), 'unsent');
      await tap('Watch for changes');
      hide();
      waits.single.complete({'changed': []});
      await t.idle();
      expect(waits, hasLength(1));
      show();
      await t.pump();
      expect(waits, hasLength(2));
      expect(probes, hasLength(1));
      hide();
      state(AppLifecycleState.paused);
      state(AppLifecycleState.hidden);
      show();
      await t.pump();
      expect(waits, hasLength(2));
      expect(probes, hasLength(1));
      waits.last.complete({
        'changed': ['left'],
      });
      await t.pump();
      probes.single.complete({'stale': false});
      await t.pumpAndSettle();
      expect(
        find.text('New data available. Refresh to update.'),
        findsOneWidget,
      );
      expect(find.text('unsent'), findsOneWidget);
      expect(reads, 1);
      await tap('Refresh');
      expect(reads, 2);
      expect(waits, hasLength(3));
      await tap('Sign out');
      waits.last.complete({
        'changed': ['left'],
      });
      hide();
      show();
      await t.pumpAndSettle();
      expect(waits, hasLength(3));
      expect(probes, hasLength(1));
      expect(find.text('unsent'), findsNothing);
      expect(reads, 2);
    },
  );
}
