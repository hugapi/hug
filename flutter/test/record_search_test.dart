import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/controls.dart';
import 'package:material_ui/material_ui.dart';

Widget host(
  String kind, {
  bool inert = false,
  bool search = true,
  List<String> fields = const ['name', 'hours', 'day'],
}) => MaterialApp(
  home: Scaffold(
    body: SingleChildScrollView(
      child: HugRecords(
        columns: const ['Name', 'Hours', 'Day', 'Omitted'],
        fieldNames: const ['name', 'hours', 'day', 'omitted'],
        rows: const [
          ['Pack', '1', '2026-02-01', 'hidden'],
          ['Sort', '3', '2026-02-02', 'hidden'],
        ],
        inert: inert,
        searchTitle: 'Tasks',
        presentation: {
          'shared': {
            'kind': kind,
            'search': search,
            'fields': fields,
            'title': 'name',
            if (kind == 'chart') 'metric': 'hours',
            if (['timeline', 'calendar'].contains(kind)) 'time': 'day',
            if (kind == 'custom') 'companion': 'table',
          },
        },
      ),
    ),
  ),
);

void main() {
  testWidgets(
    'Bar tooltip uses the accessible projection and leaves with the query',
    (t) async {
      await t.pumpWidget(host('chart'));
      const label = 'Pack, Hours, 1';
      final bar = find.byWidgetPredicate(
        (w) => w is Tooltip && w.key == const ValueKey((0, label)),
      );
      expect(bar, findsOneWidget);
      expect(t.widget<Tooltip>(bar).excludeFromSemantics, isTrue);
      await t.longPress(bar);
      await t.pump(const Duration(milliseconds: 200));
      expect(find.text(label), findsOneWidget);
      expect(find.bySemanticsLabel(label), findsOneWidget);
      expect(find.textContaining('hidden'), findsNothing);
      await t.enterText(find.byType(TextField), 'P');
      await t.pump();
      expect(find.text(label), findsNothing);
      expect(find.bySemanticsLabel(label), findsOneWidget);
    },
  );

  testWidgets(
    'Identical display strings follow the original slot, never the first match',
    (t) async {
      Widget records(List<List<String>> rows) => MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: HugRecords(
              columns: const ['Name', 'Hidden'],
              fieldNames: const ['name', 'hidden'],
              rows: rows,
              presentation: const {
                'shared': {
                  'kind': 'selection',
                  'fields': ['name'],
                  'search': true,
                  'title': 'name',
                },
              },
            ),
          ),
        ),
      );
      final rows = [
        ['Other', 'private0'],
        ['Pack', 'private1'],
        ['Pack', 'private2'],
      ];
      final menu = find.byType(DropdownButton<int>);
      await t.pumpWidget(records(rows));
      await t.tap(menu);
      await t.pumpAndSettle();
      await t.tap(find.text('3 · Pack').last);
      await t.pumpAndSettle();
      await t.enterText(find.byType(TextField), 'Pack');
      await t.pumpAndSettle();
      expect(t.widget<DropdownButton<int>>(menu).value, 1);
      expect(find.bySemanticsLabel(RegExp('private')), findsNothing);
      await t.pumpWidget(records([rows[0], rows[2], rows[1]]));
      await t.pumpAndSettle();
      expect(t.widget<DropdownButton<int>>(menu).value, isNull);
      expect(find.text('Clear selection'), findsNothing);
      expect(
        t.widget<TextField>(find.byType(TextField)).controller!.text,
        'Pack',
      );
    },
  );

  testWidgets(
    'Calendar keeps the selected day while a preceding row is filtered out',
    (t) async {
      await t.pumpWidget(host('calendar'));
      await t.tap(find.widgetWithText(TextButton, '2'));
      await t.pumpAndSettle();
      expect(find.text('Sort'), findsOneWidget);
      await t.enterText(find.byType(TextField), 'Sort');
      await t.pumpAndSettle();
      await t.tap(find.bySemanticsLabel('Clear search'));
      await t.pumpAndSettle();
      expect(find.text('Sort'), findsOneWidget);
      expect(find.text('Pack'), findsNothing);
    },
  );

  for (final kind in [
    'auto',
    'table',
    'cards',
    'grid',
    'list',
    'timeline',
    'calendar',
    'chart',
    'selection',
    'custom',
    'json',
  ]) {
    testWidgets('Search projected $kind values only', (t) async {
      await t.pumpWidget(host(kind));
      final input = find.byType(TextField);
      await t.enterText(input, 'hidden');
      await t.pump();
      expect(find.text('No matches on this page.'), findsOneWidget);
      if (kind == 'chart') {
        await t.enterText(input, '2026');
        await t.pump();
        expect(find.text('No matches on this page.'), findsOneWidget);
      }
      await t.enterText(input, '  sOr ');
      await t.pumpAndSettle();
      expect(find.text('1 of 2 on this page'), findsOneWidget);
      expect(find.textContaining('Pack'), findsNothing);
      expect(find.bySemanticsLabel('Clear search'), findsOneWidget);
      await t.tap(find.bySemanticsLabel('Clear search'));
      await t.pumpAndSettle();
      expect(t.widget<TextField>(input).controller!.text, isEmpty);
      expect(find.text('1 of 2 on this page'), findsNothing);
    });
  }
  testWidgets('Opt in, preview, aggregate and change of projection', (t) async {
    final input = find.byType(TextField);
    await t.pumpWidget(host('summary'));
    expect(input, findsNothing);
    await t.pumpWidget(host('table', search: false));
    expect(input, findsNothing);
    await t.pumpWidget(host('table', inert: true));
    expect(t.widget<TextField>(input).enabled, isFalse);
    await t.pumpWidget(host('table'));
    await t.enterText(input, '2026');
    await t.pumpWidget(host('table', fields: ['name']));
    expect(t.widget<TextField>(input).controller!.text, isEmpty);
  });
}
