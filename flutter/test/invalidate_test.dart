import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

import 'table_filters_test.dart' show table, writer, initial;

const notice = 'New data available. Refresh to update.';
final history = {...table, 'every': 20, 'invalidate': 'save'}
  ..remove('refresh');

Future<void> press(WidgetTester t, Finder target) async {
  await t.ensureVisible(target);
  await t.pumpAndSettle();
  await t.tap(target);
  await t.pumpAndSettle();
}

void main() {
  testWidgets(
    'successful write pauses polls and stale replies until explicit refresh',
    (t) async {
      t.view.devicePixelRatio = 1;
      t.view.physicalSize = const Size(720, 920);
      addTearDown(t.view.reset);
      final reads = <Data>[];
      var writes = 0;
      final poll = Completer<Data>();
      await t.pumpWidget(
        Application(
          request: (msg) async {
            switch (msg['action']) {
              case 'open':
                return {
                  'root': {
                    'kind': 'column',
                    'children': [writer, history],
                  },
                };
              case 'submit':
                return ++writes == 1
                    ? {'error': 'Rejected'}
                    : {'result': 'Saved'};
              case 'read':
                reads.add(msg);
                if (reads.length == 3) return poll.future;
                if (reads.length == 4) return {'error': 'Read failed'};
                if (reads.length == 6) return {'denied': true};
                return {
                  'rows': [
                    ['Snapshot ${reads.length}'],
                  ],
                  'next': 'page-token',
                };
              default:
                throw StateError('Unexpected action');
            }
          },
        ),
      );
      await t.pumpAndSettle();
      await press(t, find.text('Older'));
      await press(t, find.text('All'));
      await press(t, find.text('News').last);
      await t.enterText(find.byType(TextField), 'draft');
      await press(t, find.text('Save'));
      expect(find.text(notice), findsNothing);
      await t.pump(const Duration(seconds: 20));
      expect(reads.length, 3);
      await press(t, find.text('Save'));
      expect(find.text(notice), findsOneWidget);
      poll.complete({
        'rows': [
          ['obsolete'],
        ],
      });
      await t.pump(const Duration(seconds: 40));
      expect(find.text('obsolete'), findsNothing);
      expect(find.text('Snapshot 2'), findsOneWidget);
      expect(find.text('News'), findsOneWidget);
      expect(reads.length, 3);
      await press(t, find.text('Refresh'));
      expect(reads.length, 4);
      expect(find.text(notice), findsOneWidget);
      expect(find.textContaining('Could not read'), findsOneWidget);
      await t.pump(const Duration(seconds: 40));
      expect(reads.length, 4);
      await press(t, find.text('Refresh'));
      expect(reads.length, 5);
      expect(reads.last, {
        'action': 'read',
        'id': 'left',
        'filters': initial,
        'page': 'page-token',
      });
      expect(find.text(notice), findsNothing);
      expect(find.text('Snapshot 5'), findsOneWidget);
      await t.pump(const Duration(seconds: 20));
      await t.pumpAndSettle();
      expect(reads.length, 6);
      expect(find.textContaining('Access ended.'), findsOneWidget);
      expect(find.text('Snapshot 5'), findsNothing);
      expect(writes, 2);
    },
  );

  testWidgets(
    'invalidate hidden reader without polling, resuming, or re-reading on reveal',
    (t) async {
      var reads = 0;
      final requestLog = <String>[];
      await t.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: ApplicationPage(
              refreshOnResume: true,
              request: (msg) async {
                requestLog.add(msg['action']);
                switch (msg['action']) {
                  case 'open':
                    return {
                      'root': {
                        'kind': 'tabs',
                        'visual_block': true,
                        'children': [
                          {
                            'kind': 'tool',
                            'visual_block': true,
                            'id': 'compose',
                            'label': 'Entry',
                            'control': writer,
                          },
                          {
                            'kind': 'tool',
                            'visual_block': true,
                            'id': 'history',
                            'label': 'Review',
                            'control': history,
                          },
                        ],
                      },
                    };
                  case 'submit':
                    return {'result': 'Saved'};
                  case 'read':
                    return {
                      'rows': [
                        ['Snapshot ${++reads}'],
                      ],
                    };
                  default:
                    throw StateError('Unexpected action');
                }
              },
            ),
          ),
        ),
      );
      await t.pumpAndSettle();
      expect(reads, 0);
      await press(t, find.widgetWithText(ChoiceChip, 'Review'));
      expect(reads, 1);
      await press(t, find.widgetWithText(ChoiceChip, 'Entry'));
      await t.enterText(find.byType(TextField), 'draft');
      await press(t, find.text('Save'));
      await t.pump(const Duration(seconds: 40));
      await press(t, find.widgetWithText(ChoiceChip, 'Review'));
      t.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      t.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await t.pumpAndSettle();
      expect(find.text(notice), findsOneWidget);
      expect(find.text('Snapshot 1'), findsOneWidget);
      expect(reads, 1);
      await press(t, find.text('All'));
      await press(t, find.text('News').last);
      await press(t, find.text('Apply filters'));
      expect(find.text(notice), findsNothing);
      expect(find.text('Snapshot 2'), findsOneWidget);
      expect(requestLog, ['open', 'read', 'submit', 'read']);
    },
  );
}
