import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:hug_flutter/controls.dart';
import 'package:material_ui/material_ui.dart';

const first = '2028-03-01 00:01:00+12:00';
const second = '2028-02-29T12:16:00Z';
final start = DateTime.utc(2028, 2, 29, 12, 11);

Widget host({
  String kind = 'table',
  String mode = 'relative',
  List<String> stamps = const [first, second],
  String field = 'stamp',
  DateTime Function()? now,
  bool visible = true,
  Map<String, dynamic>? narrow,
}) => MaterialApp(
  home: Scaffold(
    body: SingleChildScrollView(
      child: TickerMode(
        enabled: visible,
        child: HugRecords(
          columns: const ['Private', 'Task', 'Recorded'],
          fieldNames: const ['internal', 'task', 'stamp'],
          rows: [
            for (int i = 0; i < stamps.length; i++)
              ['hidden', 'Task $i', stamps[i]],
          ],
          presentation: {
            'shared': {
              'kind': kind,
              'time': field,
              'clock': mode,
              'fields': ['stamp', 'task'],
            },
            'narrow': ?narrow,
          },
          now: now ?? () => start,
        ),
      ),
    ),
  ),
);

Widget sessions(
  List<List<String>> rows, {
  DateTime Function()? now,
  String end = 'end',
  String mode = 'elapsed',
  bool mobile = false,
}) => MaterialApp(
  home: Scaffold(
    body: SingleChildScrollView(
      child: HugRecords(
        columns: const ['Internal', 'Started', 'Completed'],
        fieldNames: const ['private', 'start', 'end'],
        rows: [
          for (final row in rows) ['hidden', ...row],
        ],
        presentation: {
          'shared': {
            'kind': 'table',
            'time': 'start',
            'end': end,
            'clock': mode,
            'fields': ['end', 'start'],
          },
          if (mobile)
            'narrow': {
              'kind': 'table',
              'fields': ['start'],
              'clock': 'relative',
            },
        },
        now: now,
      ),
    ),
  ),
);

