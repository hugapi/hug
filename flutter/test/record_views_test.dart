import 'dart:convert';

import 'package:flutter/gestures.dart' show PointerDeviceKind;
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/controls.dart';
import 'package:hug_flutter/appearance.dart';
import 'package:material_ui/material_ui.dart';

const _columns = ['Task', 'Hours', 'Recorded', 'Unmapped'];
const _names = ['task', 'hours', 'recorded', 'unmapped'];
const _rows = [
  ['Inspect', '-2', '2026-02-28T23:55:00-07:00', 'hidden-a'],
  ['Inspect', '1', '2026-03-01 00:05:01+05:00', 'hidden-b'],
  ['Polish', '—', '2026-02-28', 'hidden-c'],
  ['Label', '0', '—', 'hidden-d'],
  ['Ship', '0.125', '2026-03-27 09:30 UTC', 'hidden-e'],
];

Widget _host(
  String kind, {
  List<List<String>> rows = _rows,
  List<String> fields = const ['task', 'hours', 'recorded'],
  String? metric,
  String? title,
  String? time,
  double width = 530,
  double scale = 1.0,
}) => MaterialApp(
  theme: hugTheme(Brightness.dark),
  home: Scaffold(
    body: MediaQuery(
      data: MediaQueryData(
        size: Size(width, 700),
        textScaler: TextScaler.linear(scale),
      ),
      child: SingleChildScrollView(
        child: SizedBox(
          width: width,
          child: HugRecords(
            columns: _columns,
            fieldNames: _names,
            rows: rows,
            presentation: {
              'shared': {'kind': 'auto', 'fields': fields},
              'narrow': {
                'kind': kind,
                'metric': ?metric,
                'time': ?time,
                'title': ?title,
              },
            },
          ),
        ),
      ),
    ),
  ),
);

void _hidden() {
  expect(find.textContaining('hidden-'), findsNothing);
  expect(find.textContaining('Unmapped'), findsNothing);
  expect(find.bySemanticsLabel(RegExp('hidden-|Unmapped')), findsNothing);
}

Future<void> _tap(WidgetTester t, Finder finder) async {
  await t.ensureVisible(finder);
  await t.pumpAndSettle();
  await t.tap(finder);
  await t.pumpAndSettle();
}