void main() {
  testWidgets('a local relative view drops the inherited end column', (
    t,
  ) async {
    t.view.devicePixelRatio = 1;
    t.view.physicalSize = const Size(375, 720);
    addTearDown(t.view.reset);
    await t.pumpWidget(
      sessions(
        [
          [first, second],
        ],
        mobile: true,
        now: () => start,
      ),
    );
    expect(find.textContaining('10 min ago'), findsOneWidget);
    expect(find.textContaining('Check the result view'), findsNothing);
    expect(find.textContaining(second), findsNothing);
    await t.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('An end stops a running clock without disturbing another row', (
    t,
  ) async {
    t.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    var current = start;
    var reads = 0;
    DateTime now() {
      reads++;
      return current;
    }

    await t.pumpWidget(
      sessions([
        [first, '—'],
        [first, second],
      ], now: now),
    );
    expect(find.text('$first · 10 min elapsed'), findsOneWidget);
    expect(find.text('$first · 15 min total'), findsOneWidget);
    expect(find.text(second), findsOneWidget);
    expect(find.text('hidden'), findsNothing);
    current = current.add(const Duration(minutes: 1));
    await t.pump(const Duration(minutes: 1));
    expect(find.text('$first · 11 min elapsed'), findsOneWidget);
    expect(find.text('$first · 15 min total'), findsOneWidget);
    final prior = reads;
    await t.pumpWidget(
      sessions([
        [first, first],
        [first, second],
      ], now: now),
    );
    await t.pump(const Duration(minutes: 4));
    expect(reads, prior);
    expect(find.text('$first · 0 sec total'), findsOneWidget);
    expect(find.text('$first · 15 min total'), findsOneWidget);
  });

  testWidgets('Malformed and reversed ends never silently restart a timer', (
    t,
  ) async {
    const later = '2028-03-01 00:01:00.000001+12:00';
    await t.pumpWidget(
      sessions([
        [first, '2028-02-29 12:10:00'],
        [first, ''],
        [second, first],
        [later, first],
        [first, later],
        [later, '2028-02-29T12:02:00Z'],
      ], now: () => throw StateError('No live rows')),
    );
    expect(find.textContaining('Check timestamps'), findsNWidgets(2));
    expect(find.textContaining('End before start'), findsNWidgets(2));
    expect(find.textContaining('under 1 sec total'), findsOneWidget);
    expect(find.textContaining('59 sec total'), findsOneWidget);
    expect(find.textContaining('elapsed'), findsNothing);
  });

  testWidgets(
    'End mappings require a distinct visible field and elapsed mode',
    (t) async {
      for (final field in ['private', 'start', 'missing']) {
        await t.pumpWidget(
          sessions([
            [first, second],
          ], end: field),
        );
        expect(find.textContaining('Check the result view'), findsOneWidget);
        expect(find.text('hidden'), findsNothing);
      }
      await t.pumpWidget(
        sessions([
          [first, second],
        ], mode: 'upcoming'),
      );
      expect(find.textContaining('Check the result view'), findsOneWidget);
      await t.pumpWidget(
        sessions([
          [first, second],
        ], mode: 'absolute'),
      );
      expect(find.text(first), findsOneWidget);
      expect(find.text(second), findsOneWidget);
    },
  );

  testWidgets(
    'Offset arithmetic keeps the exact stamp, grouping and approved projection',
    (t) async {
      await t.pumpWidget(host(kind: 'timeline'));
      expect(find.text('2028-03-01'), findsOneWidget);
      expect(find.text('2028-02-29'), findsOneWidget);
      expect(find.text('00:01:00+12:00 · 10 min ago'), findsOneWidget);
      expect(
        find.bySemanticsLabel('Recorded, $second · in 5 min'),
        findsOneWidget,
      );
      expect(find.text('hidden'), findsNothing);
      expect(
        t.getTopLeft(find.text('Task 0')).dy,
        lessThan(t.getTopLeft(find.text('Task 1')).dy),
      );
      await t.pumpWidget(host(mode: 'elapsed'));
      expect(find.text('$first · 10 min elapsed'), findsOneWidget);
      expect(find.text('$second · Starts in 5 min'), findsOneWidget);
      await t.pumpWidget(host(mode: 'upcoming', kind: 'cards'));
      expect(find.text('$first · 10 min overdue'), findsOneWidget);
      expect(find.text('$second · Due in 5 min'), findsOneWidget);
      await t.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'Wall times, date-only values, normalized invalid dates and nulls stay literal',
    (t) async {
      const stamps = [
        '2028-02-29 11:59:00',
        '2028-03-01',
        '2028-02-31T10:11:00Z',
        '—',
      ];
      await t.pumpWidget(host(stamps: stamps));
      for (final stamp in stamps) {
        expect(find.text(stamp), findsOneWidget);
      }
      await t.pumpWidget(host(field: 'internal'));
      expect(find.textContaining('Check the result view'), findsOneWidget);
      expect(find.text('hidden'), findsNothing);
      await t.pumpWidget(host(mode: 'unknown'));
      expect(find.textContaining('Check the result view'), findsOneWidget);
    },
  );

  testWidgets(
    'One foreground timer pauses when hidden, resumes from wall time and stops on removal',
    (t) async {
      t.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      var current = start;
      var reads = 0;
      DateTime now() {
        reads++;
        return current;
      }

      await t.pumpWidget(host(now: now, mode: 'upcoming'));
      final initial = reads;
      current = current.add(const Duration(minutes: 1));
      await t.pump(const Duration(minutes: 1));
      expect(reads, initial + 1);
      expect(find.text('$second · Due in 4 min'), findsOneWidget);
      t.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      await t.pump();
      final paused = reads;
      current = current.add(const Duration(minutes: 4));
      await t.pump(const Duration(minutes: 4));
      expect(reads, paused);
      t.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await t.pump();
      expect(find.text('$second · Due now'), findsOneWidget);
      await t.pumpWidget(host(now: now, visible: false));
      final hidden = reads;
      current = current.add(const Duration(hours: 26, minutes: 7));
      await t.pump(const Duration(minutes: 4));
      expect(reads, hidden);
      await t.pumpWidget(host(now: now));
      expect(find.text('$second · 1 d 2 hr ago'), findsOneWidget);
      await t.pumpWidget(const SizedBox());
      final gone = reads;
      await t.pump(const Duration(minutes: 3));
      expect(reads, gone);
    },
  );

  testWidgets('Narrow override restores exact values with no live labels', (
    t,
  ) async {
    t.view.devicePixelRatio = 1;
    t.view.physicalSize = const Size(375, 810);
    addTearDown(t.view.reset);
    await t.pumpWidget(
      host(narrow: const {'kind': 'cards', 'clock': 'absolute'}),
    );
    expect(find.text(first), findsOneWidget);
    expect(find.textContaining('ago'), findsNothing);
  });

  testWidgets(
    'Live result updates never dispatch a handler or disturb a sibling draft',
    (t) async {
      const model = {
        'kind': 'column',
        'children': [
          {
            'kind': 'form',
            'id': 'write',
            'title': 'Write',
            'fields': [
              {'name': 'text', 'kind': 'str'},
            ],
          },
          {
            'kind': 'table',
            'id': 'rows',
            'automatic': true,
            'title': 'Recent',
            'columns': ['Recorded'],
            'field_names': ['stamp'],
            'presentation': {
              'shared': {'kind': 'table', 'time': 'stamp', 'clock': 'relative'},
            },
          },
        ],
      };
      final actions = <String>[];
      await t.pumpWidget(
        Application(
          request: (request) async {
            actions.add(request['action']);
            if (request['action'] == 'open') return {'root': model};
            return {
              'rows': [
                [first],
              ],
            };
          },
        ),
      );
      await t.pumpAndSettle();
      expect(find.textContaining('$first · '), findsOneWidget);
      await t.enterText(find.byType(TextField), 'retain');
      await t.pump(const Duration(minutes: 5));
      expect(actions, ['open', 'read']);
      expect(find.text('retain'), findsOneWidget);
      await t.pumpWidget(const SizedBox());
    },
  );
}