void main() {
  testWidgets(
    'A renderer can specialize the inherited narrow record projection',
    (t) async {
      Future<void> show(String renderer) => t.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: MediaQuery(
              data: const MediaQueryData(size: Size(380, 700)),
              child: SingleChildScrollView(
                child: HugAppearance(
                  layers: const [],
                  renderer: renderer,
                  child: const HugRecords(
                    columns: _columns,
                    fieldNames: _names,
                    rows: _rows,
                    presentation: {
                      "narrow": {
                        "kind": "list",
                        "fields": ["hours", "task"],
                      },
                      "targets": {
                        "web+narrow": {"kind": "json"},
                      },
                    },
                  ),
                ),
              ),
            ),
          ),
        ),
      );
      await show("web");
      expect(find.textContaining("JSON of"), findsOneWidget);
      expect(find.textContaining("hidden-"), findsNothing);
      await show("native");
      expect(find.textContaining("JSON of"), findsNothing);
      expect(find.textContaining("Ship"), findsOneWidget);
    },
  );
  testWidgets('Custom cards group the projected page and reuse it in a table', (
    tester,
  ) async {
    Future<void> render(String group) => tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: SizedBox(
              width: 260,
              child: HugRecords(
                columns: _columns,
                fieldNames: _names,
                rows: _rows,
                presentation: {
                  'shared': {
                    'kind': 'custom',
                    'title': 'task',
                    'fields': ['task', 'hours'],
                    'format': 'uppercase',
                    'group': group,
                    'badge': 'hours',
                    'icon': 'task',
                    'companion': 'table',
                  },
                },
              ),
            ),
          ),
        ),
      ),
    );
    await render('task');
    expect(find.text("Task · Inspect (2)"), findsOneWidget);
    expect(find.text('INSPECT'), findsNWidgets(2));
    expect(find.byIcon(Icons.task_alt), findsNWidgets(5));
    expect(find.text('Same page · table'), findsOneWidget);
    expect(find.textContaining('hidden-'), findsNothing);
    await render('unmapped');
    expect(find.textContaining('Check the result view'), findsOneWidget);
    expect(find.textContaining('hidden-'), findsNothing);
  });
  testWidgets(
    'Summary counts the current page and totals displayed decimal strings exactly',
    (t) async {
      await t.pumpWidget(_host('summary'));
      expect(find.text('5 records on this page'), findsOneWidget);
      expect(find.textContaining('total'), findsNothing);
      await t.pumpWidget(
        _host(
          'summary',
          metric: 'hours',
          rows: [
            for (final n in [
              '9223372036854775807',
              '-2.75',
              '0.4',
              '6e-2',
              '—',
            ])
              ['Task', n, '—', 'hidden-x'],
          ],
        ),
      );
      expect(find.text('Hours total · 9223372036854775804.71'), findsOneWidget);
      expect(find.text('1 missing value excluded'), findsOneWidget);
      _hidden();
      await t.pumpWidget(_host('summary', metric: 'hours', rows: [_rows[2]]));
      expect(find.text('Hours total · No values'), findsOneWidget);
      await t.pumpWidget(_host('summary', rows: []));
      expect(find.text('0 records on this page'), findsOneWidget);
    },
  );

  testWidgets(
    'Hover reveals only the projected bar until the snapshot changes',
    (t) async {
      Widget chart(List<List<String>> rows) =>
          _host('chart', metric: 'hours', title: 'task', rows: rows);
      await t.pumpWidget(chart(_rows));
      final mouse = await t.createGesture(kind: PointerDeviceKind.mouse);
      await mouse.addPointer();
      await mouse.moveTo(t.getCenter(find.text('Inspect · -2')));
      await t.pump(const Duration(milliseconds: 800));
      await t.pumpAndSettle();
      expect(find.text('Inspect, Hours, -2'), findsOneWidget);
      _hidden();
      await t.pumpWidget(chart(List.of(_rows)));
      await t.pump();
      expect(find.text('Inspect, Hours, -2'), findsNothing);
      await mouse.removePointer();
      for (final pair in [('Label', '0'), ('Polish', 'Missing')]) {
        await t.longPress(find.text('${pair.$1} · ${pair.$2}'));
        await t.pump(const Duration(milliseconds: 200));
        expect(find.text('${pair.$1}, Hours, ${pair.$2}'), findsOneWidget);
        await t.pump(const Duration(seconds: 3));
        await t.pumpAndSettle();
      }
    },
  );

  testWidgets(
    'Chart shows signed values and missing rows with readable labels',
    (t) async {
      await t.pumpWidget(
        _host('chart', metric: 'hours', title: 'task', width: 280, scale: 1.55),
      );
      expect(find.bySemanticsLabel('Inspect, Hours, -2'), findsOneWidget);
      expect(find.bySemanticsLabel('Polish, Hours, Missing'), findsOneWidget);
      expect(find.bySemanticsLabel('Label, Hours, 0'), findsOneWidget);
      final bars = t.widgetList<FractionallySizedBox>(
        find.byType(FractionallySizedBox),
      );
      expect(bars.map((w) => w.widthFactor), [
        1,
        0,
        0,
        .5,
        0,
        0,
        0,
        0,
        0,
        .0625,
      ]);
      _hidden();
    },
  );

  testWidgets('Invalid numeric displays never become zero or partial totals', (
    t,
  ) async {
    for (final n in ['Yes', 'NaN', 'Infinity', '1e999', '0x31', '1e-888', '']) {
      for (final kind in ['summary', 'chart']) {
        await t.pumpWidget(
          _host(
            kind,
            metric: 'hours',
            rows: [
              _rows.first,
              ['Bad metric', n, '—', 'hidden-x'],
            ],
          ),
        );
        expect(find.textContaining('Choose a numeric field'), findsOneWidget);
        expect(find.textContaining('total'), findsNothing);
        expect(find.textContaining('Bad metric'), findsNothing);
        _hidden();
      }
    }
  });

  testWidgets(
    'JSON uses visible names and escaped display strings in presentation order',
    (t) async {
      await t.pumpWidget(
        _host(
          'json',
          fields: ['hours', 'task'],
          rows: const [
            ['"Quote"\n✓', '2', '2026-04-12', 'hidden-x'],
            ['Other', '—', '2026-05-01', 'hidden-y'],
          ],
        ),
      );
      final text = t.widget<SelectableText>(find.byType(SelectableText)).data!;
      expect(find.textContaining('display strings'), findsOneWidget);
      expect(find.bySemanticsLabel(text), findsOneWidget);
      expect(jsonDecode(text), [
        {'hours': '2', 'task': '"Quote"\n✓'},
        {'hours': '—', 'task': 'Other'},
      ]);
      expect(text.indexOf('hours'), lessThan(text.indexOf('task')));
      expect(text, isNot(contains('hidden')));
      expect(text, isNot(contains('2026')));
      _hidden();
    },
  );

  testWidgets(
    'Keyboard selection handles duplicate titles and clears on page replacement',
    (t) async {
      await t.pumpWidget(_host('selection', title: 'task'));
      expect(find.text('Hours'), findsNothing);
      await t.sendKeyEvent(LogicalKeyboardKey.tab);
      await t.sendKeyEvent(LogicalKeyboardKey.enter);
      await t.pumpAndSettle();
      expect(find.text('2 · Inspect'), findsWidgets);
      await t.sendKeyEvent(LogicalKeyboardKey.arrowDown);
      await t.sendKeyEvent(LogicalKeyboardKey.enter);
      await t.pumpAndSettle();
      expect(find.text('1'), findsOneWidget);
      expect(find.text('-2'), findsNothing);
      _hidden();
      await _tap(t, find.text('Clear selection'));
      expect(find.text('Hours'), findsNothing);
      await _tap(t, find.byType(DropdownButton<int>));
      await _tap(t, find.text('2 · Inspect').last);
      await t.pumpWidget(
        _host('selection', title: 'task', rows: _rows.reversed.toList()),
      );
      await t.pumpAndSettle();
      expect(find.text('Hours'), findsNothing);
      expect(find.text('Clear selection'), findsNothing);
      _hidden();
    },
  );

  testWidgets(
    'Calendar uses the displayed date, keeps repeated days and handles missing values',
    (t) async {
      await t.pumpWidget(_host('calendar', title: 'task', time: 'recorded'));
      expect(find.text('Inspect'), findsOneWidget);
      expect(find.text('Polish'), findsOneWidget);
      expect(find.text('Ship'), findsNothing);
      expect(find.byType(Table), findsOneWidget);
      expect(
        find.bySemanticsLabel("Saturday, February 28, 2026"),
        findsOneWidget,
      );
      expect(
        find.bySemanticsLabel(RegExp('February 28, 2026, 2 records')),
        findsOneWidget,
      );
      await _tap(t, find.text('March 2026'));
      expect(find.text('2026-03-01 00:05:01+05:00'), findsOneWidget);
      expect(find.text('Polish'), findsNothing);
      await _tap(t, find.widgetWithText(TextButton, '27'));
      expect(find.text('Ship'), findsOneWidget);
      await _tap(t, find.text('Undated'));
      expect(find.text('Label'), findsOneWidget);
      expect(find.text('Ship'), findsNothing);
      _hidden();
      await t.pumpWidget(
        _host(
          'calendar',
          title: 'task',
          time: 'recorded',
          width: 240,
          scale: 1.8,
        ),
      );
      expect(find.byType(Table), findsNothing);
      await _tap(t, find.text('March 2026'));
      expect(find.text('26'), findsNothing);
      await _tap(t, find.widgetWithText(TextButton, '27'));
      expect(find.text('Ship'), findsOneWidget);
    },
  );

  testWidgets('Invalid fields, dates or mappings deny the whole view', (
    t,
  ) async {
    for (final invalid in [
      _host('summary', metric: 'unmapped'),
      _host('selection'),
      _host('selection', title: 'unmapped'),
      _host('chart'),
      _host('chart', metric: 'unmapped'),
      _host('chart', title: 'hours', metric: 'hours'),
      _host('calendar'),
      _host('calendar', time: 'unmapped'),
      _host('json', fields: ['stale']),
    ]) {
      await t.pumpWidget(invalid);
      expect(find.textContaining('Check the result view'), findsOneWidget);
      _hidden();
    }
    for (final stamp in ['2025-02-29', '2025-02-28 24:01', 'not a date']) {
      await t.pumpWidget(
        _host(
          'calendar',
          time: 'recorded',
          rows: [
            _rows.first,
            ['Invalid', '0', stamp, 'hidden-y'],
          ],
        ),
      );
      expect(find.textContaining('Choose a date'), findsOneWidget);
      expect(find.text('Inspect'), findsNothing);
      _hidden();
    }
  });

  testWidgets(
    'Open choices disappear if the selected projection changes underneath',
    (t) async {
      await t.pumpWidget(_host('selection', title: 'task'));
      await _tap(t, find.byType(DropdownButton<int>));
      expect(find.text('5 · Ship'), findsWidgets);
      await t.pumpWidget(
        _host('selection', title: 'task', rows: [_rows.first]),
      );
      await t.pumpAndSettle();
      expect(find.text('5 · Ship'), findsNothing);
      expect(find.text('Clear selection'), findsNothing);
      expect(find.text('Choose a record'), findsOneWidget);
      _hidden();
    },
  );
}
